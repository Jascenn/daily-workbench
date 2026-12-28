/*
 * [INPUT]: 依赖协作开关、52-task-receipts.js 和 /api/memory-hub 只读接口、全局 $()/esc()/notify()/guest/SERVED 与 #memoryHubDrawerOv 浮层
 * [OUTPUT]: 提供 loadMemoryHub(force)、renderMemoryHub()、openMemoryHubDrawer(kind,id)、closeMemoryHubDrawer()
 * [POS]: 总览页「AI 协作」极简只读卡片控制器（默认脉冲 1 行白条 / 双栏×柔雾无框 / 单行×微点纯字标 + 多 Agent 归一 + 右侧阅读抽屉）
 * [PROTOCOL]: Update this header on change, then check AGENTS.md
 */
const MEMORY_HUB_API="/api/memory-hub";
const MHUB_VIEW_KEY="wb_mhub_view";
const MHUB_FOLD_KEY="wb_mhub_collapsed";

let memoryHubData=null;
let memoryHubStatus="idle"; // idle | loading | ok | unconfigured | error
let memoryHubError="";

const mhubAgentMeta={
  codex:{label:"Codex",cls:"mhub-tag-codex"},
  muse:{label:"Muse",cls:"mhub-tag-muse"},
  antigravity:{label:"Antigravity",cls:"mhub-tag-antigravity"},
  claude:{label:"Claude",cls:"mhub-tag-claude"},
  "grok-bot":{label:"Grok Bot",cls:"mhub-tag-grok-bot"},
  todayai:{label:"TodayAI",cls:"mhub-tag-todayai"},
  openclaw:{label:"OpenClaw",cls:"mhub-tag-openclaw"}
};
const mhubPaletteCls=["mhub-tag-p0","mhub-tag-p1","mhub-tag-p2","mhub-tag-p3","mhub-tag-p4","mhub-tag-p5"];


function mhubReadPref(key,fallback){
  try{
    if(typeof localStorage==="undefined") return fallback;
    const v=localStorage.getItem(key);
    return v===null?fallback:v;
  }catch(e){return fallback;}
}
function mhubWritePref(key,val){
  try{
    if(typeof localStorage!=="undefined") localStorage.setItem(key,val);
  }catch(e){}
}

function mhubNormalizeView(val){
  if(val==="table"||val==="single") return "single";
  if(val==="board"||val==="split") return "split";
  if(val==="pulse") return "pulse";
  return "pulse";
}

let mhubViewMode=mhubNormalizeView(mhubReadPref(MHUB_VIEW_KEY,"pulse"));
let mhubLastOpenView=mhubViewMode==="pulse"?"split":mhubViewMode;
let mhubCollapsed=mhubReadPref(MHUB_FOLD_KEY,"0")==="1";
let mhubAgentFilter="all";
let mhubTblExpanded=false;
let mhubHoExpanded=false;
let mhubDrawerKind="";
let mhubDrawerId="";

function mhubNorm(s){return String(s||"").trim().toLowerCase();}

function mhubCanonicalAgent(name){
  const raw=String(name||"").trim().toLowerCase();
  if(!raw) return "";
  const compact=raw.replace(/[\s_-]+/g,"-").replace(/^-+|-+$/g,"");
  const aliases=wbCollab.pkg()?.agents||{};
  return Object.hasOwn(aliases,compact)?aliases[compact]:compact;
}

function mhubFormatUnknownLabel(raw){
  const s=String(raw||"").trim();
  if(!s) return "未指派";
  if(/[A-Z]/.test(s)) return s;
  return s.split(/[\s_-]+/).filter(Boolean).map(w=>w.charAt(0).toUpperCase()+w.slice(1)).join(" ");
}

function mhubHashPaletteCls(key){
  if(!key) return "mhub-tag-other";
  let h=0;
  for(let i=0;i<key.length;i++){
    h=((h<<5)-h+key.charCodeAt(i))|0;
  }
  return mhubPaletteCls[Math.abs(h)%mhubPaletteCls.length];
}

function mhubDateParts(iso){
  if(!iso) return null;
  const d=new Date(iso);
  if(Number.isNaN(d.getTime())) return null;
  const parts={};
  new Intl.DateTimeFormat("zh-CN",{
    timeZone:"Asia/Shanghai",year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hour12:false
  }).formatToParts(d).forEach(p=>{parts[p.type]=p.value;});
  return parts;
}

function mhubFmtTime(iso){
  if(!iso) return "—";
  const p=mhubDateParts(iso);
  if(!p) return String(iso).slice(0,16).replace("T"," ");
  return `${p.month}-${p.day} ${p.hour}:${p.minute}`;
}

function mhubFmtShortTime(iso){
  if(!iso) return "—";
  const p=mhubDateParts(iso);
  if(!p) return String(iso).slice(11,16)||String(iso).slice(5,10)||"—";
  const nowP=mhubDateParts(new Date().toISOString());
  if(nowP&&p.year===nowP.year&&p.month===nowP.month&&p.day===nowP.day){
    return `${p.hour}:${p.minute}`;
  }
  return `${p.month}-${p.day}`;
}

function mhubWaitDuration(iso){
  if(!iso) return "";
  const ts=Date.parse(iso);
  if(Number.isNaN(ts)) return "";
  const diffMin=Math.floor((Date.now()-ts)/60000);
  if(diffMin<1) return "刚刚";
  if(diffMin<60) return diffMin+"m";
  const diffH=Math.floor(diffMin/60);
  if(diffH<24) return diffH+"h";
  return Math.floor(diffH/24)+"d";
}

function mhubCleanText(text){
  const raw=String(text||"").replace(/\r\n/g,"\n").trim();
  if(!raw) return "";
  const lines=raw.split("\n").map(line=>
    line.trim()
      .replace(/^[-*•]\s+/,"")
      .replace(/^(?:\[(?:Fact|Proposal|Open|Done|Note|\d{4}-\d{2}-\d{2}[^\]]*)\]\s*)+/i,"")
      .trim()
  ).filter(Boolean);
  const joined=lines.join(" ");
  return joined.length>120?joined.slice(0,120)+"…":joined;
}

function mhubExtractKeypoint(task){
  if(!task) return "";
  if(task.status==="done"&&task.result) return mhubCleanText(task.result);
  return mhubCleanText(task.detail||task.result||"");
}

function mhubDupKey(t){
  return JSON.stringify([mhubNorm(t.title),mhubCanonicalAgent(t.assignee),mhubCanonicalAgent(t.createdBy)]);
}
function mhubDupTitleSet(activeTasks){
  const map=new Map();
  for(const t of activeTasks){
    const k=mhubDupKey(t);
    if(k) map.set(k,(map.get(k)||0)+1);
  }
  const dup=new Set();
  for(const [k,cnt] of map.entries()){
    if(cnt>=2) dup.add(k);
  }
  return dup;
}

function mhubAgentLabel(name){
  const key=mhubCanonicalAgent(name);
  if(Object.hasOwn(mhubAgentMeta,key)) return mhubAgentMeta[key].label;
  return mhubFormatUnknownLabel(name);
}

function mhubAgentTag(name,opts){
  const key=mhubCanonicalAgent(name);
  const meta=Object.hasOwn(mhubAgentMeta,key)?mhubAgentMeta[key]:null;
  const label=meta?meta.label:mhubFormatUnknownLabel(name);
  const cls=meta?meta.cls:mhubHashPaletteCls(key);
  if(opts&&opts.filter){
    const active=mhubAgentFilter===key;
    return `<button class="mhub-tag ${cls} mhub-filter${active?" is-active":""}" type="button" data-mhub-filter="${esc(key)}" aria-pressed="${active}">${esc(label)}</button>`;
  }
  return `<span class="mhub-tag ${cls}">${esc(label)}</span>`;
}

function mhubAgentFlow(from,to){
  return `<span class="mhub-flow">${mhubAgentTag(from||"未知")}<span class="mhub-arrow" aria-hidden="true">→</span>${mhubAgentTag(to||"全体")}</span>`;
}

function mhubApplyThemeClasses(){
  const card=$("memoryHubCard");
  const ov=$("memoryHubDrawerOv");
  const isSoft=mhubViewMode==="split";
  if(card&&card.classList){
    card.classList.toggle("is-tag-soft",isSoft);
    card.classList.toggle("is-tag-dot",!isSoft);
  }
  if(ov&&ov.classList){
    ov.classList.toggle("is-tag-soft",isSoft);
    ov.classList.toggle("is-tag-dot",!isSoft);
  }
}

async function mhubCopyText(text,msg){
  if(!text) return;
  try{
    if(navigator&&navigator.clipboard&&typeof navigator.clipboard.writeText==="function"){
      await navigator.clipboard.writeText(text);
      if(typeof notify==="function") notify(msg||"已复制","ok");
      return;
    }
  }catch(e){}
  if(typeof notify==="function") notify(msg||text,"info");
}

function mhubBuildTaskPrompt(t){
  const kp=mhubExtractKeypoint(t);
  if(!mhubNeedsNudge(t)){
    const state=MHUB_RECEIPTS[mhubReceipt(t)];
    return [`【${state}】${t.title}（${mhubAgentLabel(t.assignee)}）`,mhubReceiptReason(t),
      t.evidence&&`证据：${t.evidence}`,t.result&&`回执：${t.result}`].filter(Boolean).join("\n");
  }
  return `请 ${mhubAgentLabel(t.assignee)||"对应助手"} 认领并处理记忆中枢任务「${t.title}」（编号：${t.id}）。\n要点：${kp||t.detail||"请查阅完整说明"}\n完成后请回写结果并留交接单。`;
}

function mhubBuildHandoffPrompt(h){
  const refs=h.refs?`\n关联引用：${h.refs}`:"";
  return `请 ${mhubAgentLabel(h.toAgent)||"接收助手"} 查收来自 ${mhubAgentLabel(h.fromAgent)||"协作助手"} 的交接单（编号：${h.id}）。\n摘要：${h.summary||""}${refs}`;
}

function mhubSetViewMode(mode){
  const next=mhubNormalizeView(mode);
  mhubViewMode=next;
  if(next==="pulse") mhubReceiptFilter="";
  if(next!=="pulse") mhubLastOpenView=next;
  mhubCollapsed=false;
  mhubWritePref(MHUB_FOLD_KEY,"0");
  mhubWritePref(MHUB_VIEW_KEY,next);
  renderMemoryHub();
}

function mhubExpandFromPulse(){
  mhubSetViewMode(mhubLastOpenView||"split");
}

function mhubSetAgentFilter(agentKey){
  const key=agentKey==="all"?"all":(mhubCanonicalAgent(agentKey)||"all");
  mhubAgentFilter=(key!=="all"&&mhubAgentFilter===key)?"all":key;
  mhubTblExpanded=false;
  renderMemoryHub();
}

function mhubToggleCollapse(){
  mhubCollapsed=!mhubCollapsed;
  mhubWritePref(MHUB_FOLD_KEY,mhubCollapsed?"1":"0");
  renderMemoryHub();
}

let mhubRequest=null;
function resetMemoryHub(){
    mhubRequest?.abort();
    mhubRequest=null;
    memoryHubStatus="idle";
    memoryHubError="";
    memoryHubData=null;
    mhubAnalysisOpen=false;
    mhubReceiptFilter="";
    mhubDrawerId="";
    mhubAgentFilter="all";mhubTblExpanded=false;mhubHoExpanded=false;
    closeMemoryHubDrawer();
    for(const id of ["memoryHubDrawerTitle","memoryHubDrawerBody","memoryHubDrawerId","memoryHubDrawerEyebrow"]){
      const el=$(id);
      if(el) el.innerHTML="";
    }
    renderMemoryHub();
}

async function loadMemoryHub(force){
  if(!wbCollab.hub()||!SERVED||guest){
    resetMemoryHub();
    return;
  }
  if(memoryHubStatus==="loading") return;
  const request=new AbortController();
  mhubRequest=request;
  memoryHubStatus="loading";
  memoryHubError="";
  renderMemoryHub();
  try{
    const url=force?(MEMORY_HUB_API+"?refresh=1"):MEMORY_HUB_API;
    const res=await fetch(url,{cache:"no-store",signal:request.signal});
    const json=await res.json().catch(()=>null);
    if(request.signal.aborted||!wbCollab.hub())return;
    if([401,403,409].includes(res.status)||res.ok&&json?.generation!=null&&json.generation!==wbCollab.generation()){
      resetMemoryHub();wbCollab.sync();return;
    }
    if(!res.ok||!json){
      memoryHubData=null;closeMemoryHubDrawer();
      memoryHubStatus="error";
      memoryHubError=(json&&json.error)||("读取失败（HTTP "+res.status+"）");
      renderMemoryHub();
      return;
    }
    memoryHubData=json;
    if(json.configured===false){
      memoryHubStatus="unconfigured";
    }else if(json.ok){
      memoryHubStatus="ok";
    }else{
      memoryHubStatus="error";
      memoryHubError=json.error||"读取记忆中枢失败";
    }
  }catch(e){
    if(request.signal.aborted)return;
    memoryHubData=null;closeMemoryHubDrawer();
    memoryHubStatus="error";
    memoryHubError="连不上本地服务："+(e&&e.message?e.message:"网络异常");
  }
  renderMemoryHub();
}

function mhubRenderTableTaskRow(t,dupSet){
  const st=mhubReceipt(t);
  const isDone=!mhubNeedsNudge(t);
  const isDup=!isDone&&dupSet.has(mhubDupKey(t));
  const wait=isDone?"":mhubWaitDuration(t.createdAt||t.updatedAt);
  const statParts=[mhubMark(t)];
  if(!isDone){
    if(wait) statParts.push(`<span class="mhub-sep-dot">·</span><span>${esc(wait)}</span>`);
    if(isDup) statParts.push(`<span class="mhub-sep-dot">·</span><span class="is-warn">疑似重复</span>`);
  }
  const copyLabel=isDone?"复制回执":"复制催办";
  const rowCls=isDone?"is-done":(st==="claimed"?"is-claimed":"is-open");
  const titleText=t.title||mhubExtractKeypoint(t)||"未命名任务";
  return `<div class="mhub-tbl-row ${rowCls}" role="button" tabindex="0" data-mhub-open-kind="task" data-mhub-open-id="${esc(t.id)}">`+
    `<div class="mhub-tbl-agent">${mhubAgentTag(t.assignee,{filter:true})}</div>`+
    `<div class="mhub-tbl-title">${esc(titleText)}</div>`+
    `<div class="mhub-tbl-stat">${statParts.join("")}</div>`+
    `<div class="mhub-tbl-end">`+
      `<span class="mhub-end-time">${esc(mhubFmtShortTime(t.updatedAt||t.createdAt))}</span>`+
      `<button class="mhub-end-act" type="button" data-mhub-copy-task="${esc(t.id)}">${copyLabel}</button>`+
    `</div>`+
  `</div>`;
}

function mhubRenderTableHandoffRow(h){
  const sum=mhubCleanText(h.summary||"")||String(h.summary||"")||"交接记录";
  return `<div class="mhub-tbl-row is-handoff" role="button" tabindex="0" data-mhub-open-kind="handoff" data-mhub-open-id="${esc(h.id)}">`+
    `<div class="mhub-tbl-agent">${mhubAgentFlow(h.fromAgent,h.toAgent)}</div>`+
    `<div class="mhub-tbl-title">${esc(sum)}</div>`+
    `<div class="mhub-tbl-stat"><span>交接</span></div>`+
    `<div class="mhub-tbl-end">`+
      `<span class="mhub-end-time">${esc(mhubFmtShortTime(h.createdAt))}</span>`+
      `<button class="mhub-end-act" type="button" data-mhub-copy-ho="${esc(h.id)}">复制接手</button>`+
    `</div>`+
  `</div>`;
}

function mhubRenderSplitTaskRow(t,dupSet){
  const st=mhubReceipt(t);
  const isDone=!mhubNeedsNudge(t);
  const isDup=!isDone&&dupSet.has(mhubDupKey(t));
  const wait=isDone?"":mhubWaitDuration(t.createdAt||t.updatedAt);
  const metaHtml=mhubMark(t)+(isDup?'<span class="is-warn">疑似重复</span>':"")+
    `<span class="mhub-end-time">${esc(isDone?mhubFmtShortTime(t.updatedAt||t.createdAt):wait)}</span>`;
  const copyLabel=isDone?"复制回执":"复制催办";
  const rowCls=isDone?"is-done":(st==="claimed"?"is-claimed":"is-open");
  const titleText=t.title||mhubExtractKeypoint(t)||"未命名任务";
  return `<div class="mhub-sp-row ${rowCls}" role="button" tabindex="0" data-mhub-open-kind="task" data-mhub-open-id="${esc(t.id)}">`+
    `<div class="mhub-tbl-agent">${mhubAgentTag(t.assignee,{filter:true})}</div>`+
    `<div class="mhub-tbl-title">${esc(titleText)}</div>`+
    `<div class="mhub-sp-meta">${metaHtml}<button class="mhub-end-act" type="button" data-mhub-copy-task="${esc(t.id)}">${copyLabel}</button></div>`+
  `</div>`;
}

function mhubRenderSplitHandoff(h){
  const sum=mhubCleanText(h.summary||"")||String(h.summary||"")||"交接记录";
  return `<div class="mhub-sp-ho" role="button" tabindex="0" data-mhub-open-kind="handoff" data-mhub-open-id="${esc(h.id)}">`+
    `<div class="mhub-sp-ho-h">${mhubAgentFlow(h.fromAgent,h.toAgent)}<span class="mhub-end-time">${esc(mhubFmtShortTime(h.createdAt))}</span></div>`+
    `<div class="mhub-sp-ho-sum">${esc(sum)}</div>`+
  `</div>`;
}

function mhubRenderStateCard(card,pulseText,msgHtml){
  card.classList.remove("is-collapsed","is-pulse-bar");
  card.classList.add("is-state");
  card.innerHTML=
    `<div class="mhub-top">`+
      `<div class="mhub-brand">`+
        `<h2 class="mhub-title">AI 协作</h2>`+
        `<div class="mhub-pulse"><span>${esc(pulseText)}</span></div>`+
      `</div>`+
    `</div>`+
    `<div class="mhub-state-msg">${msgHtml}</div>`;
}

function mhubBuildHeadHtml(pulseHtml,data,opts){
  const busy=memoryHubStatus==="loading";
  const syncedTxt=data&&data.fetchedAt?mhubFmtShortTime(data.fetchedAt):"只读";
  const activeChipHtml=(!mhubCollapsed&&mhubAgentFilter!=="all")
    ?`<span class="mhub-active-chip">仅看 ${esc(mhubAgentLabel(mhubAgentFilter))}<button class="mhub-tlink" type="button" data-mhub-filter="all">清除</button></span><span class="mhub-vsep" aria-hidden="true"></span>`
    :"";
  const modeSwitch=
    `<div class="mhub-vmode" role="group" aria-label="布局模式">`+
      `<button class="mhub-tlink${mhubViewMode==="pulse"?" on":""}" type="button" data-mhub-view="pulse" aria-pressed="${mhubViewMode==="pulse"}">脉冲</button>`+
      `<button class="mhub-tlink${mhubViewMode==="split"?" on":""}" type="button" data-mhub-view="split" aria-pressed="${mhubViewMode==="split"}">双栏</button>`+
      `<button class="mhub-tlink${mhubViewMode==="single"?" on":""}" type="button" data-mhub-view="single" aria-pressed="${mhubViewMode==="single"}">单行</button>`+
    `</div>`;
  const extraRight=opts&&opts.extraRight?opts.extraRight:"";
  const foldBtn=(opts&&opts.hideFold)?"":`<button class="mhub-tlink ul" type="button" data-mhub-fold="1">${mhubCollapsed?"展开":"收起"}</button>`;
  return `<div class="mhub-top">`+
    `<div class="mhub-brand">`+
      `<h2 class="mhub-title">AI 协作</h2>`+
      `<div class="mhub-pulse">${pulseHtml}</div>`+
    `</div>`+
    `<div class="mhub-tools">`+
      activeChipHtml+
      (mhubCollapsed?"":`${modeSwitch}<span class="mhub-vsep" aria-hidden="true"></span>`)+
      extraRight+
      `<button class="mhub-tlink ul" type="button" data-mhub-refresh="1" title="上次同步 ${esc(syncedTxt)}，点击刷新"${busy?" disabled":""}>${busy?"刷新中…":"刷新"}</button>`+
      foldBtn+
    `</div>`+
  `</div>`;
}

function renderMemoryHub(){
  const card=$("memoryHubCard");
  if(!card) return;
  card.hidden=!wbCollab.hub();
  if(card.hidden){card.innerHTML="";return;}
  mhubApplyThemeClasses();
  if(card.classList) card.classList.toggle("has-filter",mhubAgentFilter!=="all"||Boolean(mhubReceiptFilter));

  if(guest){
    closeMemoryHubDrawer();
    mhubRenderStateCard(card,"访客脱敏","访客模式下不读取跨 Agent 协作任务与交接记录。");
    return;
  }
  if(!SERVED){
    closeMemoryHubDrawer();
    mhubRenderStateCard(card,"离线模式","离线兜底页暂不读取记忆中枢，请通过本地服务打开。");
    return;
  }


  const data=memoryHubData;
  if(memoryHubStatus==="unconfigured"){
    mhubRenderStateCard(
      card,
      "未配置",
      (wbCollab.on("receipts")?'<button type="button" data-guide-link="tasks">管理本机任务</button> · ':"")+"尚未连接记忆中枢。接入外部回执时，再设置 <code>AGENT_MEMORY_HUB_URL</code> 与 <code>AGENT_MEMORY_HUB_TOKEN</code>。"
    );
    return;
  }
  if(memoryHubStatus==="idle"||(memoryHubStatus==="loading"&&!data)){
    mhubRenderStateCard(card,"读取中","正在从记忆中枢拉取任务与交接记录…");
    return;
  }
  if(memoryHubStatus==="error"&&!data){
    mhubRenderStateCard(
      card,
      "暂不可达",
      `${esc(memoryHubError||"读取记忆中枢失败")} <button class="mhub-tlink ul" type="button" data-mhub-refresh="1">重试</button>`
    );
    return;
  }

  const tasks=(data&&Array.isArray(data.tasks))?data.tasks:[];
  const handoffs=(data&&Array.isArray(data.handoffs))?data.handoffs:[];
  if(!wbCollab.on("receipts")){
    card.classList.remove("is-collapsed","is-pulse-bar","is-state");
    card.innerHTML='<div class="mhub-top"><h2 class="mhub-title">协作分析</h2></div>'+mhubAnalysis(tasks,handoffs);
    return;
  }
  const scoped=mhubAgentFilter==="all"?tasks:tasks.filter(t=>mhubCanonicalAgent(t.assignee)===mhubAgentFilter);
  if(mhubReceiptFilter&&!scoped.some(t=>mhubReceipt(t)===mhubReceiptFilter)) mhubReceiptFilter="";
  const active=tasks.filter(mhubNeedsNudge);
  const done=tasks.filter(t=>!mhubNeedsNudge(t));
  const dupSet=mhubDupTitleSet(active);
  const dupCount=scoped.filter(t=>mhubNeedsNudge(t)&&dupSet.has(mhubDupKey(t))).length;
  const orderedTasks=[...active,...done].filter(t=>!mhubReceiptFilter||mhubReceipt(t)===mhubReceiptFilter);
  const pulseBits=mhubReceiptSummary(scoped,dupCount);
  if(data&&data.stale) pulseBits.push(`<span class="mhub-p-warn">上次快照</span>`);
  const pulseHtml=pulseBits.join(`<span class="mhub-sep-dot">·</span>`);
  const warnHtml=data&&data.warning?`<div class="mhub-warn">${esc(data.warning)}（当前展示上次缓存）</div>`:"";
  const insights=wbCollab.on("analysis")&&mhubAnalysisOpen&&!mhubCollapsed?mhubAnalysis(tasks,handoffs):"";
  const latestHo=handoffs[0];
  const hoRows=handoffs.map(h=>
    `<div class="mhub-ho-row" role="button" tabindex="0" data-mhub-open-kind="handoff" data-mhub-open-id="${esc(h.id)}">`+
      `<div>${mhubAgentFlow(h.fromAgent,h.toAgent)}</div>`+
      `<div class="mhub-ho-sum">${esc(mhubCleanText(h.summary||"")||String(h.summary||""))}</div>`+
      `<div class="mhub-ho-end">`+
        `<span>${esc(mhubFmtShortTime(h.createdAt))}</span>`+
        `<button class="mhub-hover-act" type="button" data-mhub-copy-ho="${esc(h.id)}">复制接手</button>`+
      `</div>`+
    `</div>`
  ).join("");
  const hoDrawerHtml=handoffs.length
    ?`<div class="mhub-ho-drawer" id="memoryHubHoDrawer"${mhubHoExpanded?"":" hidden"}>${hoRows}</div>`
    :"";

  // ── 方案 C：一行折叠脉冲（清零缩为 1 行 48px 白条，有待办仅露待办行） ──
  if(mhubViewMode==="pulse"&&!mhubCollapsed){
    const busy=memoryHubStatus==="loading";
    const syncedTxt=data&&data.fetchedAt?mhubFmtShortTime(data.fetchedAt):"只读";
    if(!active.length&&!mhubAnalysisOpen&&!mhubReceiptFilter){
      card.classList.remove("is-state","is-collapsed");
      card.classList.add("is-pulse-bar");
      const hoInline=latestHo
        ?`<span class="mhub-vsep" aria-hidden="true"></span>`+
          `<button class="mhub-pb-ho" type="button" data-mhub-open-kind="handoff" data-mhub-open-id="${esc(latestHo.id)}">`+
            mhubAgentFlow(latestHo.fromAgent,latestHo.toAgent)+
            `<span class="mhub-foot-sum">${esc(mhubCleanText(latestHo.summary||"")||String(latestHo.summary||""))}</span>`+
          `</button>`
        :"";
      const pbTimeTxt=latestHo?mhubFmtShortTime(latestHo.createdAt):syncedTxt;
      card.innerHTML=warnHtml+
        `<div class="mhub-pulse-bar">`+
          `<div class="mhub-pb-left">`+
            `<h2 class="mhub-title">AI 协作</h2>`+
            `<div class="mhub-pulse">${pulseHtml}</div>`+
            hoInline+
          `</div>`+
          `<div class="mhub-pb-end">`+
            `<span class="mhub-pb-time">${esc(pbTimeTxt)}</span>`+
            `<div class="mhub-pb-acts">`+
              `<button class="mhub-tlink ul" type="button" data-mhub-pulse-expand="1">展开 (${tasks.length})</button>`+
              `<button class="mhub-tlink ul" type="button" data-mhub-refresh="1" title="上次同步 ${esc(syncedTxt)}，点击刷新"${busy?" disabled":""}>${busy?"刷新中…":"刷新"}</button>`+
            `</div>`+
          `</div>`+
        `</div>`;
      return;
    }
    card.classList.remove("is-state","is-collapsed","is-pulse-bar");
    const targetActive=scoped.filter(mhubNeedsNudge);
    const activeRows=targetActive.length
      ?targetActive.map(t=>mhubRenderTableTaskRow(t,dupSet)).join("")
      :`<div class="mhub-tbl-empty">当前没有待认领或进行中的任务</div>`;
    const headHtml=mhubBuildHeadHtml(pulseHtml,data,{
      hideFold:true,
      extraRight:`<button class="mhub-tlink ul" type="button" data-mhub-pulse-expand="1">查看全部 (${tasks.length})</button>`
    });
    card.innerHTML=headHtml+warnHtml+insights+`<div class="mhub-table">${activeRows}</div>`;
    return;
  }

  // ── 通用折起态 ──
  card.classList.remove("is-state","is-pulse-bar");
  card.classList.toggle("is-collapsed",mhubCollapsed);
  const headHtml=mhubBuildHeadHtml(pulseHtml,data);
  if(mhubCollapsed){
    card.innerHTML=headHtml;
    return;
  }

  // ── 方案 B：编辑台极轻左右双栏（最矮） ──
  if(mhubViewMode==="split"){
    const targetTasks=mhubAgentFilter==="all"
      ?orderedTasks
      :orderedTasks.filter(t=>mhubCanonicalAgent(t.assignee)===mhubAgentFilter);
    const defaultLimit=mhubReceiptFilter?orderedTasks.length:Math.max(wbCollab.pkg().preview.tasks,active.length);
    const shown=mhubTblExpanded?targetTasks:targetTasks.slice(0,defaultLimit);
    const rest=targetTasks.length-shown.length;
    const leftRows=shown.length
      ?shown.map(t=>mhubRenderSplitTaskRow(t,dupSet)).join("")
      :`<div class="mhub-tbl-empty">暂无协作任务</div>`;
    const leftMore=targetTasks.length>defaultLimit
      ?`<button class="mhub-tlink ul" type="button" data-mhub-tbl-expand="1">${mhubTblExpanded?"收起":`展开其余 ${rest} 条`}</button>`
      :`<span>点行看详情</span>`;
    const rightHos=handoffs.length
      ?handoffs.slice(0,wbCollab.pkg().preview.handoffs).map(mhubRenderSplitHandoff).join("")
      :`<div class="mhub-tbl-empty">暂无交接记录</div>`;
    const rightAct=handoffs.length>wbCollab.pkg().preview.handoffs
      ?`<button class="mhub-tlink ul" type="button" data-mhub-ho-toggle="1">${mhubHoExpanded?"收起":`全部 (${handoffs.length})`}</button>`
      :`<span>${handoffs.length?`共 ${handoffs.length} 条`:"—"}</span>`;
    card.innerHTML=headHtml+warnHtml+insights+
      `<div class="mhub-split">`+
        `<div class="mhub-sp-left">`+
          `<div class="mhub-sp-head"><span>任务（${targetTasks.length}）</span>${leftMore}</div>`+
          leftRows+
        `</div>`+
        `<div class="mhub-sp-right">`+
          `<div class="mhub-sp-head"><span>交接动态</span>${rightAct}</div>`+
          rightHos+
        `</div>`+
      `</div>`+hoDrawerHtml;
    return;
  }

  // ── 方案 A / D：极简单行清单 + 底部 1 行纯白轻尾注 ──
  let mainHtml="";
  let expandBtnHtml="";
  if(mhubAgentFilter==="all"){
    const defaultLimit=mhubReceiptFilter?orderedTasks.length:Math.max(wbCollab.pkg().preview.tasks,active.length);
    const shown=mhubTblExpanded?orderedTasks:orderedTasks.slice(0,defaultLimit);
    const rest=orderedTasks.length-shown.length;
    const rowsHtml=shown.length
      ?shown.map(t=>mhubRenderTableTaskRow(t,dupSet)).join("")
      :`<div class="mhub-tbl-empty">暂无协作任务</div>`;
    if(orderedTasks.length>defaultLimit){
      expandBtnHtml=`<button class="mhub-tlink ul" type="button" data-mhub-tbl-expand="1">${mhubTblExpanded?"收起":`展开其余 ${rest} 条`}</button>`;
    }
    mainHtml=`<div class="mhub-table">${rowsHtml}</div>`;
  }else{
    const targetTasks=orderedTasks.filter(t=>mhubCanonicalAgent(t.assignee)===mhubAgentFilter);
    if(targetTasks.length){
      mainHtml=`<div class="mhub-table">${targetTasks.map(t=>mhubRenderTableTaskRow(t,dupSet)).join("")}</div>`;
    }else{
      const targetHos=handoffs.filter(h=>mhubCanonicalAgent(h.fromAgent)===mhubAgentFilter||mhubCanonicalAgent(h.toAgent)===mhubAgentFilter);
      mainHtml=targetHos.length
        ?`<div class="mhub-table">${targetHos.map(mhubRenderTableHandoffRow).join("")}</div>`
        :`<div class="mhub-tbl-empty">该助手暂无任务与交接</div>`;
    }
  }

  const hoSummaryHtml=latestHo
    ?`<div class="mhub-foot-ho">`+
        `<button class="mhub-foot-main" type="button" data-mhub-open-kind="handoff" data-mhub-open-id="${esc(latestHo.id)}">`+
          `<span class="mhub-foot-k">最新交接</span>`+
          mhubAgentFlow(latestHo.fromAgent,latestHo.toAgent)+
          `<span class="mhub-foot-sum">${esc(mhubCleanText(latestHo.summary||"")||String(latestHo.summary||""))}</span>`+
        `</button>`+
      `</div>`
    :`<div class="mhub-foot-ho"><span>暂无交接记录</span></div>`;
  const hoToggleBtn=handoffs.length
    ?`<button class="mhub-tlink ul" type="button" data-mhub-ho-toggle="1">${mhubHoExpanded?"收起交接":`全部交接 (${handoffs.length})`}</button>`
    :"";
  const footHtml=(handoffs.length||expandBtnHtml)
    ?`<div class="mhub-foot">`+
        hoSummaryHtml+
        `<div class="mhub-foot-acts">${expandBtnHtml}${hoToggleBtn}</div>`+
      `</div>`+hoDrawerHtml
    :"";

  card.innerHTML=headHtml+warnHtml+insights+mainHtml+footHtml;
}

function openMemoryHubDrawer(kind,id){
  if(!wbCollab.on("receipts")||guest||!SERVED||!memoryHubData) return;
  const ov=$("memoryHubDrawerOv");
  const eyebrow=$("memoryHubDrawerEyebrow");
  const title=$("memoryHubDrawerTitle");
  const body=$("memoryHubDrawerBody");
  const idEl=$("memoryHubDrawerId");
  const promptBtn=$("memoryHubDrawerCopyPrompt");
  if(!ov||!eyebrow||!title||!body||!idEl||!promptBtn) return;

  mhubApplyThemeClasses();
  if(kind==="task"){
    const t=(memoryHubData.tasks||[]).find(x=>x.id===id);
    if(!t) return;
    mhubDrawerKind="task";
    mhubDrawerId=t.id;
    eyebrow.innerHTML=`${mhubAgentTag(t.assignee)}<span>·</span>${mhubMark(t)}`;
    title.textContent=t.title||"未命名任务";
    idEl.textContent=t.id;
    promptBtn.textContent=mhubNeedsNudge(t)?"复制催办指令":"复制回执";
    body.innerHTML=
      `<dl class="mhub-drw-kv">`+
        `<dt>负责执行</dt><dd>${mhubAgentTag(t.assignee)}</dd>`+
        `<dt>发起协作</dt><dd>${mhubAgentTag(t.createdBy||"未知")}</dd>`+
        `<dt>更新时间</dt><dd>${esc(mhubFmtTime(t.updatedAt||t.createdAt))}</dd>`+
      `</dl>`+
      mhubReceiptDetail(t)+
      (!t.result&&mhubExtractKeypoint(t)?`<div class="mhub-drw-sec"><h4>核心要点</h4><p class="mhub-drw-text">${esc(mhubExtractKeypoint(t))}</p></div>`:"")+
      (t.detail?`<div class="mhub-drw-sec"><h4>完整说明</h4><p class="mhub-drw-text">${esc(t.detail)}</p></div>`:"");
  }else if(kind==="handoff"){
    const h=(memoryHubData.handoffs||[]).find(x=>x.id===id);
    if(!h) return;
    mhubDrawerKind="handoff";
    mhubDrawerId=h.id;
    eyebrow.innerHTML=`${mhubAgentFlow(h.fromAgent,h.toAgent)}<span>· ${esc(mhubFmtShortTime(h.createdAt))}</span>`;
    title.textContent="交接详情";
    idEl.textContent=h.id;
    promptBtn.textContent="复制接手指令";
    body.innerHTML=
      `<dl class="mhub-drw-kv">`+
        `<dt>发起方</dt><dd>${mhubAgentTag(h.fromAgent||"未知")}</dd>`+
        `<dt>接收方</dt><dd>${mhubAgentTag(h.toAgent||"全体")}</dd>`+
        `<dt>记录时间</dt><dd>${esc(mhubFmtTime(h.createdAt))}</dd>`+
      `</dl>`+
      `<div class="mhub-drw-sec"><h4>交接摘要</h4><p class="mhub-drw-text">${esc(h.summary||"无")}</p></div>`+
      (h.refs?`<div class="mhub-drw-sec"><h4>关联引用</h4><div class="mhub-drw-refs">${esc(h.refs)}</div></div>`:"");
  }else{
    return;
  }

  ov.classList.add("show");
  ov.setAttribute("aria-hidden","false");
  const closeBtn=$("memoryHubDrawerClose");
  if(closeBtn&&typeof closeBtn.focus==="function") closeBtn.focus({preventScroll:true});
}

function closeMemoryHubDrawer(){
  const ov=$("memoryHubDrawerOv");
  if(!ov) return;
  ov.classList.remove("show");
  ov.setAttribute("aria-hidden","true");
}

if(typeof document!=="undefined"&&typeof document.addEventListener==="function"&&!globalThis.__wbMemoryHubBound){
  document.addEventListener("click",e=>{
    const target=e.target;
    if(!target) return;
    if(target.id==="memoryHubDrawerOv"||target.id==="memoryHubDrawerClose"){
      closeMemoryHubDrawer();
      return;
    }
    if(target.id==="memoryHubDrawerCopyId"&&mhubDrawerId){
      mhubCopyText(mhubDrawerId,"已复制编号："+mhubDrawerId);
      return;
    }
    if(target.id==="memoryHubDrawerCopyPrompt"&&mhubDrawerId&&memoryHubData){
      if(mhubDrawerKind==="task"){
        const t=(memoryHubData.tasks||[]).find(x=>x.id===mhubDrawerId);
        if(t) mhubCopyText(mhubBuildTaskPrompt(t),mhubNeedsNudge(t)?"已复制催办指令":"已复制回执");
      }else{
        const h=(memoryHubData.handoffs||[]).find(x=>x.id===mhubDrawerId);
        if(h) mhubCopyText(mhubBuildHandoffPrompt(h),"已复制交接接手指令");
      }
      return;
    }
    if(typeof target.closest!=="function") return;

    const copyTaskBtn=target.closest("[data-mhub-copy-task]");
    if(copyTaskBtn&&memoryHubData){
      e.stopPropagation();
      const tid=copyTaskBtn.getAttribute("data-mhub-copy-task");
      const t=(memoryHubData.tasks||[]).find(x=>x.id===tid);
      if(t) mhubCopyText(mhubBuildTaskPrompt(t),mhubNeedsNudge(t)?`已复制给 ${mhubAgentLabel(t.assignee)} 的催办指令`:"已复制回执");
      return;
    }
    const copyHoBtn=target.closest("[data-mhub-copy-ho]");
    if(copyHoBtn&&memoryHubData){
      e.stopPropagation();
      const hid=copyHoBtn.getAttribute("data-mhub-copy-ho");
      const h=(memoryHubData.handoffs||[]).find(x=>x.id===hid);
      if(h) mhubCopyText(mhubBuildHandoffPrompt(h),`已复制给 ${mhubAgentLabel(h.toAgent)} 的接手指令`);
      return;
    }
    const receiptBtn=target.closest("[data-mhub-receipt]");
    if(receiptBtn){
      mhubFilterReceipt(receiptBtn.getAttribute("data-mhub-receipt"));
      return;
    }
    if(target.closest("[data-mhub-analysis]")){
      mhubAnalysisOpen=!mhubAnalysisOpen;
      mhubCollapsed=false;
      renderMemoryHub();
      return;
    }
    const filterBtn=target.closest("[data-mhub-filter]");
    if(filterBtn){
      e.stopPropagation();
      mhubSetAgentFilter(filterBtn.getAttribute("data-mhub-filter")||"all");
      return;
    }
    const viewBtn=target.closest("[data-mhub-view]");
    if(viewBtn){
      e.stopPropagation();
      mhubSetViewMode(viewBtn.getAttribute("data-mhub-view")||"pulse");
      return;
    }
    const actionBtn=target.closest("[data-mhub-refresh],[data-mhub-fold],[data-mhub-tbl-expand],[data-mhub-ho-toggle],[data-mhub-pulse-expand]");
    if(actionBtn){
      e.stopPropagation();
      if(actionBtn.hasAttribute("data-mhub-refresh")) loadMemoryHub(true);
      else if(actionBtn.hasAttribute("data-mhub-fold")) mhubToggleCollapse();
      else if(actionBtn.hasAttribute("data-mhub-tbl-expand")){mhubTblExpanded=!mhubTblExpanded;renderMemoryHub();}
      else if(actionBtn.hasAttribute("data-mhub-ho-toggle")){mhubHoExpanded=!mhubHoExpanded;renderMemoryHub();}
      else if(actionBtn.hasAttribute("data-mhub-pulse-expand")) mhubExpandFromPulse();
      return;
    }
    const openEl=target.closest("[data-mhub-open-kind][data-mhub-open-id]");
    if(openEl){
      openMemoryHubDrawer(openEl.getAttribute("data-mhub-open-kind")||"",openEl.getAttribute("data-mhub-open-id")||"");
    }
  });
  document.addEventListener("keydown",e=>{
    const t=e.target;
    if((e.key==="Enter"||e.key===" ")&&t&&typeof t.matches==="function"&&t.matches("[data-mhub-open-kind][role='button']")){
      e.preventDefault();
      openMemoryHubDrawer(t.getAttribute("data-mhub-open-kind")||"",t.getAttribute("data-mhub-open-id")||"");
    }
  });
  globalThis.__wbMemoryHubBound=true;
}
