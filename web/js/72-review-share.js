/*
 * [INPUT]: 依赖 state、social、webPresence、guest、secOf、todayStr、fmt、esc、notify、openOv 与 $；调用 73-review-prompts.js 的 rshCollectAuditData / rshCopyText / buildReviewPromptText。
 * [OUTPUT]: 提供 5 套分场景复盘分享卡片（经营全览 / 工程与 AI / 内容增长 / 年度里程碑 / 对内体检）、防误发保护与 HTML/PNG/Markdown 导出。
 * [POS]: 复盘主屏「导出分享页」弹窗的核心渲染与导出模块，严格与 73-review-prompts.js 分离职责。
 * [PROTOCOL]: Update this header on change, then check AGENTS.md
 */
const RSH_PRIVATE_RE=/私有|内部|对账|税务|报税|私密|薪资|银行卡|密码|密钥/;
const RSH_SCENES={
  overview:{
    label:"经营全览",kicker:"经营节奏",sub:"仅含可公开分享的节奏与产出",
    order:["money","posts","reviews","focus","codex","gsc","projects","sites"],
    defaults:{showMetrics:true,showConcept:true,showReviews:true,showProjects:true,showPosts:true,showInfra:true,showAnchor:true}
  },
  engineering:{
    label:"工程与 AI",kicker:"工程与 AI 战绩",sub:"聚焦 Codex 用量、实战排障、站群与搜索增长，不含账本与客户",
    order:["codex","reviews","sites","gsc","words","projects"],
    defaults:{hideMoney:true,maskNames:true,publicOnly:true,showMetrics:true,showConcept:false,showReviews:true,showProjects:false,showPosts:false,showInfra:true,showAnchor:true}
  },
  content:{
    label:"内容增长",kicker:"内容与增长周报",sub:"聚焦本人跨平台发文、独立博客与搜索曝光，不含账本与项目",
    order:["posts","gsc","visitors","words","reviews"],
    defaults:{hideMoney:true,maskNames:true,publicOnly:true,showMetrics:true,showConcept:true,showReviews:false,showProjects:false,showPosts:true,showInfra:true,showAnchor:true}
  },
  annual:{
    label:"年度里程碑",kicker:"年度里程碑",sub:"汇总全年实战沉淀、跨平台输出、交付与 AI 协作刻度",
    order:["reviews","posts","codex","money","projects","gsc","sites"],
    defaults:{period:"year",showMetrics:true,showConcept:false,showReviews:true,showProjects:true,showPosts:true,showInfra:true,showAnchor:true}
  },
  audit:{
    label:"对内体检",kicker:"内部自查 · 勿对外转发",sub:"汇总告警、输入/输出与数据断档，仅限本人自查",
    internalOnly:true,
    defaults:{}
  }
};
const RSH_DEFAULT_STATE={
  tab:"share",scene:"overview",period:"week",layout:"card",
  hideMoney:true,maskNames:true,publicOnly:true,
  showMetrics:true,showConcept:true,showReviews:true,showProjects:true,showPosts:true,showInfra:true,showAnchor:true,
  summaryOverride:"",anchorOverride:"",promptTpl:"diagnose",promptMask:true
};
let rshCfg=Object.assign({},RSH_DEFAULT_STATE);

function rshParseDay(s){
  const m=/^(\d{4})-(\d{2})-(\d{2})/.exec(String(s||""));
  return m?new Date(Number(m[1]),Number(m[2])-1,Number(m[3])):null;
}
function rshFmtDay(d){
  return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,"0")}-${String(d.getDate()).padStart(2,"0")}`;
}
function rshIsoWeek(date){
  const d=new Date(date.getFullYear(),date.getMonth(),date.getDate());
  d.setDate(d.getDate()+4-(d.getDay()||7));
  return Math.ceil((((d-new Date(d.getFullYear(),0,1))/86400000)+1)/7);
}
function rshRangeWindow(period){
  const endStr=todayStr(), end=rshParseDay(endStr)||new Date();
  const start=new Date(end.getFullYear(),end.getMonth(),end.getDate());
  let label;
  if(period==="d30"){start.setDate(start.getDate()-29);label="近 30 天复盘";}
  else if(period==="month"){start.setDate(1);label=`${end.getFullYear()} 年 ${end.getMonth()+1} 月复盘`;}
  else if(period==="year"){start.setMonth(0,1);label=`${end.getFullYear()} 年度复盘`;}
  else{start.setDate(start.getDate()-((start.getDay()+6)%7));label=`${end.getFullYear()} 第 ${rshIsoWeek(end)} 周复盘`;}
  const s=rshFmtDay(start);
  return {start:s,end:endStr,year:end.getFullYear(),label,range:`${s} 至 ${endStr}`};
}
/* 公平上期窗口：按本周期已过天数对齐（月末夹紧，避免 2 月/小月日期溢出） */
function rshPrevWindow(period,win){
  const s=rshParseDay(win.start)||new Date(), e=rshParseDay(win.end)||new Date();
  let ps, pe;
  if(period==="d30"){
    pe=new Date(s.getFullYear(),s.getMonth(),s.getDate()-1);
    ps=new Date(pe.getFullYear(),pe.getMonth(),pe.getDate()-29);
  }else if(period==="month"){
    const lastDayPrev=new Date(e.getFullYear(),e.getMonth(),0).getDate();
    ps=new Date(e.getFullYear(),e.getMonth()-1,1);
    pe=new Date(e.getFullYear(),e.getMonth()-1,Math.min(e.getDate(),lastDayPrev));
  }else if(period==="year"){
    const lastDayPrevY=new Date(e.getFullYear()-1,e.getMonth()+1,0).getDate();
    ps=new Date(e.getFullYear()-1,0,1);
    pe=new Date(e.getFullYear()-1,e.getMonth(),Math.min(e.getDate(),lastDayPrevY));
  }else{
    ps=new Date(s.getFullYear(),s.getMonth(),s.getDate()-7);
    pe=new Date(e.getFullYear(),e.getMonth(),e.getDate()-7);
  }
  return {start:rshFmtDay(ps),end:rshFmtDay(pe)};
}
function rshDeltaText(cur,prev,isPct){
  if(isPct){
    if(!(prev>0)) return "";
    const p=Math.round((cur-prev)/prev*100);
    return p>0?`较上期 +${p}%`:p<0?`较上期 ${p}%`:"持平上期";
  }
  if(cur===0&&prev===0) return "";
  if(prev===0) return "上期 0";
  const d=cur-prev;
  return d>0?`较上期 +${d}`:d<0?`较上期 ${d}`:"持平上期";
}
function rshBuildMaskMap(){
  const pairs=[], seen=new Set();
  ((state&&Array.isArray(state.clients))?state.clients:[]).forEach((c,idx)=>{
    const nm=String(c&&c.name||"").trim();
    if(nm.length>=2&&!seen.has(nm)){seen.add(nm);pairs.push([nm,`客户 ${idx<26?String.fromCharCode(65+idx):idx+1}`]);}
    const wx=String(c&&c.wechatId||"").trim();
    if(wx.length>=3&&!seen.has(wx)){seen.add(wx);pairs.push([wx,"（已隐去联系 ID）"]);}
  });
  return pairs.sort((a,b)=>b[0].length-a[0].length);
}
function rshMaskText(text,maskNames){
  let out=String(text??"");
  if(!maskNames) return out;
  rshBuildMaskMap().forEach(([raw,rep])=>{out=out.split(raw).join(rep);});
  return out;
}
function rshStripMoney(text){
  return String(text??"").replace(/[¥￥]\s*[\d,.]+/g,"（金额已隐去）");
}
function rshTrimTitle(text,maxLen){
  let s=String(text||"").replace(/\s+/g," ").trim();
  return s.length<=maxLen?s:s.slice(0,maxLen).replace(/[（(【\[,，、:：\-—·\s]+$/,"")+"…";
}
function rshReadAnchor(){
  if(String(rshCfg.anchorOverride||"").trim()) return String(rshCfg.anchorOverride).trim();
  try{
    const saved=JSON.parse(localStorage.getItem("wb_tomorrow_first")||"null");
    if(saved&&saved.text) return String(saved.text).trim();
  }catch(e){}
  return "";
}
function rshFmtTokens(n){
  const v=Number(n)||0;
  if(v>=1e8) return `${(v/1e8).toFixed(1)} 亿`;
  if(v>=1e4) return `${(v/1e4).toFixed(1)} 万`;
  return v.toLocaleString("en-US");
}
function buildReviewShareModel(overrides){
  const cfg=Object.assign({},rshCfg,overrides||{});
  const sceneId=RSH_SCENES[cfg.scene]?cfg.scene:"overview";
  const sc=RSH_SCENES[sceneId];
  const win=rshRangeWindow(cfg.period);
  const prevWin=rshPrevWindow(cfg.period,win);
  const inWin=dt=>{const d=String(dt||"").slice(0,10);return !!d&&d>=win.start&&d<=win.end;};
  const inPrev=dt=>{const d=String(dt||"").slice(0,10);return !!d&&d>=prevWin.start&&d<=prevWin.end;};
  const safe=txt=>{
    let v=rshMaskText(txt,cfg.maskNames);
    return cfg.hideMoney?rshStripMoney(v):v;
  };
  const earnings=((state&&state.earnings)||[]).filter(e=>e&&inWin(e.date));
  const net=earnings.reduce((acc,e)=>acc+(Number(e.amount)||0),0);
  const prevNet=((state&&state.earnings)||[]).filter(e=>e&&inPrev(e.date)).reduce((acc,e)=>acc+(Number(e.amount)||0),0);
  const goal=Number(state&&state.monthlyGoal)||0;
  const focusList=((state&&state.focusSessions)||[]).filter(s=>s&&s.status==="completed"&&inWin(s.date));
  const focusMin=focusList.reduce((acc,s)=>acc+Math.round((Number(s.elapsedSeconds)||0)/60),0);
  const focusTxt=focusMin>=60?`${(focusMin/60).toFixed(1)} 小时`:`${focusMin} 分钟`;

  /* 项目严格只认真实业务完成日期 doneDate / sprintEnd，杜绝 updatedAt 污染 */
  const allProjs=(state&&Array.isArray(state.projects))?state.projects:[];
  const doneInWin=allProjs.filter(p=>p&&p.status==="已完成"&&inWin(p.doneDate||p.sprintEnd))
    .sort((a,b)=>String(b.doneDate||b.sprintEnd||"").localeCompare(String(a.doneDate||a.sprintEnd||"")));
  const prevDoneN=allProjs.filter(p=>p&&p.status==="已完成"&&inPrev(p.doneDate||p.sprintEnd)).length;
  const activeProjs=allProjs.filter(p=>p&&p.status==="进行中");
  const isDoneView=doneInWin.length>0;
  const projectsTitle=isDoneView?"周期交付项目":"当前推进中项目";
  const projects=(isDoneView?doneInWin:activeProjs)
    .filter(p=>!cfg.publicOnly||!RSH_PRIVATE_RE.test(`${p.name||""} ${p.note||""}`))
    .slice(0,sceneId==="annual"?6:5)
    .map(p=>({name:rshTrimTitle(safe(p.name||"未命名项目"),26),tag:isDoneView?(String(p.doneDate||p.sprintEnd||"").slice(5,10)||"已完成"):(p.status||"进行中")}));

  /* Obsidian 复盘沉淀 */
  const rvSec=(typeof secOf==="function")?secOf("review"):null;
  const rvAll=(rvSec&&Array.isArray(rvSec.items))?rvSec.items:[];
  const d30=rshParseDay(win.end)||new Date(); d30.setDate(d30.getDate()-30);
  const rvSorted=rvAll.slice().sort((a,b)=>String(b.date||"").localeCompare(String(a.date||"")));
  const rvInWin=rvSorted.filter(it=>inWin(it.date));
  const prevRvN=rvSorted.filter(it=>inPrev(it.date)).length;
  const rvPick=(rvInWin.length?rvInWin:rvSorted.filter(it=>String(it.date||"").slice(0,10)>=rshFmtDay(d30))).slice(0,sceneId==="annual"?5:4);
  const reviews=rvPick.map(it=>({
    name:rshTrimTitle(safe(String(it.title||"未命名复盘").replace(/^调试经验[-—\s]*/,"")),26),
    tag:[it.productType||it.type||"复盘",String(it.date||"").slice(5,10)].filter(Boolean).join(" · ")
  }));

  /* 跨平台本人内容发布（严格过滤知识星球 authorMine === true） */
  const postPool=((social&&Array.isArray(social.posts))?social.posts:[])
    .filter(p=>p&&!(p.platform==="知识星球"&&p.authorMine!==true));
  const mergedWinPosts=postPool.filter(p=>inWin(p.publishedAt||p.date));
  const prevPostsN=postPool.filter(p=>inPrev(p.publishedAt||p.date)).length;
  const wp=(typeof webPresence!=="undefined"&&webPresence)?webPresence:null;
  const blogLatest=wp&&wp.blog&&wp.blog.latest;
  if(blogLatest&&blogLatest.title&&inWin(blogLatest.publishedAt)&&!mergedWinPosts.some(p=>String(p.title||"").includes(blogLatest.title))){
    mergedWinPosts.push({title:blogLatest.title,platform:"独立博客",publishedAt:blogLatest.publishedAt,metrics:{}});
  }
  const pfCounts={};
  mergedWinPosts.forEach(p=>{const pf=p.platform||"其他";pfCounts[pf]=(pfCounts[pf]||0)+1;});
  const pfSummary=Object.entries(pfCounts).sort((a,b)=>b[1]-a[1]).slice(0,2).map(([k,v])=>`${k} ${v}`).join(" · ");
  const rankedPosts=(mergedWinPosts.length?mergedWinPosts:postPool.slice(0,8)).slice().sort((a,b)=>{
    const sa=(Number(a?.metrics?.reads)||0)+(Number(a?.metrics?.likes)||0)*20;
    const sb=(Number(b?.metrics?.reads)||0)+(Number(b?.metrics?.likes)||0)*20;
    return sb!==sa?sb-sa:String(b.publishedAt||b.date||"").localeCompare(String(a.publishedAt||a.date||""));
  });
  const posts=rankedPosts.slice(0,sceneId==="content"?4:3).map(p=>{
    const reads=p?.metrics?.reads, mmdd=String(p.publishedAt||p.date||"").slice(5,10);
    return {title:rshTrimTitle(safe(p.title||p.excerpt||"未命名内容"),24),meta:`${p.platform||"平台"} · ${(typeof reads==="number"&&reads>=10)?`${reads.toLocaleString("en-US")} 读`:(mmdd||"已发布")}`};
  });

  /* 站群 / GSC / 博客 PV / Codex 周期增量 / 新词雷达 */
  const sites=(wp&&Array.isArray(wp.sites))?wp.sites:[];
  const sitesOk=sites.filter(s=>s&&s.state==="ok").length;
  const gscSites=(wp&&wp.search&&Array.isArray(wp.search.sites))?wp.search.sites:[];
  const gscImp=gscSites.reduce((acc,s)=>acc+(Number(s.impressions)||0),0);
  const gscClicks=gscSites.reduce((acc,s)=>acc+(Number(s.clicks)||0),0);
  const gscDelta=gscSites[0]&&typeof gscSites[0].deltaImpressions==="number"?Math.round(gscSites[0].deltaImpressions*100):null;
  const visitors7=Number(wp&&wp.visitors&&wp.visitors.last7Pageviews)||0;
  const codex=(wp&&wp.aiUsage&&wp.aiUsage.codex&&wp.aiUsage.codex.totalTokens)?wp.aiUsage.codex:null;
  const codexCachePct=(codex&&codex.totals&&codex.totals.input_tokens)?Math.round((codex.totals.cached_input_tokens||0)/codex.totals.input_tokens*100):null;
  const bKey={week:"week",d30:"last30d",month:"month",year:"year"}[cfg.period]||"week";
  const cp=(codex&&codex.periods&&codex.periods[bKey]&&codex.periods[bKey].tokens>0)?codex.periods[bKey]:null;
  const codexVal=cp?rshFmtTokens(cp.tokens):(codex?rshFmtTokens(codex.totalTokens):"");
  const codexSub=cp?`周期 ${cp.sessions||0} 会话`+(cp.cache_hit_pct!=null?` · 缓存 ${cp.cache_hit_pct}%`:""):(codex?`累计 ${codex.sessions||0} 会话`+(codexCachePct!==null?` · 缓存 ${codexCachePct}%`:""):"");
  const wordsN=(wp&&wp.words&&wp.words.latestWeek&&Array.isArray(wp.words.latestWeek.words))?wp.words.latestWeek.words.length:0;

  const infra=[];
  if(sites.length) infra.push({k:"站群在线",v:`${sitesOk} / ${sites.length} 站正常`});
  if(gscImp>0) infra.push({k:"GSC 28 天",v:`${gscImp.toLocaleString("en-US")} 曝光 · ${gscClicks} 点击${gscDelta!==null?` (${gscDelta>=0?"+":""}${gscDelta}%)`:""}`});
  if(visitors7>0) infra.push({k:"博客 7 日访问",v:`${visitors7.toLocaleString("en-US")} PV`});
  if(codex) infra.push({k:cp?"AI 协作（Codex 当期）":"AI 协作（Codex 累计）",v:`${codexVal} · ${codexSub}`});
  if(wordsN>0) infra.push({k:"本周新词雷达",v:`收录 ${wordsN} 个新词`});

  /* 指标候选池（按场景 order 优先排列，公开场景绝不塞零值占位，附公平环比趋势） */
  const withDelta=(base,cur,prev,isPct)=>{
    const dt=rshDeltaText(cur,prev,isPct);
    return dt?`${base} · ${dt}`:base;
  };
  const pct=((cfg.period==="month"||cfg.period==="d30")&&goal>0)?Math.min(999,Math.round(Math.max(0,net)/goal*100)):null;
  const pool={
    money:earnings.length>0?{label:cfg.hideMoney?(pct!==null?"月度达成":"记账节奏"):"净收益",val:cfg.hideMoney?(pct!==null?`目标 ${pct}%`:`记录 ${earnings.length} 笔`):fmt(net),sub:withDelta(cfg.hideMoney?(pct!==null?"按月目标折算":`周期 ${earnings.length} 笔`):`共 ${earnings.length} 笔`,net,prevNet,true)}:null,
    posts:mergedWinPosts.length>0?{label:"内容发布",val:`${mergedWinPosts.length} 篇`,sub:withDelta(pfSummary||"跨平台同步",mergedWinPosts.length,prevPostsN,false)}:null,
    reviews:rvInWin.length>0?{label:"复盘沉淀",val:`${rvInWin.length} 篇`,sub:withDelta(`累计 ${rvAll.length} 篇`,rvInWin.length,prevRvN,false)}:null,
    focus:focusMin>0?{label:"深度专注",val:focusTxt,sub:`${focusList.length} 次完成`}:null,
    codex:codex?{label:cp?"AI 协作（当期）":"AI 协作（累计）",val:codexVal,sub:codexSub}:null,
    gsc:gscImp>0?{label:"搜索曝光",val:gscImp.toLocaleString("en-US"),sub:`28 天 ${gscClicks} 点击`}:null,
    visitors:visitors7>0?{label:"博客 7 日访问",val:`${visitors7} PV`,sub:"独立站点"}:null,
    words:wordsN>0?{label:"本周新词",val:`${wordsN} 词`,sub:"信息雷达"}:null,
    projects:(doneInWin.length>0||activeProjs.length>0)?{label:doneInWin.length>0?"周期交付":"推进项目",val:`${doneInWin.length>0?doneInWin.length:activeProjs.length} 项`,sub:doneInWin.length>0?withDelta(`进行中 ${activeProjs.length} 个`,doneInWin.length,prevDoneN,false):"保持推进"}:null,
    sites:sites.length>0?{label:"站群在线",val:`${sitesOk}/${sites.length} 站`,sub:visitors7>0?`博客 7 日 ${visitors7} PV`:"运行稳定"}:null
  };
  const order=sc.order||["money","posts","reviews","focus","codex","gsc","projects","sites"];
  const metrics=order.map(k=>pool[k]).filter(Boolean).slice(0,cfg.layout==="wide"?4:3);
  if(!metrics.length) metrics.push({label:"复盘沉淀",val:`${rvAll.length} 篇`,sub:"持续累积"});

  const sceneTitle=sceneId==="annual"?`${win.year} 年度经营与创造里程碑`:sceneId==="audit"?`${win.label} · 对内体检`:sceneId==="engineering"?`${win.label} · 工程与 AI`:sceneId==="content"?`${win.label} · 内容与增长`:win.label;
  const rawConcept=(!guest&&typeof secOf==="function")?rvSec?.weeklyConcept:null;
  const concept=(rawConcept&&rawConcept.name&&rawConcept.definition)?{title:safe(rawConcept.name),body:safe(rawConcept.definition)}:null;
  const baseModel={
    cfg,sceneId,scene:sc,sceneKicker:sc.kicker,sceneTitle,sceneSub:sc.sub,
    win,metrics,projectsTitle,projects,reviews,posts,infra,concept,
    summary:safe(String(cfg.summaryOverride||"").trim()),anchor:safe(rshReadAnchor()),
    counts:{earnings:earnings.length,focusMin,focusN:focusList.length,done:doneInWin.length,active:activeProjs.length,posts:mergedWinPosts.length,reviews:rvInWin.length,reviewsTotal:rvAll.length},
    audit:null,netExact:net,goalExact:goal
  };
  /* 铁律：仅 audit 场景挂载对内体检数据，四个公开场景绝对不读取告警与断档 */
  if(sc.internalOnly&&typeof rshCollectAuditData==="function"){
    baseModel.audit=rshCollectAuditData(baseModel);
    baseModel.metrics=baseModel.audit.metrics;
  }
  return baseModel;
}
function buildReviewShareInnerHtml(m){
  const c=m.cfg;
  const head=`<div class="rsh-sheet-head">`+
    `<div class="rsh-kicker">${esc(m.sceneKicker)} · ${esc(m.win.range)}${!m.scene.internalOnly&&c.maskNames?" · 脱敏版":""}</div>`+
    `<h3 class="rsh-sheet-title">${esc(m.sceneTitle)}</h3>`+
    `<p class="rsh-sheet-sub">${esc(m.scene.internalOnly?m.sceneSub:(c.publicOnly?m.sceneSub:"含内部推进项，对外发布前请核对"))}</p>`+
    (m.summary?`<p class="rsh-summary">${esc(m.summary)}</p>`:"")+`</div>`;
  const parts=[head];
  if(m.scene.internalOnly&&m.audit){
    parts.push(`<div class="rsh-metrics">`+m.audit.metrics.map(x=>`<div><div class="rsh-m-label">${esc(x.label)}</div><div class="rsh-m-val${x.warn?" rsh-audit-warn":""}">${esc(x.val)}</div><div class="rsh-m-sub">${esc(x.sub)}</div></div>`).join("")+`</div>`);
    if(m.audit.alerts.length) parts.push(`<div class="rsh-sec"><div class="rsh-sec-h">站群告警明细</div><ul class="rsh-list">`+m.audit.alerts.map(a=>`<li class="rsh-audit-warn"><span>${esc(a.title)}</span><span class="rsh-meta">${esc(a.detail)}</span></li>`).join("")+`</ul></div>`);
    if(m.audit.gaps.length) parts.push(`<div class="rsh-sec"><div class="rsh-sec-h">数据断档与推进体检</div><ul class="rsh-list">`+m.audit.gaps.map(g=>`<li><span>${esc(g)}</span><span class="rsh-meta">待处理</span></li>`).join("")+`</ul></div>`);
    if(m.audit.ioLine) parts.push(`<div class="rsh-sec"><div class="rsh-sec-h">输入 / 输出对照</div><p class="rsh-prose">${esc(m.audit.ioLine)}</p></div>`);
    if(m.audit.wxPending>0) parts.push(`<div class="rsh-sec"><div class="rsh-sec-h">微信协同状态</div><p class="rsh-prose">当前 ${m.audit.wxPending} 条待回应（已隐去群名与原文）。</p></div>`);
    parts.push(`<div class="rsh-sheet-foot"><span class="rsh-brand">lingyi.tools 出品</span><span class="rsh-audit-warn">内部自查 · 勿对外转发</span></div>`);
    return parts.join("");
  }
  if(c.showMetrics&&m.metrics.length) parts.push(`<div class="rsh-metrics">`+m.metrics.map(x=>`<div><div class="rsh-m-label">${esc(x.label)}</div><div class="rsh-m-val">${esc(x.val)}</div><div class="rsh-m-sub">${esc(x.sub)}</div></div>`).join("")+`</div>`);
  if(c.showConcept&&m.concept) parts.push(`<div class="rsh-sec"><div class="rsh-sec-h">本周一个概念</div><p class="rsh-prose"><strong>「${esc(m.concept.title)}」</strong>${esc(m.concept.body)}</p></div>`);
  if(c.showReviews&&m.reviews.length) parts.push(`<div class="rsh-sec"><div class="rsh-sec-h">经验与复盘沉淀</div><ul class="rsh-list">`+m.reviews.map(r=>`<li><span>${esc(r.name)}</span><span class="rsh-meta">${esc(r.tag)}</span></li>`).join("")+`</ul></div>`);
  if(c.showProjects&&m.projects.length) parts.push(`<div class="rsh-sec"><div class="rsh-sec-h">${esc(m.projectsTitle)}</div><ul class="rsh-list">`+m.projects.map(p=>`<li><span>${esc(p.name)}</span><span class="rsh-meta">${esc(p.tag)}</span></li>`).join("")+`</ul></div>`);
  if(c.showPosts&&m.posts.length) parts.push(`<div class="rsh-sec"><div class="rsh-sec-h">内容发布精选</div><ul class="rsh-list">`+m.posts.map(p=>`<li><span>${esc(p.title)}</span><span class="rsh-meta">${esc(p.meta)}</span></li>`).join("")+`</ul></div>`);
  if(c.showInfra&&m.infra.length) parts.push(`<div class="rsh-sec"><div class="rsh-sec-h">站群与 AI 协作</div><div class="rsh-infra">`+m.infra.map(it=>`<div class="rsh-infra-item"><span class="rsh-infra-k">${esc(it.k)}</span><span class="rsh-infra-v">${esc(it.v)}</span></div>`).join("")+`</div></div>`);
  if(c.showAnchor&&m.anchor) parts.push(`<div class="rsh-sec"><div class="rsh-sec-h">下阶段首要锚点</div><p class="rsh-anchor-txt">${esc(m.anchor)}</p></div>`);
  parts.push(`<div class="rsh-sheet-foot"><span class="rsh-brand">lingyi.tools 出品</span><span>${c.hideMoney?"已隐去具体金额":"含金额明细"}</span></div>`);
  return parts.join("");
}
function buildReviewStandaloneHtml(overrides){
  const m=buildReviewShareModel(overrides), maxW=m.cfg.layout==="wide"?"760px":"460px";
  return `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">`+
    `<title>${esc(m.sceneTitle)}</title><style>`+
    `:root{--fs-xs:12px;--fs-sm:13px;--fs-base:15px;--fs-lg:16px;--fs-xl:20px}`+
    `body{margin:0;background:#f7f4ef;color:#1b2330;font:var(--fs-base)/1.55 -apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif;font-variant-numeric:tabular-nums;padding:36px 16px}`+
    `.rsh-sheet{max-width:${maxW};margin:0 auto;background:#fff;border:1px solid #e5dfd7;border-radius:10px;padding:28px 26px}`+
    `.rsh-sheet-head{padding-bottom:14px;border-bottom:1px solid #e5dfd7;margin-bottom:14px}`+
    `.rsh-kicker{font-size:var(--fs-xs);color:#5c6675;letter-spacing:.05em;margin-bottom:4px}`+
    `.rsh-sheet-title{margin:0;font-size:var(--fs-xl);font-weight:700}.rsh-sheet-sub{margin:4px 0 0;font-size:var(--fs-xs);color:#5c6675}`+
    `.rsh-summary{margin:8px 0 0;padding:8px 10px;border-left:2px solid #1b2330;background:#f7f4ef;font-size:var(--fs-sm);line-height:1.55}`+
    `.rsh-metrics{display:grid;grid-template-columns:repeat(${m.metrics.length},minmax(0,1fr));gap:10px;padding:10px 0 14px;border-bottom:1px solid #e5dfd7}`+
    `.rsh-m-label{font-size:var(--fs-xs);color:#5c6675}.rsh-m-val{font-size:var(--fs-lg);font-weight:700;margin-top:2px}.rsh-m-sub{font-size:var(--fs-xs);color:#7d8695;margin-top:2px}`+
    `.rsh-sec{padding:12px 0;border-bottom:1px solid #e5dfd7}.rsh-sec-h{font-size:var(--fs-xs);color:#5c6675;font-weight:600;margin:0 0 6px}`+
    `.rsh-list{margin:0;padding:0;list-style:none}.rsh-list li{display:flex;justify-content:space-between;gap:10px;font-size:var(--fs-sm);padding:4px 0}`+
    `.rsh-meta{color:#5c6675;font-size:var(--fs-xs);white-space:nowrap}.rsh-prose{margin:0;font-size:var(--fs-sm);line-height:1.6}`+
    `.rsh-infra{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px 14px;padding-top:2px}.rsh-infra-item{display:flex;flex-direction:column;gap:2px}`+
    `.rsh-infra-k{font-size:var(--fs-xs);color:#5c6675}.rsh-infra-v{font-size:var(--fs-sm);font-weight:600}.rsh-audit-warn{color:#a15c00}`+
    `.rsh-anchor-txt{margin:0;font-size:var(--fs-base);font-weight:600}.rsh-sheet-foot{margin-top:14px;padding-top:10px;border-top:1px solid #e5dfd7;display:flex;justify-content:space-between;font-size:var(--fs-xs);color:#5c6675}`+
    `.rsh-brand{font-family:Georgia,serif;font-style:italic;color:#1b2330}</style></head><body><article class="rsh-sheet">${buildReviewShareInnerHtml(m)}</article></body></html>`;
}
function rshWrapLines(ctx,text,maxW){
  const out=[];let line="";
  for(const ch of String(text||"")){
    if(ctx.measureText(line+ch).width>maxW&&line){out.push(line);line=ch;}else line+=ch;
  }
  if(line) out.push(line);
  return out;
}
function rshRenderCanvas(overrides){
  const m=buildReviewShareModel(overrides), c=m.cfg;
  const W=c.layout==="wide"?1080:750, P=c.layout==="wide"?64:52, cw=W-P*2, dpr=2;
  const tmp=document.createElement("canvas"), mc=tmp.getContext("2d");
  const fnt=sz=>`400 ${sz}px -apple-system,"PingFang SC",sans-serif`;
  let h=168;
  if(m.summary){mc.font=fnt(15);h+=rshWrapLines(mc,m.summary,cw-20).length*24+24;}
  if(c.showMetrics&&m.metrics.length) h+=112;
  if(!m.scene.internalOnly){
    if(c.showConcept&&m.concept){mc.font=fnt(17);h+=52+rshWrapLines(mc,`「${m.concept.title}」${m.concept.body}`,cw).length*27+16;}
    if(c.showReviews&&m.reviews.length) h+=50+m.reviews.length*34+16;
    if(c.showProjects&&m.projects.length) h+=50+m.projects.length*34+16;
    if(c.showPosts&&m.posts.length) h+=50+m.posts.length*34+16;
    if(c.showInfra&&m.infra.length) h+=52+Math.ceil(m.infra.length/2)*50+16;
    if(c.showAnchor&&m.anchor){mc.font=`600 18px -apple-system,"PingFang SC",sans-serif`;h+=50+rshWrapLines(mc,m.anchor,cw).length*28+14;}
  }else if(m.audit){
    if(m.audit.alerts.length) h+=50+m.audit.alerts.length*34+16;
    if(m.audit.gaps.length) h+=50+m.audit.gaps.length*34+16;
  }
  h+=86;
  const cv=document.createElement("canvas"); cv.width=W*dpr; cv.height=h*dpr;
  const ctx=cv.getContext("2d"); ctx.scale(dpr,dpr);
  ctx.fillStyle="#f7f4ef"; ctx.fillRect(0,0,W,h);
  ctx.fillStyle="#ffffff"; ctx.fillRect(28,28,W-56,h-56);
  ctx.strokeStyle="#e5dfd7"; ctx.lineWidth=1; ctx.strokeRect(28.5,28.5,W-57,h-57);
  let y=72;
  const rule=()=>{ctx.strokeStyle="#e5dfd7";ctx.beginPath();ctx.moveTo(P,y);ctx.lineTo(W-P,y);ctx.stroke();};
  ctx.fillStyle="#5c6675"; ctx.font=fnt(13); ctx.fillText(`${m.sceneKicker} · ${m.win.range}${!m.scene.internalOnly&&c.maskNames?" · 脱敏版":""}`,P,y); y+=36;
  ctx.fillStyle="#1b2330"; ctx.font=`700 28px -apple-system,"PingFang SC",sans-serif`; ctx.fillText(m.sceneTitle,P,y); y+=26;
  ctx.fillStyle="#5c6675"; ctx.font=fnt(14); ctx.fillText(m.scene.internalOnly?m.sceneSub:(c.publicOnly?m.sceneSub:"含内部推进项，对外发布前请核对"),P,y);
  if(m.summary){
    y+=16; ctx.font=fnt(15);
    const sLines=rshWrapLines(ctx,m.summary,cw-20), sh=sLines.length*24+16;
    ctx.fillStyle="#f7f4ef"; ctx.fillRect(P,y,cw,sh); ctx.fillStyle="#1b2330"; ctx.fillRect(P,y,3,sh);
    let sy=y+24; sLines.forEach(ln=>{ctx.fillText(ln,P+14,sy);sy+=24;}); y+=sh+4;
  }
  y+=20; rule();
  if((c.showMetrics||m.scene.internalOnly)&&m.metrics.length){
    y+=32; const colW=cw/m.metrics.length;
    m.metrics.forEach((x,i)=>{
      const cx=P+i*colW;
      ctx.fillStyle="#5c6675"; ctx.font=fnt(13); ctx.fillText(x.label,cx,y);
      ctx.fillStyle=x.warn?"#a15c00":"#1b2330"; ctx.font=`700 24px -apple-system,"PingFang SC",sans-serif`; ctx.fillText(x.val,cx,y+32);
      ctx.fillStyle="#7d8695"; ctx.font=fnt(12); ctx.fillText(x.sub,cx,y+54);
    });
    y+=76; rule();
  }
  const drawList=(title,items,valKey,color)=>{
    y+=30; ctx.fillStyle="#5c6675"; ctx.font=`600 13px -apple-system,"PingFang SC",sans-serif`; ctx.fillText(title,P,y); y+=28;
    items.forEach(it=>{
      const txt=typeof it==="string"?it:(it.name||it.title);
      ctx.fillStyle=color||"#1b2330"; ctx.font=fnt(16); ctx.fillText(txt,P,y);
      if(typeof it!=="string"){ctx.fillStyle="#5c6675";ctx.font=fnt(13);const rTxt=it[valKey];ctx.fillText(rTxt,W-P-ctx.measureText(rTxt).width,y);}
      y+=34;
    });
    y+=8; rule();
  };
  if(!m.scene.internalOnly){
    if(c.showConcept&&m.concept){
      y+=30; ctx.fillStyle="#5c6675"; ctx.font=`600 13px -apple-system,"PingFang SC",sans-serif`; ctx.fillText("本周一个概念",P,y); y+=26;
      ctx.fillStyle="#1b2330"; ctx.font=fnt(17); rshWrapLines(ctx,`「${m.concept.title}」${m.concept.body}`,cw).forEach(ln=>{ctx.fillText(ln,P,y);y+=27;});
      y+=12; rule();
    }
    if(c.showReviews&&m.reviews.length) drawList("经验与复盘沉淀",m.reviews,"tag");
    if(c.showProjects&&m.projects.length) drawList(m.projectsTitle,m.projects,"tag");
    if(c.showPosts&&m.posts.length) drawList("内容发布精选",m.posts,"meta");
    if(c.showInfra&&m.infra.length){
      y+=30; ctx.fillStyle="#5c6675"; ctx.font=`600 13px -apple-system,"PingFang SC",sans-serif`; ctx.fillText("站群与 AI 协作",P,y); y+=26;
      const half=cw/2;
      m.infra.forEach((it,idx)=>{const ix=P+(idx%2)*half,iy=y+Math.floor(idx/2)*50;ctx.fillStyle="#5c6675";ctx.font=fnt(12);ctx.fillText(it.k,ix,iy);ctx.fillStyle="#1b2330";ctx.font=`600 14px -apple-system,"PingFang SC",sans-serif`;ctx.fillText(it.v,ix,iy+21);});
      y+=Math.ceil(m.infra.length/2)*50+4; rule();
    }
    if(c.showAnchor&&m.anchor){
      y+=30; ctx.fillStyle="#5c6675"; ctx.font=`600 13px -apple-system,"PingFang SC",sans-serif`; ctx.fillText("下阶段首要锚点",P,y); y+=28;
      ctx.fillStyle="#1b2330"; ctx.font=`600 18px -apple-system,"PingFang SC",sans-serif`; rshWrapLines(ctx,m.anchor,cw).forEach(ln=>{ctx.fillText(ln,P,y);y+=28;});
    }
  }else if(m.audit){
    if(m.audit.alerts.length) drawList("站群告警明细",m.audit.alerts,"detail","#a15c00");
    if(m.audit.gaps.length) drawList("数据断档与推进体检",m.audit.gaps,"");
  }
  y=h-50;
  ctx.fillStyle="#1b2330"; ctx.font=`italic 14px Georgia,serif`; ctx.fillText("lingyi.tools 出品",P,y);
  const footR=m.scene.internalOnly?"内部自查 · 勿外发":(c.hideMoney?"已隐去具体金额":"含金额明细");
  ctx.fillStyle=m.scene.internalOnly?"#a15c00":"#5c6675"; ctx.font=fnt(12); ctx.fillText(footR,W-P-ctx.measureText(footR).width,y);
  return cv;
}
function renderReviewSharePng(overrides){ return rshRenderCanvas(overrides).toDataURL("image/png"); }
async function copyReviewSharePng(){
  if(RSH_SCENES[rshCfg.scene]?.internalOnly){notify("对内自查视图已锁定公开导出。","warn");return;}
  try{
    const cv=rshRenderCanvas();
    const blob=await new Promise((res,rej)=>cv.toBlob(b=>b?res(b):rej(new Error("生成图片失败")),"image/png"));
    if(navigator.clipboard&&navigator.clipboard.write&&typeof ClipboardItem!=="undefined"){
      await navigator.clipboard.write([new ClipboardItem({"image/png":blob})]);
      notify("已复制高清卡片图片，可直接粘贴","ok");
      return;
    }
    downloadReviewSharePng();
    notify("当前浏览器不支持直贴图片，已改为下载 PNG","info");
  }catch(e){
    downloadReviewSharePng();
    notify("剪贴板写入受限，已改为下载 PNG","info");
  }
}
function buildReviewShareMarkdown(overrides){
  const m=buildReviewShareModel(overrides), c=m.cfg;
  const lines=[`# ${m.sceneTitle}`,`> ${m.sceneKicker} · ${m.win.range}${!m.scene.internalOnly&&c.maskNames?" · 已脱敏":""}`,""];
  if(m.summary) lines.push(m.summary,"");
  if(m.scene.internalOnly&&m.audit){
    lines.push("## 体检总览",...m.audit.metrics.map(x=>`- ${x.label}：${x.val}（${x.sub}）`),"");
    if(m.audit.alerts.length) lines.push("## 站群告警明细",...m.audit.alerts.map(a=>`- ${a.title}（${a.detail}）`),"");
    if(m.audit.gaps.length) lines.push("## 数据断档与推进体检",...m.audit.gaps.map(g=>`- ${g}`),"");
    if(m.audit.ioLine) lines.push("## 输入 / 输出对照",m.audit.ioLine,"");
    if(m.audit.wxPending>0) lines.push("## 微信协同状态",`当前 ${m.audit.wxPending} 条待回应（已隐去群名与原文）。`,"");
    lines.push("---","内部自查 · 勿对外转发"); return lines.join("\n");
  }
  if(c.showMetrics&&m.metrics.length) lines.push("## 核心节奏",...m.metrics.map(x=>`- ${x.label}：${x.val}（${x.sub}）`),"");
  if(c.showConcept&&m.concept) lines.push("## 本周一个概念",`「${m.concept.title}」${m.concept.body}`,"");
  if(c.showReviews&&m.reviews.length) lines.push("## 经验与复盘沉淀",...m.reviews.map(r=>`- ${r.name}（${r.tag}）`),"");
  if(c.showProjects&&m.projects.length) lines.push(`## ${m.projectsTitle}`,...m.projects.map(p=>`- ${p.name}（${p.tag}）`),"");
  if(c.showPosts&&m.posts.length) lines.push("## 内容发布精选",...m.posts.map(p=>`- ${p.title}（${p.meta}）`),"");
  if(c.showInfra&&m.infra.length) lines.push("## 站群与 AI 协作",...m.infra.map(it=>`- ${it.k}：${it.v}`),"");
  if(c.showAnchor&&m.anchor) lines.push("## 下阶段首要锚点",m.anchor,"");
  lines.push("---","lingyi.tools 出品"); return lines.join("\n");
}
function downloadReviewShareHtml(){
  if(RSH_SCENES[rshCfg.scene]?.internalOnly){notify("对内自查视图已锁定公开导出。","warn");return;}
  const a=document.createElement("a"), url=URL.createObjectURL(new Blob([buildReviewStandaloneHtml()],{type:"text/html;charset=utf-8"}));
  a.href=url; a.download=`review-${rshCfg.scene}-${rshCfg.period}.html`; a.click();
  setTimeout(()=>URL.revokeObjectURL(url),1500); notify("已导出独立离线 HTML","ok");
}
function downloadReviewSharePng(){
  if(RSH_SCENES[rshCfg.scene]?.internalOnly){notify("对内自查视图已锁定公开导出。","warn");return;}
  try{const a=document.createElement("a");a.href=renderReviewSharePng();a.download=`review-${rshCfg.scene}-${rshCfg.period}.png`;a.click();notify("已导出 2x 高清 PNG","ok");}
  catch(e){notify("PNG 导出失败："+(e&&e.message||e),"warn");}
}
function copyReviewShareMarkdown(){ rshCopyText(buildReviewShareMarkdown(),RSH_SCENES[rshCfg.scene]?.internalOnly?"已复制对内自查 Markdown":"已复制复盘 Markdown"); }
function openReviewShareModal(tab){ rshCfg.tab=(tab==="prompt")?"prompt":"share"; renderReviewShareModal(); openOv("reviewShareOv"); }
function switchReviewShareTab(tab){ rshCfg.tab=(tab==="prompt")?"prompt":"share"; renderReviewShareModal(); }
function setRshOpt(key,val){ rshCfg[key]=val; renderReviewShareModal(); }
function setRshScene(sceneId){
  const sc=RSH_SCENES[sceneId]; if(!sc) return;
  rshCfg.scene=sceneId;
  if(sc.defaults) Object.assign(rshCfg,sc.defaults);
  renderReviewShareModal();
}
function renderReviewShareModal(){
  const body=$("reviewShareBody"); if(!body) return;
  $("rshTabShare")?.classList.toggle("on",rshCfg.tab==="share");
  $("rshTabPrompt")?.classList.toggle("on",rshCfg.tab==="prompt");
  if(rshCfg.tab==="prompt"){
    const text=buildReviewPromptText(rshCfg.promptTpl,rshCfg.promptMask);
    body.innerHTML=`<div class="rsh-prompt-bar"><div class="rsh-seg">`+
      [["diagnose","深度诊断"],["leverage","3 件杠杆大事"],["zsxq","知识星球公开帖"]].map(([k,lb])=>
        `<button type="button" class="btn${rshCfg.promptTpl===k?" on":""}" onclick="setRshOpt('promptTpl','${k}')">${lb}</button>`).join("")+
      `</div><label class="rsh-check" for="rshOptPromptMask"><input id="rshOptPromptMask" type="checkbox"${rshCfg.promptMask?" checked":""} onchange="setRshOpt('promptMask',this.checked)"><span>隐去具体金额与客户名</span></label></div>`+
      `<textarea class="rsh-textarea" id="rshPromptText" aria-label="复盘提示词内容">${esc(text)}</textarea>`+
      `<div class="rsh-export-bar"><span class="rsh-hint">${rshCfg.promptMask?"已隐去具体金额、私有项目与客户真名，可直接贴给任意 AI。":"提醒：当前包含原始金额与客户名称。"}</span>`+
      `<div class="rsh-btns"><button type="button" class="btn" onclick="renderReviewShareModal()">重置模板</button>`+
      `<button type="button" class="btn primary" onclick="copyReviewPrompt()">复制提示词</button></div></div>`;
    return;
  }
  const m=buildReviewShareModel(), isInternal=!!m.scene.internalOnly;
  const safeN=[rshCfg.hideMoney,rshCfg.maskNames,rshCfg.publicOnly].filter(Boolean).length;
  const sceneBar=`<div class="rsh-group"><span class="rsh-label">卡片场景</span><div class="rsh-seg">`+
    Object.entries(RSH_SCENES).map(([k,s])=>`<button type="button" class="btn${rshCfg.scene===k?" on":""}" onclick="setRshScene('${k}')">${s.label}</button>`).join("")+`</div></div>`;
  const periodBar=`<div class="rsh-group"><span class="rsh-label">复盘周期</span><div class="rsh-seg">`+
    [["week","本周"],["d30","近 30 天"],["month","本月"],["year","今年累计"]].map(([k,lb])=>
      `<button type="button" class="btn${rshCfg.period===k?" on":""}" onclick="setRshOpt('period','${k}')">${lb}</button>`).join("")+`</div></div>`;
  const pubCtrls=isInternal
    ? `<div class="rsh-group"><div class="rsh-audit-note">当前为「对内体检」视图：已锁定公开 HTML / PNG 导出，防止误发告警与内部状态。</div></div>`
    : `<div class="rsh-group"><span class="rsh-label">隐私脱敏（默认全开）</span><div class="rsh-checks">`+
        `<label class="rsh-check" for="rshOptHideMoney"><input id="rshOptHideMoney" type="checkbox"${rshCfg.hideMoney?" checked":""} onchange="setRshOpt('hideMoney',this.checked)"><span>隐藏具体金额<span class="rsh-check-hint">改显示目标达成或记录笔数</span></span></label>`+
        `<label class="rsh-check" for="rshOptMaskNames"><input id="rshOptMaskNames" type="checkbox"${rshCfg.maskNames?" checked":""} onchange="setRshOpt('maskNames',this.checked)"><span>隐去客户名与 ID<span class="rsh-check-hint">替换为「客户 A」「客户 B」</span></span></label>`+
        `<label class="rsh-check" for="rshOptPublicOnly"><input id="rshOptPublicOnly" type="checkbox"${rshCfg.publicOnly?" checked":""} onchange="setRshOpt('publicOnly',this.checked)"><span>过滤私有事项<span class="rsh-check-hint">隐藏内部、对账等私有条目</span></span></label></div></div>`+
      `<div class="rsh-group"><span class="rsh-label">包含模块</span><div class="rsh-checks">`+
        [["showMetrics","核心节奏指标"],["showConcept","本周一个概念"],["showReviews","经验与复盘沉淀"],["showProjects","项目交付与推进"],["showPosts","内容发布精选"],["showInfra","站群与 AI 协作"],["showAnchor","下阶段首要锚点"]].map(([k,lb])=>
          `<label class="rsh-check" for="rshMod_${k}"><input id="rshMod_${k}" type="checkbox"${rshCfg[k]?" checked":""} onchange="setRshOpt('${k}',this.checked)"><span>${lb}</span></label>`).join("")+`</div></div>`+
      `<div class="rsh-group"><span class="rsh-label">版式</span><div class="rsh-seg">`+
        `<button type="button" class="btn${rshCfg.layout==="card"?" on":""}" onclick="setRshOpt('layout','card')">长图卡片</button>`+
        `<button type="button" class="btn${rshCfg.layout==="wide"?" on":""}" onclick="setRshOpt('layout','wide')">宽屏归档页</button></div></div>`+
      `<div class="rsh-group"><span class="rsh-label">本期一句总结（可选）</span>`+
        `<input class="rsh-anchor-input" type="text" value="${esc(rshCfg.summaryOverride)}" placeholder="例如：打通了复盘导出与微信白名单" oninput="rshCfg.summaryOverride=this.value;const s=$('rshLiveSheet');if(s)s.innerHTML=buildReviewShareInnerHtml(buildReviewShareModel())"></div>`+
      `<div class="rsh-group"><span class="rsh-label">下阶段锚点（可选覆盖）</span>`+
        `<input class="rsh-anchor-input" type="text" value="${esc(rshCfg.anchorOverride)}" placeholder="默认读取今日收尾定的第一件事" oninput="rshCfg.anchorOverride=this.value;const s=$('rshLiveSheet');if(s)s.innerHTML=buildReviewShareInnerHtml(buildReviewShareModel())"></div>`;
  const exportBar=isInternal
    ? `<span class="rsh-hint rsh-audit-warn">对内自查视图已锁定公开导出，防止误发告警与内部状态。</span><div class="rsh-btns">`+
      `<button type="button" class="btn primary" onclick="rshCfg.promptTpl='diagnose';switchReviewShareTab('prompt')">去复制对内诊断 Prompt</button>`+
      `<button type="button" class="btn" onclick="copyReviewShareMarkdown()">复制自查 Markdown</button></div>`
    : `<span class="rsh-hint">${safeN===3?"全量脱敏已开启：敏感金额与客户真名不会写入导出源码。":`已开启 ${safeN}/3 项脱敏，外发前请确认预览内容。`}</span><div class="rsh-btns">`+
      `<button type="button" class="btn primary" onclick="copyReviewSharePng()">复制图片</button>`+
      `<button type="button" class="btn" onclick="downloadReviewSharePng()">下载 PNG</button>`+
      `<button type="button" class="btn" onclick="downloadReviewShareHtml()">下载 HTML</button>`+
      `<button type="button" class="btn" onclick="copyReviewShareMarkdown()">复制 Markdown</button></div>`;
  body.innerHTML=`<div class="rsh-grid"><aside class="rsh-ctrls">${sceneBar}${periodBar}${pubCtrls}</aside>`+
    `<div><div class="rsh-stage"><article class="rsh-sheet${rshCfg.layout==="wide"?" is-wide":""}" id="rshLiveSheet">${buildReviewShareInnerHtml(m)}</article></div>`+
    `<div class="rsh-export-bar">${exportBar}</div></div></div>`;
}
