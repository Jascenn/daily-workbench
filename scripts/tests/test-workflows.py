"""[INPUT]: 模拟任务调度库和临时目录，不读取个人记录。
[OUTPUT]: 验证单次日程、清单隔离、系统停用、软删除、声明校验、首次发现、异常归类、摘要权限、版本切换、插件开关、来源隔离、计划、历史任务、排重、错误处理和页面转义。
[POS]: 工作流只读入口的独立回归测试。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
import json
import os
import plistlib
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock,patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from server import workflows as wf, workflow_plugin as plugin


def bundle():
    return dict(id='workflows',format='daily-workbench.workflows/1',version='1.0.0',
                views=list(plugin.WORKFLOW_VIEWS),sources=list(plugin.WORKFLOW_SOURCES),layout='details')


def change(action, **kw):
    return plugin.change(dict(action=action, generation=plugin.status()['generation'], **kw))


def toggle(key,enabled):
    return change('toggle',key=key,enabled=enabled)


class Workflows(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        env=patch.dict(os.environ,{'HOME':str(self.home/'sandbox')})
        env.start()
        self.addCleanup(env.stop)
        for module in [wf,plugin]:
            cfg=patch.object(module,'wb_config_dir',return_value=self.home)
            cfg.start()
            self.addCleanup(cfg.stop)
        self.assertFalse(plugin.status()['enabled'])
        toggle('workflows',True)

    def test_versions_and_source_scope(self):
        with self.assertRaises(ValueError):
            change('switch',independent=True)
        with self.assertRaises(plugin.Conflict):
            plugin.change(dict(action='install',generation=0,package=bundle()))
        with patch.object(plugin.catalog,'github_blob',return_value=json.dumps(bundle()).encode()):
            st=change('install')
        self.assertFalse(st['independent'])
        self.assertEqual(st['version'],'1.0.0')
        change('switch',independent=True)
        with self.assertRaises(ValueError):
            change('uninstall')
        toggle('workflows-source-personal',False)
        change('install',package=dict(bundle(),version='1.0.1',sources=['personal']))
        self.assertFalse(any(v['enabled'] for v in plugin.status()['sources']))
        self.assertEqual(change('restore')['version'],'1.0.0')
        change('switch',independent=False)
        self.assertFalse(change('uninstall')['installed'])
        self.assertTrue(change('restore')['installed'])
        self.assertFalse(plugin.profile()['flags']['workflows-source-personal'])

    def test_declarations_only(self):
        for item in [dict(script='x'),dict(sources=['unsupported']),dict(views=['logs','logs']),
                     dict(layout='url'),dict(id='x'),dict(version='01.2.3'),dict(views=[])]:
            with self.assertRaises(ValueError):
                change('install',package=dict(bundle(),**item))
        self.assertFalse(plugin.status()['installed'])

    def test_minimal_card_filters(self):
        cfg={'flows':[dict(id='build',name='构建',unused='私人字段')],'sources':['工具目录']}
        with patch.object(wf.Snapshot,'inventory',side_effect=AssertionError):
            snap=wf.build_snapshot(cfg,self.home,self.home,flags={'workflows-tools':False})
        self.assertEqual(snap['flows'][0]['name'],'构建')
        self.assertNotIn('私人字段',wf.render_page(snap))
        self.assertEqual(wf.build_snapshot(cfg,self.home,self.home,flags={'workflows-source-personal':False})['flows'],[])
        with self.assertRaises(ValueError):
            wf.build_snapshot({'flows':[dict(id='bad id')]})

    def test_guard_first(self):
        h=Mock()
        h._authorized.return_value=False
        with patch.object(wf,'wb_config_dir',side_effect=AssertionError):
            wf.handle_workflows(h)
        self.assertEqual(h._send.call_args.args[0],401)

    def test_no_config_no_scan(self):
        h=Mock()
        with patch.object(wf,'wb_config_dir',return_value=self.home),patch.object(wf,'build_snapshot',side_effect=AssertionError):
            wf.handle_workflows(h)
        self.assertEqual(h._send.call_args.args[0],404)

    def test_read_only_response(self):
        (self.home/'workflows.json').write_text('{"sources":[]}')
        h=Mock()
        with patch.object(wf,'wb_config_dir',return_value=self.home):
            wf.handle_workflows(h)
        code,page,mime,headers=h._send.call_args.args
        self.assertEqual(code,200)
        self.assertTrue(mime.startswith('text/html'))
        self.assertIn('no-store',headers['Cache-Control'])
        self.assertIn('frame-ancestors',headers['Content-Security-Policy'])
        self.assertNotIn('/* @WORKFLOWS */null',page)

    def test_toggle_retains_suboptions_and_config(self):
        file=self.home/'workflows.json'
        file.write_text('{"sources":["n8n"]}')
        initial=plugin.status()
        self.assertTrue(initial['enabled'] and initial['configured'])
        options=initial['views']+initial['sources']
        self.assertEqual(len(options),16)
        self.assertTrue(all(o['enabled'] for o in options))
        for opt in options:
            toggle(opt['id'],False)
        toggle('workflows',False)
        h=Mock()
        with patch.object(wf,'load',side_effect=AssertionError),patch.object(wf,'build_snapshot',side_effect=AssertionError):
            wf.handle_workflows(h)
        self.assertEqual(h._send.call_args.args[0],403)
        self.assertFalse(plugin.status()['enabled'])
        toggle('workflows',True)
        new=plugin.status()
        self.assertTrue(new['enabled'])
        self.assertFalse(any(o['enabled'] for o in new['views']+new['sources']))
        self.assertEqual(file.read_text(),'{"sources":["n8n"]}')
        self.assertEqual([row["id"] for row in plugin.packages.inventory()],["x","xhs"])
        for key,val in [('workflows-invalid',True),('workflows',1)]:
            with self.assertRaises(ValueError):
                toggle(key,val)

    def test_disabled_sources_skip_reads_and_custom_fallback(self):
        config={'sources':['Codex','OpenClaw','Alma','WorkBuddy','n8n','Hermes','launchd','Daily Workbench','工具目录'],
                'flows':[{'id':'a','ref':'Codex:abc'},{'id':'sync','flag':'按需','source':'个人流程'}],
                'events':[{'id':'a','date':'2026-10-01','text':'已核验'}]}
        flags={k:False for k in plugin.WORKFLOW_KEYS if k!='workflows'}
        with patch.object(wf,'db',side_effect=AssertionError),patch.object(wf,'load',side_effect=AssertionError), \
             patch.object(wf.subprocess,'run',side_effect=AssertionError),patch.object(wf.Snapshot,'inventory',side_effect=AssertionError):
            snap=wf.build_snapshot(config,self.home,self.home,flags=flags)
        for k in ('flows','sources','events','assets','directories','views'):
            self.assertEqual(snap[k],[],k)

    def test_directory_scope(self):
        (self.home/'.claude.json').write_text('{"mcpServers":{"sample":{}}}')
        (self.home/'.codex').mkdir()
        (self.home/'.codex/config.toml').write_text('[mcp_servers.local]')
        for folder in ['a','b','c']:
            skill=self.home/folder/folder
            skill.mkdir(parents=True)
            (skill/'SKILL.md').touch()
        cfg={'sources':['工具目录'],'skills':{'a':'Claude Code','b':'Codex','c':'OpenClaw 工作区'}}
        def check(*disabled):
            flags={'workflows-source-'+key:False for key in disabled}
            return wf.build_snapshot(cfg,self.home,self.home,flags=flags)['assets']
        self.assertEqual(check('skills','claude'),[['MCP','local',['Codex']]])
        self.assertEqual(check('mcp','openclaw','codex'),[['Skill','a',['Claude Code']]])
        with patch.object(wf,'load',side_effect=AssertionError):
            self.assertEqual(check('claude','openclaw','codex'),[])
        with patch.object(Path,'iterdir',side_effect=AssertionError):
            self.assertEqual(len(check('skills')),2)

    def test_view_controls_hide_history_and_preserve_status(self):
        config={'flows':[{'id':'a','flag':'按需','source':'个人流程'}],
                'events':[{'id':'a','date':'2026-10-0'+str(n),'text':'回执正文','result':'已完成'} for n in (1,2)]}
        snap=wf.build_snapshot(config,flags={'workflows-logs':False,'workflows-tools':False})
        self.assertEqual(snap['views'],['graph','timeline'])
        self.assertEqual(snap['events'],[{'id':'a','date':'2026-10-02','result':'已完成'}])
        self.assertNotIn('回执正文',wf.render_page(snap))
        self.assertEqual(len(wf.build_snapshot(config)['events']),2)

    def test_independent_layout_and_order_reach_the_page(self):
        (self.home/'workflows.json').write_text('{"sources":[]}')
        plugin=wf.workflow_plugin
        pkg=dict(bundle(),views=['tools','logs','graph'],layout='brief')
        change('install',package=pkg)
        toggle('workflows-logs',False)
        for independent in [True,False]:
            change('switch',independent=independent)
            h=Mock()
            wf.handle_workflows(h)
            code,page=h._send.call_args.args[:2]
            self.assertEqual(code,200)
            data,_=json.JSONDecoder().raw_decode(page.split('const data=',1)[1])
            self.assertEqual(data['views'],['tools','graph'] if independent else ['graph','timeline','tools'])
            self.assertEqual(data['layout'],'brief' if independent else 'details')

    def test_package_switch_while_reading_rejects_old_page(self):
        (self.home/'workflows.json').write_text('{"sources":[]}')
        h=Mock()
        def switch(*args,**kwargs):
            change('install',package=bundle())
            change('switch',independent=True)
            return {'views':[]}
        with patch.object(wf,'build_snapshot',side_effect=switch),patch.object(wf,'render_page',side_effect=AssertionError):
            wf.handle_workflows(h)
        self.assertEqual(h._send.call_args.args[0],409)

    def test_switch_during_read_discards_response(self):
        (self.home/'workflows.json').write_text('{"sources":[]}')
        h=Mock()
        with patch.object(plugin,'workflow_flags',side_effect=[{'workflows':True},{'workflows':False}]), \
             patch.object(wf,'render_page',side_effect=AssertionError):
            wf.handle_workflows(h)
        self.assertEqual(h._send.call_args.args[0],409)

    def test_watch_only_returns_anonymous_active_jobs(self):
        conf={'flows':[dict(id='private',name='不公开的任务',source='个人流程',flag='按需'),
                       dict(id='retired',source='个人流程',flag='停用')],
              'events':[dict(id=k,date='2026-11-02 00:01',result='部分失败',text='不公开的原因')
                        for k in ('private','retired')],'sources':['工具目录']}
        (self.home/'workflows.json').write_text(json.dumps(conf))
        h=Mock()
        with patch.object(wf.Snapshot,'inventory',side_effect=AssertionError),patch.object(wf,'render_page',side_effect=AssertionError):
            wf.handle_workflows(h,summary=True)
        status,summary=h._send.call_args.args
        self.assertEqual(status,200)
        self.assertIn('no-store',h._send.call_args.kwargs['headers']['Cache-Control'])
        self.assertEqual(list(summary['issues'].values()),['error'])
        self.assertEqual(list(summary['issues']),summary['groups']['personal'])
        self.assertRegex(summary['groups']['personal'][0],r'^[0-9a-f]{24}$')
        for secret in ('private','retired','不公开','2026-11-02'):
            self.assertNotIn(secret,json.dumps(summary,ensure_ascii=False))
        self.assertEqual(summary,wf.build_snapshot(conf,self.home,self.home)['watch'])

    def test_watch_authorization_before_read(self):
        h=Mock()
        h._authorized.return_value=False
        with patch.object(wf,'build_snapshot',side_effect=AssertionError):
            wf.handle_workflows(h,summary=True)
            self.assertEqual(h._send.call_args.args[0],401)
            h._authorized.return_value=True
            toggle('workflows',False)
            wf.handle_workflows(h,summary=True)
            self.assertEqual(h._send.call_args.args[0],403)

    def test_watch_failed_and_disabled_sources_cannot_seed(self):
        conf={'sources':['Codex','OpenClaw','Codex'],'flows':[{'ref':'Codex:x','id':'known'}]}
        snap=wf.build_snapshot(conf,self.home,self.home,flags={'workflows-source-openclaw':False})
        self.assertEqual(snap['watch']['gaps'],['codex'])
        self.assertEqual(snap['watch']['groups'],{'personal':[]})
        self.assertEqual(snap['watch']['issues'],{})
        self.assertEqual(len(snap['sources']),1)

    def test_watch_id_stays_stable_for_renames_and_new_tasks_are_detectable(self):
        p=self.home/'.n8n/database.sqlite'
        p.parent.mkdir()
        conf={'sources':['n8n','n8n']}
        def read():
            return wf.build_snapshot(conf,self.home,self.home)['watch']['groups']['n8n']
        with sqlite3.connect(p) as c:
            c.execute('CREATE TABLE workflow_entity(id,name,active,isArchived)')
            c.commit()
            self.assertEqual(read(),[])
            c.execute("INSERT INTO workflow_entity VALUES('a','同名',1,0)")
            c.commit()
            first=read()
            c.execute("UPDATE workflow_entity SET name='更名'")
            c.commit()
            self.assertEqual(first,read())
            c.execute("INSERT INTO workflow_entity VALUES('b','更名',1,0),('c','停用',0,0),('d','归档',1,1)")
            c.commit()
            self.assertEqual(len(first),1)
            self.assertEqual(len(set(read())-set(first)),1)
        c.close()

    def test_watch_uses_latest_evidence_and_ignores_old_or_disabled_failures(self):
        cfg={'flows':[dict(id='job',flag='按需')],'events':[]}
        def check(result,i,expected):
            cfg['events'].append(dict(id='job',date=f'2026-10-02 09:0{i}',result=result,text='只留在详情'))
            snap=wf.build_snapshot(cfg,self.home,self.home,flags={'workflows-logs':False})
            self.assertEqual(snap['flows'][0].get('issue'),expected)
            self.assertEqual(len(snap['watch']['issues']),int(expected is not None))
            self.assertNotIn('只留在详情',str(snap))
        for i,status in enumerate(('部分失败','导出失败','运行失败','中断')):
            check(status,i,'error')
        check('运行成功',4,None)
        check('已触发',5,None)
        cfg['flows'][0]['flag']='历史单次'
        check('运行失败',6,None)

    def test_alma_recent_trigger_overrides_stale_job_metadata(self):
        root=self.home/'.config/alma/cron'
        root.mkdir(parents=True)
        job=dict(id='job',name='日报',enabled=True,lastRunAt='2026-11-23T21:04:00')
        (root/'jobs.json').write_text(json.dumps([job]))
        (root/'runs.json').write_text(json.dumps([dict(jobId='job',startedAt='2026-12-27T21:00:00')]))
        snap=wf.build_snapshot({'sources':['Alma']},self.home,self.home,now='2026-12-27 21:03')
        self.assertEqual(snap['events'][0]['result'],'已触发')
        self.assertEqual(snap['flows'][0]['flag'],'启用')
        self.assertFalse(snap['watch']['issues'])

    def test_watch_grace_and_overdue_with_receipt(self):
        now='2026-12-26 12:00'
        s=wf.Snapshot({},self.home,self.home,now)
        recent=s.add('Codex','a','刚触发',next_at='2026-12-26T11:51')
        late=s.add('Codex','b','计划过期',next_at='2026-12-26T11:50')
        self.assertEqual(recent['flag'],'启用')
        self.assertIsNone(wf.attention(recent,{},now))
        self.assertEqual(wf.attention(late,{},now)[0],'late')
        receipt=dict(date='2026-12-26 11:51',result='运行成功')
        self.assertEqual(wf.attention(late,receipt,now)[0],'review')
        self.assertEqual(wf.attention(late,dict(receipt,result='运行失败'),now)[0],'error')

    def test_schedule(self):
        self.assertEqual(wf.parse_schedule('RRULE:FREQ=WEEKLY;BYDAY=SU,MO;BYHOUR=9;BYMINUTE=5')[0],[[7,'09:05'],[1,'09:05']])
        self.assertEqual(wf.parse_schedule({'kind':'every','everyMs':300000}),([], '每 5 分钟'))
        self.assertEqual(wf.parse_schedule('0 4 1 * *'),([], '每月 1 日 04:00'))
        self.assertEqual(wf.parse_schedule('0 8 * * 0')[0],[[7,'08:00']])
        self.assertEqual(wf.stamp('2026-12-25T18:30:00Z'),'2026-12-26 02:30')

    def test_names_not_identifiers(self):
        s=wf.Snapshot({},self.home,self.home,'2026-12-26 09:30')
        a=s.add('同一来源','1','同名',flag='停用')
        b=s.add('同一来源','2','同名',next_at='2026-12-25T09:30')
        self.assertNotEqual(a['id'],b['id'])
        self.assertEqual(a['flag'],'停用')
        self.assertEqual(b['flag'],'待核验')

    def test_escaped(self):
        p=wf.render_page({'name':'</script><script>sample()</script>','label':'" onmouseover="bad'})
        self.assertNotIn('<script>sample()',p)
        self.assertNotIn('" onmouseover="bad',p)

    def test_broken_source(self):
        snap=wf.build_snapshot({'sources':['OpenClaw','n8n']},self.home,self.home)
        self.assertEqual(len(snap['sources']),2)
        self.assertTrue(all('不完整' in s[2] for s in snap['sources']))
        self.assertFalse((self.home/'.n8n').exists())

    def test_workbuddy_removed_and_legacy_schema(self):
        path=self.home/'.workbuddy/workbuddy.db'
        path.parent.mkdir()
        c=sqlite3.connect(path)
        self.addCleanup(c.close)
        c.executescript("""CREATE TABLE automations(id,name,status,rrule,next_run_at,schedule_type,scheduled_at);
        INSERT INTO automations VALUES('x','旧任务','ACTIVE','FREQ=DAILY;BYHOUR=9',1798293743270,'recurring',NULL);
        CREATE TABLE automation_runs(automation_id,created_at,result_success);
        INSERT INTO automation_runs VALUES('x',1798293743270,0);""")
        def read():
            return wf.build_snapshot({'sources':['WorkBuddy']},self.home,self.home,now='2026-12-27 22:00')
        self.assertEqual(list(read()['watch']['issues'].values()),['error'])
        c.executescript('ALTER TABLE automations ADD COLUMN deleted_at; UPDATE automations SET deleted_at=0;')
        self.assertTrue(read()['watch']['issues'])
        c.executescript('UPDATE automations SET deleted_at=1798293744270;')
        snap=read()
        f=snap['flows'][0]
        self.assertEqual((f['flag'],f['when'],f['next'],f['slots']),('停用','已删除','',[]))
        self.assertEqual(snap['events'][0]['result'],'运行失败')
        self.assertFalse(snap['watch']['issues'] or snap['watch']['gaps'])
        self.assertNotIn('watchId',f)

    def test_count_one_has_no_recurring_slot(self):
        p=self.home/'.codex/sqlite/codex.db'
        p.parent.mkdir(parents=True)
        c=sqlite3.connect(p)
        self.addCleanup(c.close)
        c.executescript("""CREATE TABLE automations(id,name,status,rrule,next_run_at);
        CREATE TABLE automation_runs(automation_id,created_at,status);
        INSERT INTO automations VALUES('once','次日复核','ACTIVE','RRULE:FREQ=DAILY;BYHOUR=8;COUNT=1','2026-12-28T00:30:00Z');
        INSERT INTO automations VALUES('end','已结束','ACTIVE','FREQ=WEEKLY;COUNT=1;BYDAY=TU',NULL);
        INSERT INTO automations VALUES('repeat','重复','ACTIVE','FREQ=WEEKLY;COUNT=10;BYDAY=TU;BYHOUR=22;BYMINUTE=20',NULL);""")
        snap=wf.build_snapshot({'sources':['Codex']},self.home,self.home,now='2026-12-27 22:00')
        rows={f['name']:f for f in snap['flows']}
        one=rows['次日复核']
        self.assertEqual((one['when'],one['slots']),('单次 2026-12-28 08:30',[]))
        self.assertEqual(rows['已结束']['flag'],'历史单次')
        self.assertNotIn('watchId',rows['已结束'])
        self.assertEqual(rows['重复']['slots'],[[2,'22:20']])
        self.assertFalse(snap['watch']['issues'])
        self.assertIn('单次计划',wf.render_page(snap))

    @patch('server.workflows.subprocess.run')
    def test_launchd_disabled_and_failed(self, run):
        key='org.example.local'
        cfg={'sources':['launchd'],'agents':{key:dict(name='本机检查')}}
        path=self.home/'Library/LaunchAgents'/(key+'.plist')
        path.parent.mkdir(parents=True)
        path.write_bytes(plistlib.dumps(dict(StartCalendarInterval=dict(Hour=8))))
        def read(loaded,disabled):
            run.side_effect=lambda args,**kw:Mock(returncode=0,stdout=loaded if args[1]=='list' else disabled)
            return wf.build_snapshot(cfg,self.home,self.home,now='2026-12-27 22:00')
        snap=read('- 0 other','"'+key+'" => disabled')
        f=snap['flows'][0]
        self.assertEqual((f['flag'],f['slots']),('停用',[]))
        self.assertFalse(snap['watch']['issues'])
        self.assertEqual(read('- 1 '+key,'')['flows'][0]['issue'],'error')
        self.assertEqual(read('- 0 other','')['flows'][0]['flag'],'待核验')
        self.assertFalse(read('- 0 '+key,'')['watch']['issues'])

    def test_codex(self):
        p=self.home/'.codex/sqlite/codex.db'
        p.parent.mkdir(parents=True)
        c=sqlite3.connect(p)
        c.executescript("""CREATE TABLE automations(id,name,status,rrule,next_run_at,prompt);
        INSERT INTO automations VALUES('x','定时复查','ACTIVE','FREQ=DAILY;BYHOUR=9',NULL,'禁止打印正文');
        CREATE TABLE automation_runs(automation_id,created_at,status);
        INSERT INTO automation_runs VALUES('x',1798293743270,'PENDING_REVIEW');""")
        c.close()
        snap=wf.build_snapshot({'sources':['Codex'],'flows':[{'id':'daily','ref':'Codex:x'}]},self.home,self.home)
        self.assertEqual(len(snap['flows']),1)
        self.assertEqual(snap['events'][0]['result'],'已触发')
        self.assertNotIn('禁止打印正文',json.dumps(snap,ensure_ascii=False))
        self.assertEqual(snap['flows'][0]['id'],'daily')


if __name__=='__main__':
    unittest.main()
