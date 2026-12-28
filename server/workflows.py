"""
[INPUT]: 按生效版本、插件开关及公开版专用 workflows.json 选取来源，合并用户手动流程，仅读取调度元数据、系统停用标记和已配置的工作台同步记录。
[OUTPUT]: build_snapshot 生成清单和提醒。摘要仅含来源、匿名标识与提醒类型。render_page 将转义后的数据装入只读页面。
[POS]: 页面与变化摘要共用鉴权和总开关，不查询对话正文，不执行工作流。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
from __future__ import annotations

import datetime as dt
import hashlib
import html
import json
import os
import plistlib
import re
import sqlite3
import subprocess
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from server import workflow_plugin
from server.workflow_plugin import wb_config_dir

ROOT = Path(__file__).resolve().parent.parent
ZONE = dt.timezone(dt.timedelta(hours=8))
WEEK = ['每天','周一','周二','周三','周四','周五','周六','周日']
SENSITIVE = re.compile(r'(?i)https?://\S+|/(?:Users|home|Volumes)/\S+|[\w.+-]+@[\w.-]+|[\w-]{25,}|\b1[3-9]\d{9}\b|(?:token|password|secret|api[_-]?key)\s*[:=].*')


def db(path):
    # 有 WAL 时保留事务视图。旧应用关闭且无 WAL 时禁止 SQLite 创建旁路文件。
    suffix = '?mode=ro' if Path(str(path)+'-wal').exists() else '?mode=ro&immutable=1'
    conn = sqlite3.connect(path.as_uri()+suffix, uri=True, timeout=.4)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA query_only=ON')
    return closing(conn)


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def stamp(value):
    if not value:
        return ''
    if isinstance(value,(int,float)):
        x = dt.datetime.fromtimestamp(value/1000,ZONE)
    else:
        x = dt.datetime.fromisoformat(str(value).replace('Z','+00:00'))
        x = x.astimezone(ZONE) if x.tzinfo else x.replace(tzinfo=ZONE)
    return x.strftime('%Y-%m-%d %H:%M')


def clock(hour,minute):
    return f'{int(hour):02d}:{int(minute):02d}'


def parse_schedule(raw,next_at=None):
    """返回可排序的每周时间点和周期说明。月度和间隔任务不填入固定时刻。"""
    if isinstance(raw,dict):
        if raw.get('kind')=='every':
            mins=int(raw.get('everyMs',0))//60000
            return [],f'每 {mins//60} 小时' if mins and mins%60==0 else f'每 {mins} 分钟'
        if raw.get('kind')=='at':
            return [],'单次 '+stamp(raw.get('at'))
        if raw.get('tz') not in (None,'Asia/Shanghai','Asia/Singapore','Asia/Hong_Kong'):
            return [],'其他时区'
        raw=raw.get('expr','')
    if 'FREQ=' in raw:
        spec=dict(p.split('=',1) for p in raw.removeprefix('RRULE:').split(';') if '=' in p)
        if spec.get('COUNT')=='1':
            return [],('单次 '+stamp(next_at)).strip()
        t=clock(spec.get('BYHOUR',0),spec.get('BYMINUTE',0))
        if spec['FREQ']=='MONTHLY':
            interval='每 3 个月' if spec.get('INTERVAL')=='3' else '每月'
            return [],interval+' '+spec.get('BYMONTHDAY','')+' 日 '+t
        if spec.get('INTERVAL','1')!='1':
            return [],'自定义周期'
        if spec['FREQ']=='DAILY':
            return [[0,t]],''
        if spec['FREQ']=='WEEKLY':
            days=['MO','TU','WE','TH','FR','SA','SU']
            return [[days.index(day)+1,t] for day in spec['BYDAY'].split(',') if day in days],''
    parts=raw.split()
    if len(parts)==5 and parts[0].isdigit() and parts[1].isdigit() and parts[3]=='*':
        m,h,d,_,w=parts
        t=clock(h,m)
        if d.isdigit() and w=='*':
            return [],f'每月 {d} 日 {t}'
        if d=='*' and (w=='*' or w.isdigit()):
            return [[0 if w=='*' else (int(w) or 7),t]],''
    return [],'自定义计划'


def flow_card(entry):
    # 只传递页面需要的字段。最小清单只需稳定标识及名称。
    uid=entry['id']
    if not isinstance(uid,str) or not re.fullmatch('[a-z0-9-]{1,60}',uid):
        raise ValueError('工作流标识无效')
    name=entry.get('name') or uid
    item=dict(id=uid,name=name,cat=4,logo='site',source='个人流程',flag='按需',mode='手动',
              short=name,desc=name,note='',steps=[],tools=[],slots=[],
              path=['calendar','调度计划','terminal',name,'history','执行记录'])
    for key in (*item,'ref','when','next','checkReason'):
        if key in entry:item[key]=entry[key]
    if not all(isinstance(item[k],str) for k in ('name','flag','mode','source','logo')):
        raise ValueError('工作流字段无效')
    if not isinstance(item['tools'],list) or not all(isinstance(k,str) for k in item['tools']):
        raise ValueError('关联工具无效')
    if not isinstance(item['path'],list) or len(item['path'])!=6 or not all(isinstance(k,str) for k in item['path']):
        raise ValueError('工作流路径无效')
    for field in ('steps','slots'):
        if not isinstance(item[field],list) or any(not isinstance(v,list) or len(v)!=2 for v in item[field]):
            raise ValueError('工作流明细无效')
    return item


class Snapshot:
    def __init__(self,config,home,root,now,disabled=()):
        self.disabled=set(disabled)
        self.home,self.root,self.cfg=home,root,config
        self.now=now
        self.flows=[]
        self.events=[]
        self.sources=[]
        self.assets=[]
        # 先排除停用来源的补充说明，避免在「待核验」中重新出现。
        known=set(workflow_plugin.WORKFLOW_SOURCES.values())
        self.custom={f['ref']:flow_card(f) for f in config.get('flows',[]) if f.get('ref')
                     and f['ref'].split(':',1)[0] in known-self.disabled}
        self.by_id={}
        self.gaps=set()
        for f in config.get('flows',[]):
            source=f.get('source','个人流程')
            if 'ref' not in f and source in known-self.disabled:
                self.flows.append(flow_card(f))
        for e in config.get('events',[]):
            self.events.append(dict(id=e['id'],date=str(e['date']),result=str(e.get('result','已记录')),
                                    text=str(e.get('text',''))))

    def add(self,source,uid,name,slots=None,cycle='',flag='启用',next_at=None,**meta):
        ref=source+':'+str(uid)
        if ref in self.by_id:
            return self.by_id[ref]
        ident='job-'+hashlib.sha256(ref.encode()).hexdigest()[:16]
        f=dict(self.custom.get(ref,{}))
        name=SENSITIVE.sub('…',str(name)).strip()[:65] or '未命名任务'
        when=cycle or '、'.join(WEEK[d]+' '+t for d,t in (slots or []))
        labels=self.cfg.get('scopes',{}).get(source,{}).get(name,[])
        info=meta.get('short') or f'{source} 定时任务 · {when}'
        if not f:
            actions=meta.get('actions',[])
            f=dict(id=ident,name=name,cat=meta.get('cat',1),logo=meta.get('logo','codex'),
                   tools=meta.get('tools') or [source]+labels,short=info,desc=info,
                   path=['calendar','调度计划','terminal',source,'history','执行记录'],
                   steps=[[a,''] for a in actions],note='这里只读取调度元数据。任务运行成功不代表所有外部操作已经完成。')
        f.update(source=source,flag=flag,when=when,slots=slots or [],mode='自动',next=stamp(next_at))
        if f['next'] and flag=='启用':
            # 为执行中的任务预留十分钟，防止计划切换时短暂误报。
            delay=dt.datetime.fromisoformat(self.now)-dt.datetime.fromisoformat(f['next'])
            if delay>=dt.timedelta(minutes=10):
                f['flag']='待核验'
        self.by_id[ref]=f
        self.flows.append(f)
        return f

    def record(self,f,date,result,text):
        if f and date:
            self.events.append(dict(id=f['id'],date=stamp(date),result=result,text=text))

    def client(self,source):
        codex=source=='Codex'
        path='.codex/sqlite/codex.db' if codex else '.workbuddy/workbuddy.db'
        extra='' if codex else ',schedule_type,scheduled_at'
        with db(self.home/path) as c:
            # 旧版 WorkBuddy 没有删除字段。新版删除后仍可能保留 ACTIVE 和过期时间。
            has_deleted=not codex and any(col[1]=='deleted_at' for col in c.execute('PRAGMA table_info(automations)'))
            if has_deleted:extra+=',deleted_at'
            for row in c.execute('SELECT id,name,status,rrule,next_run_at'+extra+' FROM automations'):
                removed=has_deleted and row['deleted_at'] not in (None,0,'','0')
                flag='启用' if row['status']=='ACTIVE' and not removed else '停用'
                once=not codex and row['schedule_type']=='once'
                rule={'kind':'at','at':row['scheduled_at']} if once else (row['rrule'] or '')
                schedule=([],'已删除') if removed else parse_schedule(rule,row['next_run_at'])
                if schedule[1].startswith('单次') and not row['next_run_at'] and flag=='启用':
                    flag='历史单次'
                f=self.add(source,row['id'],row['name'],*schedule,flag=flag,next_at=None if removed else row['next_run_at'])
                if removed:
                    f.update(short='WorkBuddy · 已删除',note='任务已在 WorkBuddy 删除。仅保留历史记录，不再提醒。')
                cols='created_at,status' if codex else 'created_at,result_success'
                sql='SELECT '+cols+' FROM automation_runs WHERE automation_id=? ORDER BY created_at DESC LIMIT 5'
                for log in c.execute(sql,(row['id'],)):
                    if codex:
                        # 已核对的人工摘录优先于同日调度记录。待审或已归档不能证明任务完成。
                        if any(e['id']==f['id'] and e['date'][:10]==stamp(log[0])[:10] for e in self.cfg.get('events',[])):
                            continue
                        self.record(f,log[0],'已触发','调度器记录了启动时间，业务结果未核验。')
                    else:
                        result={1:'运行成功',0:'运行失败'}.get(log[1],'已触发')
                        self.record(f,log[0],result,'来自 WorkBuddy 的任务结果字段，时间为启动时间。')

    def claw(self):
        with db(self.home/'.openclaw/state/openclaw.sqlite') as c:
            sql="""SELECT job_id,name,enabled,json_extract(job_json,'$.schedule') AS plan,
            json_extract(state_json,'$.nextRunAtMs') AS upcoming,
            json_extract(state_json,'$.lastRunAtMs') AS latest,
            json_extract(state_json,'$.lastRunStatus') AS result FROM cron_jobs ORDER BY sort_order"""
            for r in c.execute(sql):
                name=r['name'] or 'OpenClaw'
                f=self.add('OpenClaw',r['job_id'],name,*parse_schedule(json.loads(r['plan'] or '{}'),r['upcoming']),
                           flag='启用' if r['enabled'] else '停用',next_at=r['upcoming'])
                if name.startswith('heartbeat-'):
                    f.update(short='按代理检查心跳与运行状态',cat=6,logo='backup')
                results={'ok':'运行成功','error':'运行失败','interrupted':'中断','skipped':'已跳过'}
                logs=list(c.execute('SELECT started_at_ms,status FROM cron_run_receipts WHERE job_id=? ORDER BY started_at_ms DESC LIMIT 3',(r['job_id'],)))
                if r['latest'] and (not logs or abs(r['latest']-logs[0][0])>60000):
                    logs.insert(0,(r['latest'],r['result']))
                for start,status in logs[:3]:
                    self.record(f,start,results.get(status,'已触发'),'取自 OpenClaw 执行回执或任务状态。仅代表该次调度的执行结果。')

    def alma(self):
        p=self.home/'.config/alma/cron'
        logs=load(p/'runs.json')
        for r in load(p/'jobs.json'):
            flag='启用' if r.get('enabled') else '停用'
            # 调度配置中的时间有时滞后。新的启动记录只证明触发，不推断成功。
            hits=sorted((l for l in logs if l.get('jobId')==r['id']),
                        key=lambda l:stamp(l.get('startedAt')),reverse=True)
            latest=max([stamp(r.get('lastRunAt'))]+[stamp(l.get('completedAt') or l.get('startedAt')) for l in hits[:3]])
            if flag=='启用' and latest and self.now[:10]>latest[:10]:
                gap=dt.date.fromisoformat(self.now[:10])-dt.date.fromisoformat(latest[:10])
                if gap.days>7:flag='待核验'
            f=self.add('Alma',r['id'],r['name'],*parse_schedule(r.get('schedule','')),flag=flag)
            for item in hits[:3]:
                self.record(f,item.get('completedAt') or item.get('startedAt'),'运行失败' if item.get('error') else '已结束' if item.get('completedAt') else '已触发','来自 Alma 本地执行记录，未读取任务输出正文。')

    def launch(self):
        if not self.cfg.get('agents'):return '未指定启动代理'
        result=subprocess.run(['/bin/launchctl','list'],timeout=3,capture_output=True,text=True,check=False)
        loaded={row.split()[-1]:row.split()[1] for row in result.stdout.splitlines() if len(row.split())==3}
        if result.returncode or not loaded:
            self.gaps.add('launchd')
        # 已卸载且系统明确停用的代理归入历史。单纯未加载仍需核验。
        disabled=set()
        agents=self.cfg.get('agents',{})
        if any(label not in loaded for label in agents):
            status=subprocess.run(['/bin/launchctl','print-disabled',f'gui/{os.getuid()}'],
                                  timeout=3,capture_output=True,text=True,check=False)
            if status.returncode==0:
                disabled=set(re.findall(r'(?m)^\s*"([^"]+)"\s*=>\s*(?:disabled|true)\s*$',status.stdout))
        for label,spec in agents.items():
            if not re.fullmatch(r'[a-zA-Z0-9._-]+',label):continue
            p=self.home/'Library/LaunchAgents'/(label+'.plist')
            if not p.exists():
                self.gaps.add('launchd')
                continue
            job=plistlib.loads(p.read_bytes())
            cal=job.get('StartCalendarInterval',[])
            slots=[]
            for point in cal if isinstance(cal,list) else [cal]:
                if 'Hour' in point:
                    slots.append([int(point.get('Weekday',7) or 7) if 'Weekday' in point else 0,clock(point['Hour'],point.get('Minute',0))])
            cycle=''
            if job.get('StartInterval'):
                cycle=parse_schedule({'kind':'every','everyMs':job['StartInterval']*1000})[1]
            paused=label in disabled and label not in loaded
            flag='停用' if paused else '已加载' if label in loaded else '待核验'
            f=self.add('launchd',label,**spec,slots=slots,cycle=cycle,flag=flag)
            if paused:
                f['note']=spec.get('pauseNote') or '已在 macOS 停用。保留原计划和历史回执。'
                f.update(when='已停用',slots=[],short=f['note'])
                continue
            f['note']='已加载表示本机已登记该计划，不代表每次执行成功。'
            if label in loaded and loaded[label]!='0':
                f['note']+=' 上次进程退出码非零，需核对。'
                f['flag']='待核验'
                f['exitError']=True

    def workbench(self):
        f=next((f for f in self.flows if f['id']=='sync'),None)
        if not f:return '未配置同步记录。'
        for log in load(self.root/'sync-log.json')[-6:]:
            n=sum(1 for step in log.get('steps') or [] if step.get('ok') is False)
            result='运行失败' if not log.get('ok') else '部分失败' if n else '运行成功'
            self.record(f,log.get('ts'),result,'来自工作台同步日志。'+(f'其中 {n} 个步骤未通过。' if n else '未收录明细与业务数据。'))

    def n8n(self):
        with db(self.home/'.n8n/database.sqlite') as c:
            for uid,name,active,archived in c.execute('SELECT id,name,active,isArchived FROM workflow_entity'):
                self.add('n8n',uid,name,cycle='按触发器',flag='启用' if active and not archived else '停用')
        return '仅本机 SQLite，不含 Docker 或远端实例'

    def hermes(self):
        p=self.home/'.hermes/cron'
        if not (p/'jobs.json').exists():
            with db(p/'executions.db') as c:
                n=c.execute('SELECT COUNT(*) FROM executions').fetchone()[0]
            return f'未发现任务配置，执行表 {n} 条'
        return '发现任务文件，当前未解析'

    def inventory(self):
        groups=defaultdict(set)
        for folder,source in self.cfg.get('skills',{}).items():
            if 'Skill' in self.disabled or source.removesuffix(' 工作区') in self.disabled:continue
            p=(self.home/folder).resolve()
            if not p.is_relative_to(self.home.resolve()) or not p.is_dir():continue
            for child in p.iterdir():
                if (child/'SKILL.md').is_file():
                    groups['Skill',child.name.lower()].add(source)
        for folder,source in [('.codex/config.toml','Codex'),('.claude.json','Claude Code'),('.config/alma/mcp.json','Alma')]:
            if 'MCP' in self.disabled or source in self.disabled:continue
            p=self.home/folder
            if not p.is_file():continue
            if p.suffix=='.toml':
                names=re.findall(r'^\[mcp_servers\.[\x22\x27]?([\w.-]+)[\x22\x27]?\]\s*$',p.read_text(),re.M)
            else:
                names=load(p).get('mcpServers',{}).keys()
            for name in names:
                if re.fullmatch(r'[\w.-]{1,65}',name):groups['MCP',name.lower()].add(source)
        self.assets=[[k,SENSITIVE.sub('…',name),sorted(s)] for (k,name),s in sorted(groups.items())]
        return '仅统计已开启的目录，按名称去重，不判断可用性'

    def collect(self):
        handlers={'Codex':lambda:self.client('Codex'),'WorkBuddy':lambda:self.client('WorkBuddy'),
                  'OpenClaw':self.claw,'Alma':self.alma,'launchd':self.launch,'n8n':self.n8n,
                  'Daily Workbench':self.workbench,'Hermes':self.hermes,'工具目录':self.inventory}
        for name in dict.fromkeys(self.cfg.get('sources',[])):
            if name not in handlers or name in self.disabled:continue
            if name=='工具目录' and {'Skill','MCP'} <= self.disabled:continue
            before=len(self.flows)
            try:
                note=handlers[name]() or ('工作台同步记录' if name=='Daily Workbench' else '已读取')
            except (ValueError,TypeError,IndexError,KeyError,OSError,AttributeError,sqlite3.Error,subprocess.SubprocessError,OverflowError,plistlib.InvalidFileException):
                self.gaps.add(name)
                note='读取不完整，请核对本机来源'
            self.sources.append([name,len(self.flows)-before,note])
        # 保留说明和核实过的旧日志，不能把缺失配置伪装成启用任务。
        for key,custom in self.custom.items():
            if key not in self.by_id:
                self.flows.append(dict(custom,source=key.split(':')[0],flag='待核验',mode='自动',when='未读取'))
        ranks={f['id']:i for i,f in enumerate(self.cfg.get('flows',[]))}
        for f in self.flows:
            if f.get('ref'):f.pop('ref')
        self.flows.sort(key=lambda f:(f['flag'] in ['停用','历史单次'],ranks.get(f['id'],999)))
        ids={f['id'] for f in self.flows}
        if len(ids)!=len(self.flows):raise ValueError('工作流标识重复')
        if '个人流程' not in self.disabled:
            count=sum(f['source']=='个人流程' for f in self.flows)
            if count:self.sources.insert(0,['个人流程',count,'仅显示本机清单和已收录的记录'])
        logs=sorted([e for e in self.events if e['id'] in ids],key=lambda e:e['date'],reverse=True)
        watch=watch_summary(self.flows,logs,self.sources,self.disabled,self.gaps,self.now)
        return dict(asOf=self.now,flows=self.flows,events=logs,sources=self.sources,assets=self.assets,watch=watch)


def attention(f,latest,now):
    """同一流程只计一次。计划滞后不等于执行失败。"""
    outcome=latest.get('result')
    if outcome in ('运行失败','部分失败','导出失败','中断') or f.get('exitError'):
        if f.get('exitError'):
            return 'error','上次进程退出码非零。请核对本机任务日志。'
        return 'error',f"最近记录为{outcome}（{latest['date']}）。请到任务来源核对结果。"
    if f.get('flag')!='待核验':
        return None
    when=f.get('next')
    if when and when<now:
        # 较新的回执不能判作漏跑。
        if latest.get('date','')>=when:
            return 'review','已有更新的运行记录。请核对下次执行时间是否已更新。'
        return 'late',f'计划时间 {when} 已过，尚未看到新的记录。请检查调度器。'
    if f.get('checkReason'):return 'review',f['checkReason']
    if f.get('source')=='launchd':
        return 'review','已找到任务配置，未核实加载状态。请检查本机调度服务。'
    if f.get('when')=='未读取':
        return 'review','未读到对应的任务配置。请核对任务是否已迁移或移除。'
    return 'review','缺少近期运行记录。请按任务周期核实最近一次执行。'


def watch_summary(flows,logs,sources,disabled,gaps,now):
    # 完整读取的空来源也建立基线。读取失败或关闭的来源不参与本轮比较。
    names={name:key for key,name in workflow_plugin.WORKFLOW_SOURCES.items()}
    available={name for name,_,_ in sources if name in names}
    groups={names[name]:[] for name in sorted((available|{'个人流程'})-disabled-gaps)}
    latest={e['id']:e for e in reversed(logs)}
    issues={}
    for f in flows:
        source=f.get('source','个人流程')
        key=names.get(source)
        if key not in groups or f.get('flag') in ('停用','历史单次'):
            continue
        uid=hashlib.sha256((key+':'+str(f['id'])).encode()).hexdigest()[:24]
        # 自定义说明失去原任务时仅提示复核，不能当成新任务。
        if f.get('when')!='未读取':
            f['watchId']=uid
            groups[key].append(uid)
        issue=attention(f,latest.get(f['id'],{}),now)
        if issue:
            f['issue'],f['reason']=issue
            date=latest.get(f['id'],{}).get('date')
            if f['issue']=='late':
                f['evidence']='原计划 '+f['next']
            elif f.get('exitError'):
                f['evidence']='上次退出码非零'
            elif date:
                f['evidence']='最近记录 '+date
            else:
                f['evidence']='暂无近期记录'
            issues[uid]=f['issue']
    return dict(groups={k:sorted(set(v)) for k,v in groups.items()},issues=dict(sorted(issues.items())),
                gaps=sorted(names[n] for n in gaps if n in names))


def build_snapshot(config,home=None,root=ROOT,now=None,flags=None):
    flags=flags or {}
    if not flags.get('workflows-tools',True):
        flags={**flags,'workflows-source-skills':False,'workflows-source-mcp':False}
    disabled={name for k,name in workflow_plugin.WORKFLOW_SOURCES.items() if not flags.get('workflows-source-'+k,True)}
    snapshot=Snapshot(config,home or Path.home(),root,now or dt.datetime.now(ZONE).strftime('%Y-%m-%d %H:%M'),disabled).collect()
    snapshot['views']=[k for k in workflow_plugin.WORKFLOW_VIEWS if flags.get('workflows-'+k,True)]
    snapshot['directories']=[kind for kind in ('Skill','MCP') if kind not in disabled and '工具目录' in config.get('sources',[])]
    if 'logs' not in snapshot['views']:
        # 列表只需最近一次的时间和状态。隐藏历史时不向页面发送回执正文。
        latest={}
        for e in snapshot['events']:
            if e['id'] not in latest:
                latest[e['id']]={k:e[k] for k in ('id','date','result')}
        snapshot['events']=list(latest.values())
    return snapshot


def clean(node):
    if isinstance(node,str):return html.escape(node,quote=True)
    if isinstance(node,list):return [clean(v) for v in node]
    if isinstance(node,dict):return {k:clean(v) for k,v in node.items()}
    return node


def render_page(snapshot):
    template=(ROOT/'web/workflows.html').read_text(encoding='utf-8')
    payload=json.dumps(clean(snapshot),ensure_ascii=False,separators=(',',':')).replace('<','\\u003c')
    notices='\n'.join((ROOT/'web'/p).read_text(encoding='utf-8')
                      for p in ('js/56-flow-tracker.js','workflow-notices.js'))
    return template.replace('/* @FLOW_NOTICES */',notices,1).replace('/* @WORKFLOWS */null',payload,1)


def handle_workflows(handler,summary=False):
    if not handler._authorized():
        return handler._send(401,{'error':'请先登录本地工作台'},headers={'Cache-Control':'no-store'})
    try:
        profile=workflow_plugin.profile()
        flags=profile['flags']
        if not flags['workflows']:
            return handler._send(403,{'error':'工作流总览已停用'})
        config=Path(wb_config_dir())/'workflows.json'
        from server import plugin_guide
        manual=plugin_guide.flows() if flags["workflows-source-personal"] else []
        if not config.is_file() and not manual:
            return handler._send(404,{'error':'未配置本机工作流来源'})
        if summary:
            # 后台检查只需任务信息，不遍历工具目录。
            flags={**flags,'workflows-source-skills':False,'workflows-source-mcp':False}
        settings=load(config) if config.is_file() else {"sources":[]}
        settings["flows"]=[*settings.get("flows",[]),*manual]
        snapshot=build_snapshot(settings,flags=flags)
        snapshot['views']=[k for k in profile['views'] if k in snapshot['views']]
        snapshot['layout']=profile['layout']
        # 若设置在读取时变化，丢弃旧快照。
        if profile!=workflow_plugin.profile():
            return handler._send(409,{'error':'工作流设置已变化，请重新打开'})
        if summary:
            return handler._send(200,snapshot['watch'],headers={'Cache-Control':'private, no-store'})
        page=render_page(snapshot)
    except sqlite3.Error:
        return handler._send(503,{'error':'无法读取工作流开关'})
    except (OSError,ValueError,TypeError,KeyError,AttributeError,IndexError,RecursionError):
        return handler._send(503,{'error':'工作流配置读取失败'})
    handler._send(200,page,'text/html; charset=utf-8',{'Cache-Control':'private, no-store',
        'Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:; frame-ancestors 'self'; base-uri 'none'; form-action 'none'"})
