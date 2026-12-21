/*
 * [INPUT]: 依赖 state、webPresence、radar、wechat、guest、secOf、todayStr、esc、notify、$ 以及 72-review-share.js 的 buildReviewShareModel / rshParseDay / rshCfg。
 * [OUTPUT]: 导出统一对内体检真源 rshCollectAuditData、复盘无 API 提示词生成器、剪贴板工具与客户详情抽屉跟进提示词面板。
 * [POS]: 与 72-review-share.js 配套的 Prompt 与自查体检子模块，确保公开分享卡与对内诊断严格隔离。
 * [PROTOCOL]: Update this header on change, then check AGENTS.md
 */
let cprState={open:false,clientId:"",tpl:"warmup",mask:true};

/* 统一对内体检真源：同时服务「对内体检」卡片与对内 Prompt，公开场景严禁调用 */
function rshCollectAuditData(m){
  const wp=(typeof webPresence!=="undefined"&&webPresence)?webPresence:null;
  const alerts=((wp&&Array.isArray(wp.alerts))?wp.alerts:[]).map(a=>({
    title:String(a&&a.title||"告警"),
    detail:String(a&&a.detail||"需要检查")
  }));

  const newsSec=(typeof secOf==="function")?secOf("news"):null;
  const newsItems=(newsSec&&Array.isArray(newsSec.items))?newsSec.items:[];
  const newsRead=newsItems.filter(x=>x&&x.read).length;
  const radarN=(typeof radar!=="undefined"&&radar&&Array.isArray(radar.items))?radar.items.length:0;
  const wordsN=(wp&&wp.words&&wp.words.latestWeek&&Array.isArray(wp.words.latestWeek.words))?wp.words.latestWeek.words.length:0;
  const inParts=[];
  if(newsItems.length) inParts.push(`RSS 已读 ${newsRead}/${newsItems.length}`);
  if(radarN) inParts.push(`雷达选题 ${radarN} 条`);
  if(wordsN) inParts.push(`本周新词 ${wordsN} 个`);
  const ioLine=inParts.length?`${inParts.join(" · ")} 对照当期本人发布 ${m.counts.posts} 篇 / 复盘沉淀 ${m.counts.reviews} 篇`:"";

  const gaps=[];
  const es=(state&&Array.isArray(state.earnings))?state.earnings:[];
  if(es.length){
    const latestE=es.map(e=>String(e&&e.date||"").slice(0,10)).filter(Boolean).sort().pop();
    const dObj=rshParseDay(latestE), tObj=rshParseDay(todayStr());
    if(dObj&&tObj){
      const gap=Math.round((tObj-dObj)/86400000);
      if(gap>7) gaps.push(`账本距上次记账已 ${gap} 天（最新 ${latestE}）`);
    }
  }
  const cs=(state&&Array.isArray(state.clients))?state.clients:[];
  if(cs.length){
    const noStatus=cs.filter(c=>!String(c&&c.status||"").trim()).length;
    if(noStatus>0) gaps.push(`客户库 ${noStatus}/${cs.length} 位未标状态`);
  }
  const wrSec=(typeof secOf==="function")?secOf("writing"):null;
  const bk=(wrSec&&Array.isArray(wrSec.books)&&wrSec.books[0])?wrSec.books[0]:null;
  if(bk&&bk.chapterCount){
    gaps.push(`原创写作进度 ${bk.writtenCount||0}/${bk.chapterCount} 章（${bk.chars||0} 字）`);
  }

  let wxPending=0;
  if(!guest&&typeof collectorEnabled==="function"&&collectorEnabled("wechat-personal")
    &&typeof wxCollectBriefItems==="function"&&typeof wechat!=="undefined"&&wechat&&wechat.available){
    wxPending=wxCollectBriefItems(wechat).filter(x=>x.needsAction&&wxBriefEffectiveState(x).state==="pending").length;
  }

  const metrics=[
    {label:"站群告警",val:`${alerts.length} 条`,sub:alerts.length?"需优先核查":"全站正常",warn:alerts.length>0},
    {label:"数据断档",val:`${gaps.length} 项`,sub:gaps.length?"待补录或收敛":"节奏完整",warn:gaps.length>0},
    {label:"输入 / 输出",val:`${newsRead} : ${m.counts.posts+m.counts.reviews}`,sub:"已读对照本人产出"},
    {label:"微信待处理",val:`${wxPending} 条`,sub:wxPending?"已隐去群名与原文":"当前已清零"}
  ];
  return {alerts,gaps,ioLine,wxPending,metrics};
}
function rshBuildSelfAudit(m){
  const a=rshCollectAuditData(m);
  const lines=[];
  if(a.alerts.length) lines.push(`- 站群告警 ${a.alerts.length} 条：${a.alerts.slice(0,3).map(x=>`${x.title}（${x.detail}）`).join("；")}`);
  if(a.ioLine) lines.push(`- 输入 vs 输出：${a.ioLine}`);
  if(a.gaps.length) lines.push(`- 数据与推进体检：${a.gaps.join("；")}`);
  if(a.wxPending>0) lines.push(`- 微信待处理压力：当前 ${a.wxPending} 条待回应（已隐去群名与原文）`);
  return lines.length?`对内自查体检（勿公开）：\n${lines.join("\n")}`:"";
}
function buildReviewPromptText(tpl,mask){
  const useMask=mask!==false;
  const pubScene=rshCfg.scene==="audit"?"overview":rshCfg.scene;
  const m=buildReviewShareModel({scene:pubScene,hideMoney:useMask,maskNames:useMask,publicOnly:useMask});
  const ctx=[
    `周期：${m.win.label}（${m.win.range}）`,
    m.summary?`本期一句总结：${m.summary}`:"",
    ...m.metrics.map(x=>`${x.label}：${x.val}（${x.sub}）`),
    m.reviews.length?`经验与复盘沉淀：\n${m.reviews.map(r=>`- ${r.name} [${r.tag}]`).join("\n")}`:"",
    m.projects.length?`${m.projectsTitle}：\n${m.projects.map(p=>`- ${p.name} [${p.tag}]`).join("\n")}`:"",
    m.posts.length?`内容发布精选：\n${m.posts.map(p=>`- ${p.title}（${p.meta}）`).join("\n")}`:"",
    m.infra.length?`站群与 AI 协作：\n${m.infra.map(it=>`- ${it.k}：${it.v}`).join("\n")}`:"",
    m.concept?`本周概念：「${m.concept.title}」${m.concept.body}`:"",
    m.anchor?`当前锚点：${m.anchor}`:""
  ].filter(Boolean).join("\n");
  if(tpl==="zsxq"){
    return `请把下面这份脱敏复盘改写为适合发在知识星球的公开短帖：\n\n${ctx}\n\n写作要求：\n- 从具体小事切入，一两句成段\n- 克制留白，少用感叹号和 emoji\n- 引号统一使用「」\n- 全文 250-350 字，不提及真实客户名或私有收入数字`;
  }
  const audit=rshBuildSelfAudit(m);
  const fullCtx=audit?`${ctx}\n\n${audit}`:ctx;
  if(tpl==="leverage"){
    return `请基于下面的复盘摘要与对内自查体检，只提炼下一阶段最值得投入的 3 件高杠杆大事（每件附验收标准与预计耗时）：\n\n${fullCtx}\n\n输出要求：短句清单，每条不超过 40 字，不要空话。`;
  }
  return `你是一位冷静、克制的个人经营教练。请基于下面的复盘摘要与对内自查体检做一次深度诊断，不要泛泛鼓励，直接指出问题：\n\n${fullCtx}\n\n请按三部分输出：\n1. 这段周期真正有效的 1-2 个动作（为什么有效）\n2. 容易被忽略的盲区、告警或数据断档\n3. 下一阶段需要砍掉或延后的 1 件事`;
}
async function rshCopyText(text,okMsg){
  try{
    if(navigator.clipboard&&navigator.clipboard.writeText){await navigator.clipboard.writeText(text);notify(okMsg,"ok");return;}
  }catch(e){}
  const ta=document.createElement("textarea");
  ta.value=text; ta.style.position="fixed"; ta.style.opacity="0";
  document.body.appendChild(ta); ta.select();
  try{document.execCommand("copy");notify(okMsg,"ok");}catch(e){notify("复制失败，请手动选中复制。","warn");}
  document.body.removeChild(ta);
}
function copyReviewPrompt(){
  const ta=$("rshPromptText");
  rshCopyText(ta?ta.value:buildReviewPromptText(rshCfg.promptTpl,rshCfg.promptMask),"已复制复盘提示词");
}
/* ── 客户详情抽屉：无 API 跟进提示词（纯只读，绝不回写 Notion） ─────── */
function buildClientFollowupPrompt(client,tpl,mask){
  const c=client||{}, useMask=mask!==false;
  const who=useMask?"对方":`${c.name||"未命名客户"}${c.wechatId?`（微信：${c.wechatId}）`:""}`;
  const days=(()=>{
    if(!c.lastContact||!/^\d{4}-\d{2}-\d{2}/.test(String(c.lastContact))) return "未知";
    const diff=Math.round((new Date(todayStr()+"T00:00:00")-new Date(String(c.lastContact).slice(0,10)+"T00:00:00"))/86400000);
    return diff>=0?`${diff} 天前`:"近期";
  })();
  const clean=t=>{
    let v=String(t||"").trim();
    if(useMask&&c.name) v=v.split(String(c.name)).join("对方");
    if(useMask&&c.wechatId) v=v.split(String(c.wechatId)).join("（已隐去联系 ID）");
    return v;
  };
  const ctx=[
    `对象：${who}`,
    `类型 / 来源：${c.customerType||"未标注"} / ${c.relationSource||"未标注"}`,
    `当前阶段：${c.status||"未标注"}（上次联系：${days}）`,
    clean(c.memo||c.note)?`背景备注：${clean(c.memo||c.note)}`:"",
    clean(c.todo)?`待办事项：${clean(c.todo)}`:""
  ].filter(Boolean).join("\n");
  const goal=tpl==="proposal"
    ?"写一条推进方案与报价确认的消息，帮对方明确下一步决策节点和时间。"
    :tpl==="repeat"
      ?"写一条交付后回访消息，确认使用效果，并顺势留一个轻量复购或转介绍的口子。"
      :"写一条不打扰、自然接上话头的温和回访消息，先关心对方近况或使用情况，不急着推销。";
  return `请帮我起草一条微信跟进消息（给两个长度版本：极简版 / 完整版）。\n\n上下文：\n${ctx}\n\n目标：${goal}\n\n风格要求：语气克制自然，一两句成段，少用感叹号和 emoji，不要客服腔。`;
}
function toggleClientPromptPanel(notionId){
  const panel=$("clientPromptPanel"); if(!panel) return;
  if(cprState.open&&cprState.clientId===String(notionId||"")){cprState.open=false;panel.hidden=true;return;}
  cprState.open=true; cprState.clientId=String(notionId||""); renderClientPromptPanel();
}
function setCprOpt(key,val){ cprState[key]=val; renderClientPromptPanel(); }
function renderClientPromptPanel(){
  const panel=$("clientPromptPanel"); if(!panel) return;
  const c=((state&&state.clients)||[]).find(x=>String(x.notionId||"")===cprState.clientId);
  if(!c){panel.hidden=true;return;}
  panel.hidden=false;
  const text=buildClientFollowupPrompt(c,cprState.tpl,cprState.mask);
  panel.innerHTML=`<div class="cpr-bar"><div class="rsh-seg">`+
    [["warmup","温和回访"],["proposal","推进方案报价"],["repeat","交付后复购"]].map(([k,lb])=>
      `<button type="button" class="btn${cprState.tpl===k?" on":""}" onclick="setCprOpt('tpl','${k}')">${lb}</button>`).join("")+
    `</div><label class="rsh-check" for="cprOptMask"><input id="cprOptMask" type="checkbox"${cprState.mask?" checked":""} onchange="setCprOpt('mask',this.checked)"><span>隐去真名与微信 ID</span></label></div>`+
    `<textarea class="cpr-textarea" id="cprPromptText" aria-label="客户跟进提示词">${esc(text)}</textarea>`+
    `<div class="cpr-foot"><span class="rsh-hint">${cprState.mask?"已替换为「对方」并隐藏微信 ID，可直接贴给任意 AI。":"提醒：当前包含真实姓名与微信 ID。"}</span>`+
    `<button type="button" class="btn primary" onclick="rshCopyText(($('cprPromptText')||{}).value||'','已复制跟进提示词')">复制提示词</button></div>`;
}
