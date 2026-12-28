/*
 * [INPUT]: 协作分析分项开关、只读任务与交接快照。依赖 53-memory-hub 的格式化函数和全局 esc。
 * [OUTPUT]: mhubReceipt 统一判定回执。列表、详情、复制和协作分析共用结论。
 * [POS]: 总览页 AI 协作的展示层。旧结单不回写，不推断缺失指标。
 * [PROTOCOL]: Update this header on change, then check AGENTS.md
 */
const MHUB_RECEIPTS={
  open:"待认领",claimed:"进行中",failed:"执行失败",blocked:"已阻塞",approval:"待确认",
  review:"待核验",verifying:"验收中",duplicate:"重复单",verified:"已验收",completed:"已交付",unknown:"待核对"
};
let mhubReceiptFilter="";
let mhubAnalysisOpen=false;

// 只对已知的旧版回执格式作保守识别。同名、正文提及失败或自报成功都不作判据。
function mhubReceipt(t){
  const phase=String(t.phase||t.status||"");
  const result=String(t.result||"").trim();
  if(phase==="failed"||phase==="blocked") return phase;
  if(phase==="awaiting_approval") return "approval";
  if(phase==="running") return "claimed";
  if(["open","claimed","verifying","duplicate"].includes(phase)) return phase;
  if(!["done","verified","completed"].includes(phase)) return "unknown";
  if(/^hub-watcher\s+自动执行失败(?:[（(:：\s]|$)/.test(result)) return "failed";
  if(/^(?:重复单作废[：:]|为\s*task_[\w-]+\s*的重复派单)/.test(result)) return "duplicate";
  if(phase!=="done"&&(t.hasEvidence===true||(typeof t.evidence==="string"&&t.evidence.trim()))) return phase;
  return "review";
}
function mhubReceiptTone(key){
  return ({failed:"bad",blocked:"bad",approval:"warn",unknown:"warn",review:"warn",verified:"ok",completed:"ok"})[key]||"normal";
}
function mhubMark(t){
  const key=mhubReceipt(t);
  return `<span class="mhub-mark tone-${mhubReceiptTone(key)}">${MHUB_RECEIPTS[key]}</span>`;
}
function mhubNeedsNudge(t){return ["open","claimed"].includes(mhubReceipt(t));}
function mhubReceiptReason(t){
  const key=mhubReceipt(t);
  if(key==="failed"||key==="blocked"){
    const reason=String(t.failureReason||t.result||"").replace(/^hub-watcher\s+自动执行失败[^\n]*\n/,"").trim();
    return reason||"执行器未提供原因";
  }
  if(key==="review") return "有结单记录，缺少可独立核对的验收状态和证据。";
  if(key==="duplicate") return "保留原回执，不计入成功交付。";
  if(key==="unknown") return "状态未识别，需回到中枢核对。";
  return "";
}
function mhubReceiptDetail(t){
  const key=mhubReceipt(t),reason=mhubReceiptReason(t);
  const history=Array.isArray(t.retryHistory)?t.retryHistory:[];
  const section=(name,text)=>text?`<div class="mhub-drw-sec"><h4>${name}</h4><p class="mhub-drw-text">${esc(text)}</p></div>`:"";
  const count=Number.isInteger(t.retryCount)?`${t.retryCount} 次`:history.length?`已记录 ${history.length} 条`:"未上报";
  const steps=history.map(r=>[r.at&&mhubFmtTime(r.at),r.reason,r.result].filter(Boolean).join(" · ")).join("\n");
  const intervention=Number.isInteger(t.humanInterventions)?`${t.humanInterventions} 次`:"未上报";
  const failed=["failed","blocked"].includes(key);
  const labels=[["派单",true],["执行",!["open","unknown"].includes(key)],["验收",["verifying","verified","completed"].includes(key)],["交付",key==="completed"]];
  const route=["duplicate","unknown","review"].includes(key)?mhubMark(t):labels.map(([title,on],i)=>{
    const error=i===1&&failed;
    return `<span class="${error?"tone-bad":on?"mhub-step-seen":""}">${error?"执行异常":title}</span>`;
  }).join('<span aria-hidden="true">→</span>');
  return `<div class="mhub-journey">${route}</div>`+
    section(failed?"失败原因":"回执说明",reason)+
    section("验收条件",t.acceptance)+section("验收证据",t.evidence)+
    `<dl class="mhub-drw-kv"><dt>中枢状态</dt><dd>${esc(t.status||"未知")}</dd><dt>实际重试</dt><dd>${count}</dd><dt>人工介入</dt><dd>${intervention}</dd></dl>`+
    section("重试记录",steps)+section("原始回执",t.result);
}
function mhubCounts(tasks){
  const counts=new Map();
  for(const t of tasks){
    const key=mhubReceipt(t);
    counts.set(key,(counts.get(key)||0)+1);
  }
  return counts;
}
function mhubReceiptSummary(tasks,dupCount){
  const counts=mhubCounts(tasks);
  const parts=[];
  for(const [key,label] of Object.entries(MHUB_RECEIPTS)){
    if(!counts.has(key)) continue;
    const selected=key===mhubReceiptFilter;
    parts.push(`<button type="button" class="mhub-tlink mhub-count tone-${mhubReceiptTone(key)}" aria-pressed="${selected}" data-mhub-receipt="${key}">${counts.get(key)} ${label}</button>`);
  }
  if(!tasks.length) parts.push("<span>暂无任务</span>");
  if(tasks.length&&tasks.every(t=>mhubReceipt(t)==="completed")) parts.unshift('<span class="mhub-p-ok">已清零</span>');
  if(dupCount) parts.push(`<span class="mhub-p-warn">疑似重复 ${dupCount}</span>`);
  if(mhubReceiptFilter) parts.push('<button class="mhub-tlink ul" type="button" data-mhub-receipt="">全部状态</button>');
  if(wbCollab.on("analysis")) parts.push(`<button type="button" class="mhub-tlink mhub-analyze" data-mhub-analysis aria-expanded="${mhubAnalysisOpen}">${mhubAnalysisOpen?"收起分析":"协作分析"}</button>`);
  return parts;
}
function mhubFilterReceipt(key){
  mhubReceiptFilter=key===mhubReceiptFilter?"":key;
  mhubTblExpanded=false;
  mhubCollapsed=false;
  if(mhubViewMode==="pulse"&&mhubReceiptFilter) mhubExpandFromPulse();
  else renderMemoryHub();
}

// 仅使用当前快照。按北京时间的验收日或最终更新日归组，不虚构历史状态。
function mhubDaily(tasks,asOf){
  const key=stamp=>{
    const p=mhubDateParts(stamp);
    return p&&`${p.year}-${p.month}-${p.day}`;
  };
  const end=Date.parse(asOf)||Date.now();
  const days=Array.from({length:7},(_,i)=>({date:key(end-(6-i)*86400000),pass:0,fail:0,pending:0}));
  const byDate=new Map(days.map(d=>[d.date,d]));
  for(const t of tasks){
    const bucket=byDate.get(key(t.verifiedAt||t.updatedAt));
    if(!bucket) continue;
    const receipt=mhubReceipt(t);
    if(["verified","completed"].includes(receipt)) bucket.pass++;
    else if(receipt==="failed") bucket.fail++;
    else if(["review","unknown"].includes(receipt)) bucket.pending++;
  }
  for(const d of days){
    const n=d.pass+d.fail;
    d.rate=n&&!d.pending?Math.round(d.pass*100/n):null;
  }
  return days;
}

function mhubTrend(tasks,asOf){
  const days=mhubDaily(tasks,asOf);
  const lanes=days.map(d=>{
    const label=d.date.slice(5).replace("-","/");
    const value=d.rate===null?"—":d.rate+"%";
    const note=`${label} · 通过 ${d.pass} · 失败 ${d.fail} · 未核实 ${d.pending}`;
    return `<div class="mhub-day" title="${note}" aria-label="${note}，成功率 ${value}">`+
      `<div class="mhub-day-plot">${d.rate===null?"":`<i style="height:${d.rate}%"></i>`}<b>${value}</b></div>`+
      `<span>${label}</span><small>${d.pending?d.pending+" 待核":d.pass+d.fail?d.pass+"/"+(d.pass+d.fail):"无结单"}</small></div>`;
  }).join("");
  const submitted=tasks.filter(t=>Number.isInteger(t.humanInterventions)&&t.humanInterventions>=0);
  const total=submitted.reduce((s,t)=>s+t.humanInterventions,0);
  const human=!submitted.length?"未上报":`${total} 次（${submitted.length}/${tasks.length} 单上报）`;
  return `<div class="mhub-cap"><b>近 7 日成功率</b><span>人工介入 · ${human}</span></div>`+
    `<div class="mhub-days">${lanes}</div>`+
    `<div class="mhub-caption">通过 ÷（通过 + 执行失败）。按验收日或更新日统计，有待核验时留空。人工介入按全部任务汇总。</div>`;
}

function mhubAnalysis(tasks,handoffs){
  const counts=mhubCounts(tasks);
  const stages=[
    ["待认领",["open"],"normal"],["处理中",["claimed","verifying","approval"],"normal"],
    ["待核对",["review","unknown"],"warn"],["已通过",["verified","completed"],"ok"]
  ];
  const sum=keys=>keys.reduce((s,k)=>s+(counts.get(k)||0),0);
  const reported=tasks.filter(t=>Number.isInteger(t.retryCount));
  const retry=reported.length?`${reported.reduce((s,t)=>s+t.retryCount,0)} 次（${reported.length}/${tasks.length} 单上报）`:"未上报";
  const path=stages.map(([name,keys,tone])=>
    `<div><span>${name}</span><b class="tone-${tone}">${sum(keys)}</b></div>`
  ).join('<span aria-hidden="true">→</span>');
  const flows=new Map();
  for(const h of handoffs){
    const from=mhubCanonicalAgent(h.fromAgent),to=mhubCanonicalAgent(h.toAgent);
    const key=JSON.stringify([from,to]);
    if(!flows.has(key)) flows.set(key,{from,to,count:0});
    flows.get(key).count++;
  }
  const pairs=[...flows.values()].sort((a,b)=>b.count-a.count);
  const links=pairs.map(({from,to,count})=>
    `<div class="mhub-edge">${mhubAgentFlow(from,to)}<span class="mhub-rail"><i style="width:${100*count/pairs[0].count}%"></i></span><b>${count} 次</b></div>`
  ).join("");
  const panels={
    stages:`<div><div class="mhub-cap"><b>任务流程</b><span>当前阶段 · 全部 ${tasks.length} 单</span></div>`+
    `<div class="mhub-stages">${path}</div>`+
    `<div class="mhub-caption"><span class="tone-bad">${sum(["failed","blocked"])} 失败或阻塞</span>　${sum(["duplicate"])} 重复单</div><div class="mhub-caption mhub-retries">重试记录 · ${retry}</div></div>`,
    handoffs:`<div><div class="mhub-cap"><b>交接关系</b><span>最近 ${handoffs.length} 条</span></div>${links||'<span class="mhub-caption">暂无交接</span>'}</div>`,
    trend:`<div>${mhubTrend(tasks,memoryHubData?.fetchedAt)}</div>`
  };
  return '<section class="mhub-analysis" aria-label="全部任务的协作分析">'+
    wbCollab.pkg().analysis.map(key=>panels[key]).join("")+'</section>';
}
