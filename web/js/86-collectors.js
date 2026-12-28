/*
 * [INPUT]: 标准采集包、选题库、工作流、AI 协作、返工记录、AI 写作与只读配套插件摘要。
 * [OUTPUT]: 按名称、用途和兼容性筛选，展示本机向导、账号验证、安装及选题升级操作。
 * [POS]: 插件库。配套插件只读，不能进入标准安装器。
 * [PROTOCOL]: Update this header on change, then check AGENTS.md
 */
let standardCollectors=[], collectorBusy=false, catalogRefreshing=false, catalogCheckedAt=0, collectorRevision=0, catalogReread=false;
let companionPlugins=[], collectorFilter="all";
const collectorExpanded=new Set();
const collectorSymbols={
  x:"M4 4h4l12 16h-4zM20 4l-6.4 7.3M4 20l6.4-7.3",
  xhs:"M6 4h12a2 2 0 0 1 2 2v14H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2ZM8 4v16M12 9h4m-4 4h3",
  "ai-collab":"M2 20v-2c0-5 12-5 12 0v2M8 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 1 0 0 7M16 4.3a3.5 3.5 0 0 1 0 6.5M17 14q5 .8 5 4v2",
  "ai-rework":"M4 10a8.5 8.5 0 1 1 1.7 7.5M4 4v6h6m-1 2 2.5 2.5L16 10",
  "ai-writing":"M4 20l1-4L17 4a2.1 2.1 0 0 1 3 3L8 19zM14 7l3 3M13 20h7",
  topics:"M9 17c0-4-4-4-4-8a7 7 0 1 1 14 0c0 4-4 4-4 8zM10 21h4M12 17v-6m-2-2 2 2 2-2",
  workflows:"M9 3h6v5H9zM3 16h6v5H3zM15 16h6v5h-6zM12 8v4m-6 4v-4h12v4",
};
function readCollectorCatalog(data){
  standardCollectors=data.items;
  wbCollab.configure(standardCollectors.find(r=>r.id==="ai-collab")||null,standardCollectors.find(r=>r.id==="ai-rework")||null);
  wbWriting.configure(standardCollectors.find(r=>r.id==="ai-writing")||null);
  wbFlows.configure(standardCollectors.find(r=>r.id==="workflows")||null);
  wbTopics.configure(standardCollectors.find(r=>r.id==="topics")||null);
  companionPlugins=(data.companions||[]).filter(c=>!data.items.some(s=>s.id===c.id));
}
function renderCollectorRow(item,companion){
  const id=esc(item.id), name=esc(item.name), open=collectorExpanded.has(id);
  const url=`https://github.com/Jascenn/daily-workbench-plugins/tree/main/${encodeURIComponent(item.id)}`;
  const flow=item.id==="workflows"&&!companion;
  const writing=item.id==="ai-writing"&&!companion;
  const pending=(item.id==="ai-rework"&&!companion&&item.enabled&&!wbCollab.review())||
    (writing&&item.ai&&!item.studio);
  const account=!companion&&item.installed&&["x","xhs"].includes(item.id);
  const label=account&&item.enabled?"已启用":pending?"待配置":writing&&item.studio&&!item.ai?"仅手写":flow&&item.enabled?(item.independent?"独立版":"内置版"):companion?"需配套工作台":item.installed?(item.enabled?"已开启":"已停用"):"可安装";
  const action=(op,title)=>`<button type="button" data-collector="${id}" data-operation="${op}" aria-label="${title} ${name}" ${collectorBusy?"disabled":""}>${title}</button>`;
  const more=`<button type="button" class="collector-details" aria-label="${open?"收起":"查看"}${name}的配套要求" data-more="${id}" aria-expanded="${open}" aria-controls="req-${id}">${open?"收起要求":"查看要求"}<svg aria-hidden="true" viewBox="0 0 24 24"><path d="m6 9 6 6 6-6"/></svg></button>`;
  const collab=["ai-collab","ai-rework"].includes(item.id)&&!companion;
  const topic=item.id==="topics"&&!companion;
  let controls=action("install","安装");
  if(companion)controls=more;
  else if(flow&&(item.enabled||item.installed))controls=item.enabled&&item.configured?action("open","打开"):
    item.enabled?action("settings","配置"):action("enable","启用");
  else if(pending)controls=action("settings","配置");
  else if(writing&&item.installed)controls=item.studio?action("open","打开"):action("enable","启用");
  else if(collab&&item.installed)controls=item.enabled?action("open","打开"):action("enable","启用");
  else if(topic&&item.installed)controls=item.enabled?action("open","打开"):action("enable","启用");
  else if(account&&!item.enabled)controls=action("connect","连接")+action("uninstall","卸载");
  else if(item.installed)controls=action(item.enabled?"disable":"enable",item.enabled?"停用":"启用")+action("uninstall","卸载");
  const description=topic&&item.upgrade?"从本地素材筛选选题。升级后可搜索 Reddit 和 YouTube":item.description;
  const topicLinks=topic?[
    item.upgrade&&item.previous!==item.available?action("install","更新到 v"+esc(item.available)):"",
    !item.installed?action("file","从文件安装"):item.upgrade?action("file","从文件更新"):"",
    item.previous?action("restore","恢复 v"+esc(item.previous)):"",
    item.installed&&item.enabled?action("disable","停用"):"",
    item.installed?action("uninstall","卸载"):""
  ].join(""):"";
  return `<section class="collector-row" aria-label="${name}" data-key="${id}">
    <svg class="collector-icon" aria-hidden="true" viewBox="0 0 24 24"><path d="${collectorSymbols[item.id]||collectorSymbols.xhs}"/></svg>
    <div class="collector-copy"><div class="collector-name"><a href="${url}" target="_blank" rel="noopener noreferrer" title="查看${name}的使用说明和截图">${name}</a><span>v${esc(item.version)}</span></div>
    <p>${esc(description?.replace(/。$/,""))}${item.id==="ai-rework"&&!companion?" · 支持独立使用":""}</p>
    ${(collab||writing)?`<div class="topic-options">${action("settings","配置与版本")}${item.installed&&item.enabled?action("disable","停用"):""}</div>`:""}
    ${flow?`<div class="topic-options">${action("settings","配置与版本")}${!item.installed&&item.enabled?action("install","安装独立包"):""}</div>`:""}
    ${topic?`<div class="topic-options">${topicLinks}</div>`:""}</div>
    <div class="collector-status ${companion?"needs-host":item.installed&&!item.enabled?"inactive":"available"}">${label}</div>
    <div class="collector-actions">${controls}</div>
    ${topic||flow||collab||writing?"":companion?`<div class="collector-requirement" id="req-${id}" ${open?"":"hidden"}>${esc(item.requirement)} <a href="${url}" target="_blank" rel="noopener noreferrer">使用说明 ↗</a></div>`:
      item.installed?`<div class="collector-requirement">${account?(item.enabled?action("connect","更换账号或重新验证"):"连接自己的账号，验证后开启采集。"):esc(item.setup||"")}</div>`:""}
  </section>`;
}
function renderCollectors(){
  const q=$("collectorSearch").value.trim().toLowerCase();
  const groups={available:standardCollectors,companion:companionPlugins};
  const counts={all:standardCollectors.length+companionPlugins.length,available:standardCollectors.length,companion:companionPlugins.length};
  for(const b of $("collectorFilters").querySelectorAll("button")){
    b.setAttribute("aria-pressed",String(b.dataset.filter===collectorFilter));
    b.querySelector("span").textContent=counts[b.dataset.filter];
  }
  const rows=[];
  for(const [type,items] of Object.entries(groups)){
    if(collectorFilter!=="all"&&type!==collectorFilter) continue;
    for(const item of items){
      const fields=[item.id,item.name,item.description,item.version,item.requirement||"",item.setup||"",...(item.keywords||[])];
      if(fields.join(" ").toLowerCase().includes(q)) rows.push(renderCollectorRow(item,type==="companion"));
    }
  }
  $("collectorRows").innerHTML=rows.join("")||(counts.all?'<div class="collector-empty">没有匹配的插件。<button type="button" data-clear>清除筛选</button></div>':"");
}
$("collectorFilters").addEventListener("click",e=>{
  const button=e.target.closest("[data-filter]");
  if(button){collectorFilter=button.dataset.filter; renderCollectors();}
});
$("collectorRows").addEventListener("click",e=>{
  if(e.target.closest("[data-clear]")){
    collectorFilter="all"; $("collectorSearch").value=""; renderCollectors(); $("collectorSearch").focus(); return;
  }
  const button=e.target.closest("[data-more]");
  if(!button) return;
  const id=button.dataset.more;
  if(collectorExpanded.has(id)) collectorExpanded.delete(id); else collectorExpanded.add(id);
  renderCollectors();
  Array.from($("collectorRows").querySelectorAll("[data-more]")).find(b=>b.dataset.more===id)?.focus({preventScroll:true});
});
async function loadCollectors(change){
  if(collectorBusy||guest||!SERVED) return;
  collectorBusy=true;
  collectorRevision++;
  renderCollectors();
  $("collectorMessage").textContent=change?"正在保存…":"正在读取…";
  try{
    const options={cache:"no-store"};
    if(change) Object.assign(options,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(change)});
    const res=await fetch("/api/plugins",options);
    const data=await res.json();
    if(!res.ok) throw new Error(data.error||"读取插件失败");
    readCollectorCatalog(data);
    $("collectorMessage").textContent="";
    if(change){
      await socialLoading;
      if(!guest){
        social=null;
        localStorage.removeItem("wb_social");
        await loadSocial();
        if(!guest) renderAll();
      }
    }
    return true;
  }catch(e){$("collectorMessage").textContent=e.message;return false;}
  finally{
    collectorBusy=false;
    renderCollectors();
    if(catalogReread){
      catalogReread=false;
      await loadCollectors();
    }
  }
}
async function refreshCollectorCatalog(){
  if(guest||!SERVED||catalogRefreshing) return;
  const revision=collectorRevision, button=$("collectorRefresh");
  catalogRefreshing=true;
  button.disabled=true;
  button.querySelector("span").textContent="正在刷新…";
  try{
    const response=await fetch("/api/plugins",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:"refresh"})});
    const data=await response.json();
    if(!response.ok) throw new Error(data.error);
    catalogCheckedAt=Date.now();
    // 安装操作和目录刷新可同时完成，重新读取两者合并后的本机状态。
    if(revision===collectorRevision){
      readCollectorCatalog(data);
      $("collectorMessage").textContent="已刷新插件目录。";
      renderCollectors();
    }else if(collectorBusy){
      catalogReread=true;
    }else{
      await loadCollectors();
    }
  }catch(e){
    $("collectorMessage").textContent= (e.message||"官方插件库刷新失败。")+" 仍可使用本机列表。";
  }finally{
    catalogRefreshing=false;
    button.disabled=false;
    button.querySelector("span").textContent="刷新目录";
  }
}
async function openCollectorSettings(){
  $("openCollectorSettings").closest("details").open=false;
  $("collectorSettings").showModal();
  $("collectorSettings").scrollTop=0;
  $("collectorSearch").value="";
  standardCollectors=[]; companionPlugins=[]; collectorExpanded.clear(); collectorFilter="all";
  renderCollectors();
  if(guest||!SERVED){$("collectorMessage").textContent="请在已登录的本地工作台管理插件。";return;}
  wbGuide.reset();
  if(await loadCollectors() && Date.now()-catalogCheckedAt>300000) refreshCollectorCatalog();
}
$("openCollectorSettings").addEventListener("click",openCollectorSettings);
$("collectorRefresh").addEventListener("click",refreshCollectorCatalog);
$("collectorSearch").addEventListener("input",renderCollectors);
$("collectorRows").addEventListener("click",e=>{
  const b=e.target.closest("button[data-operation]");
  if(!b)return;
  if(b.dataset.operation==="connect"){
    return startSetup(false,b.dataset.collector);
  }
  if(b.dataset.collector==="ai-writing")return wbWriting.manage(b.dataset.operation);
  if(b.dataset.collector==="ai-rework")return wbCollab.manage(b.dataset.operation,{},null,true);
  if(b.dataset.collector==="ai-collab")return wbCollab.manage(b.dataset.operation);
  if(b.dataset.collector==="workflows")return wbFlows.manage(b.dataset.operation);
  if(b.dataset.collector==="topics")return manageTopic(b.dataset.operation);
  loadCollectors({id:b.dataset.collector,action:b.dataset.operation});
});

async function manageTopic(action,file){
  const row=standardCollectors.find(r=>r.id==="topics");
  if(!row||collectorBusy||guest||!SERVED)return;
  if(action==="open")return wbTopics.open();
  if(action==="file")return $("topicReleaseFile").click();
  if(action==="uninstall"&&!confirm("卸载选题库？本机选题和关键词将保留，之后可以恢复。"))return;
  if(action==="restore"&&!confirm("恢复 v"+row.previous+"？选题和素材会保留。"))return;
  collectorBusy=true;collectorRevision++;
  renderCollectors();
  const info=$("collectorMessage");
  info.textContent="正在处理选题库…";
  try{
    let pkg;
    if(file){
      if(file.size>2*1024*1024)throw Error("请选择小于 2 MB 的选题包。");
      try{pkg=JSON.parse(await file.text())}catch{throw Error("请选择有效的 .wbplugin.json 文件。")}
    }
    const next=await wbTopics.change(action,pkg,row.generation);
    Object.assign(row,next);
    info.textContent=next.enabled?"选题库已开启，可从「写作 → 选题库」打开。":"本机选题和关键词已保留。";
  }catch(e){info.textContent=e.message}
  finally{
    collectorBusy=false;
    renderCollectors();
    if(catalogReread){catalogReread=false;await loadCollectors()}
  }
}
$("topicReleaseFile").addEventListener("change",e=>{
  const file=e.target.files?.[0];
  e.target.value="";
  if(file)manageTopic("install",file);
});
