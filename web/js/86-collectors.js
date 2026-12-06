/*
 * [INPUT]: 已登录会话的标准插件清单与安装结果。
 * [OUTPUT]: 从更多菜单或偏好设置搜索、安装、暂停和卸载插件。
 * [POS]: 设置对话框由本机接口驱动。变更后刷新自媒体视图。
 * [PROTOCOL]: Update this header on change, then check GEMINI.md
 */
let standardCollectors=[], collectorBusy=false, catalogRefreshing=false, catalogCheckedAt=0, collectorRevision=0, catalogReread=false;
function renderCollectors(){
  const query=$("collectorSearch").value.trim().toLowerCase();
  const matches=standardCollectors.filter(item=>[item.id,item.name,item.description,...(item.keywords||[])].join(" ").toLowerCase().includes(query));
  $("collectorRows").innerHTML=matches.map(item=>{
    const button=(action,text)=>`<button type="button" class="btn ghost" data-collector="${esc(item.id)}" data-operation="${action}" ${collectorBusy?"disabled":""}>${text}</button>`;
    const controls=item.installed?button(item.enabled?"disable":"enable",item.enabled?"关闭插件":"开启插件")+button("uninstall","卸载"):button("install","从插件库安装");
    return `<section class="collector-row" aria-label="${esc(item.name)}"><strong>${esc(item.name)}</strong> · ${item.installed?(item.enabled?"已开启 · 连接状态见同步结果":"已关闭"):"未安装"}<p>${esc(item.id==="x"?"在「更多 → 偏好设置 → 连接 X」验证账号。":item.setup||item.description||"")}</p><div class="collector-actions">${controls}</div></section>`;
  }).join("");
  if(query&&!matches.length) $("collectorRows").textContent="没有匹配的插件。";
}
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
    standardCollectors=data.items;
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
  button.textContent="正在刷新…";
  try{
    const response=await fetch("/api/plugins",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:"refresh"})});
    const data=await response.json();
    if(!response.ok) throw new Error(data.error);
    catalogCheckedAt=Date.now();
    // 安装操作和目录刷新可同时完成，重新读取两者合并后的本机状态。
    if(revision===collectorRevision){
      standardCollectors=data.items;
      $("collectorMessage").textContent="官方插件库已刷新。";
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
    button.textContent="刷新官方插件库";
  }
}
async function openCollectorSettings(){
  $("openCollectorSettings").closest("details").open=false;
  $("collectorSettings").showModal();
  $("collectorSearch").value="";
  standardCollectors=[];
  renderCollectors();
  if(guest||!SERVED){$("collectorMessage").textContent="请在已登录的本地工作台管理插件。";return;}
  if(await loadCollectors() && Date.now()-catalogCheckedAt>300000) refreshCollectorCatalog();
}
$("openCollectorSettings").addEventListener("click",openCollectorSettings);
$("collectorRefresh").addEventListener("click",refreshCollectorCatalog);
$("collectorSearch").addEventListener("input",renderCollectors);
$("collectorRows").addEventListener("click",e=>{
  const b=e.target.closest("button[data-operation]");
  if(b) loadCollectors({id:b.dataset.collector,action:b.dataset.operation});
});
