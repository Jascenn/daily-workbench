/*
 * [INPUT]: 已登录会话的标准插件清单与安装结果。
 * [OUTPUT]: 在更多菜单中搜索、安装、暂停和卸载插件。
 * [POS]: 设置对话框由本机接口驱动。变更后刷新自媒体视图。
 * [PROTOCOL]: Update this header on change, then check GEMINI.md
 */
let standardCollectors=[], collectorBusy=false;
function renderCollectors(){
  const query=$("collectorSearch").value.trim().toLowerCase();
  const matches=standardCollectors.filter(item=>[item.name,item.description,...item.keywords].join(" ").toLowerCase().includes(query));
  $("collectorRows").innerHTML=matches.map(item=>{
    const button=(action,text)=>`<button type="button" class="btn ghost" data-collector="${esc(item.id)}" data-operation="${action}" ${collectorBusy?"disabled":""}>${text}</button>`;
    const controls=item.installed?button(item.enabled?"disable":"enable",item.enabled?"关闭插件":"开启插件")+button("uninstall","卸载"):button("install","从插件库安装");
    return `<section class="collector-row" aria-label="${esc(item.name)}"><strong>${esc(item.name)}</strong> · ${item.installed?(item.enabled?"已开启":"已关闭"):"未安装"}<p>${esc(item.setup)}</p><div class="collector-actions">${controls}</div></section>`;
  }).join("");
  if(query&&!matches.length) $("collectorRows").textContent="没有匹配的插件。";
}
async function loadCollectors(change){
  if(collectorBusy||guest||!SERVED) return;
  collectorBusy=true;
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
  }catch(e){$("collectorMessage").textContent=e.message;}
  finally{collectorBusy=false;renderCollectors();}
}
function openCollectorSettings(){
  $("openCollectorSettings").closest("details").open=false;
  $("collectorSettings").showModal();
  $("collectorSearch").value="";
  standardCollectors=[];
  renderCollectors();
  if(guest||!SERVED){$("collectorMessage").textContent="请在已登录的本地工作台管理插件。";return;}
  loadCollectors();
}
$("openCollectorSettings").addEventListener("click",openCollectorSettings);
$("collectorSearch").addEventListener("input",renderCollectors);
$("collectorRows").addEventListener("click",e=>{
  const b=e.target.closest("button[data-operation]");
  if(b) loadCollectors({id:b.dataset.collector,action:b.dataset.operation});
});
