/*
 * [INPUT]: 已登录的插件目录、写作包代次、创作中心模板和本机编辑器。
 * [OUTPUT]: 管理写作包版本、分项、入口和同源稿件请求。
 * [POS]: 只有作者主动选择时才带入编辑器副本。退出访客模式后重新读取权限。
 * [PROTOCOL]: Update this header on change, then check AGENTS.md
 */
const wbWriting=(()=>{
  const api="/api/plugins/writing";
  let info=null,serial=0,workspace=null,started=false;
  const active=()=>!!info?.studio&&!guest&&SERVED;
  const options=()=>$("awOptions");
  async function request(path,body,signal){
    if(guest||!SERVED)throw Error("请在已登录的本机工作台操作。");
    const opts={cache:"no-store",redirect:"error",signal};
    if(body)Object.assign(opts,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
    const res=await fetch(api+path,opts);
    const data=await res.json();
    if(!res.ok)throw Object.assign(Error(data.error||"写作操作失败。"),{status:res.status});
    return data;
  }
  function configure(next){
    if(guest)next=null;
    if(info&&next&&next.generation<info.generation)return;
    serial++;
    const changed=next?.generation!==info?.generation;
    info=next;
    if(!started)return;
    if(!active()||changed){
      workspace?.dispose();
      workspace=null;
    }
    $("aiWritingEntry").hidden=$("aiWritingImport").hidden=!active();
    if(options().open){
      if(info)draw();else options().close();
    }
    const row=standardCollectors.find(r=>r.id==="ai-writing");
    if(info&&row&&row!==info){Object.assign(row,info);if($("collectorSettings").open)renderCollectors();}
  }
  async function sync(){
    if(!SERVED||guest){configure(null);return;}
    const own=++serial;
    try{
      const data=await request("");
      if(own===serial)configure(data);
    }catch(e){
      if(own!==serial)return;
      if([401,403].includes(e.status))configure(null);
      else if(workspace)workspace.message("暂时无法连接本机服务，未保存的内容请保留在此窗口。");
    }
  }
  function draw(){
    const p=info;
    const button=(op,label)=>`<button type="button" data-write-op="${op}">${label}</button>`;
    const toggle=(key,label)=>`<label for="aw-${key}"><input type="checkbox" id="aw-${key}" data-toggle="${key}" ${p[key]?"checked":""}>${label}</label>`;
    $("awControls").innerHTML=`
      <div class="flow-line">${p.installed?toggle("studio","开启创作中心"):"尚未安装"}
        ${p.studio?button("open","打开创作中心"):""}</div>
      ${p.installed?toggle("ai","开启 AI 写作"):""}
      <p>${p.enabled?"九步提示词已就绪。":p.studio?"仅开启手动写作，提示词和 AI 结果区已隐藏。":"同时开启创作中心和 AI 写作即可使用九步提示词。"}</p>
      <p>本机稿件独立保存，不改动 Obsidian 原文。只在你点击复制时写入剪贴板，不会发送或发布。</p>
      <h3>版本管理</h3>
      <p>${p.installed?"已安装":"可安装"} v${esc(p.version)}</p>
      <div class="flow-actions">
        ${!p.installed?button("install","安装"):p.upgrade?button("install","更新至 v"+esc(p.available)):""}
        ${button("file",p.installed?"从文件更新":"从文件安装")}
        ${p.previous?button("restore","恢复 v"+esc(p.previous)):""}
        ${p.installed?button("uninstall","卸载"):""}
      </div>`;
    $("awControls").disabled=collectorBusy;
  }
  function settings(){
    if(guest||!info)return;
    draw();$("awNotice").textContent="";
    if(!options().open)options().showModal();
  }
  async function manage(action,values={},file){
    if(!info||collectorBusy||guest||!SERVED)return;
    if(action==="open")return open();
    if(action==="settings")return settings();
    if(action==="file")return $("awFile").click();
    if(action==="uninstall"&&!confirm("卸载 AI 写作并关闭创作中心？本机稿件会保留。"))return;
    if(action==="restore"&&!confirm("恢复 AI 写作 v"+info.previous+"？本机稿件不变。"))return;
    if(action==="enable"||action==="disable"){values.enabled=action==="enable";action="toggle";}
    const body={action,generation:info.generation,...values};
    const msg=()=>options().open?$("awNotice"):$("collectorMessage");
    const focus=document.activeElement?.dataset?.toggle;
    collectorBusy=true;collectorRevision++;
    $("awControls").disabled=true;
    msg().textContent="正在处理…";
    renderCollectors();
    try{
      if(file){
        if(file.size>65536)throw Error("请选择不超过 64 KB 的写作声明。");
        try{body.package=JSON.parse(await file.text());}catch{throw Error("请选择有效的 JSON 文件。");}
      }
      const next=await request("",body);
      if(guest)return;
      configure(next);
      if(action==="install"&&!options().open){msg().textContent="";settings();}
      msg().textContent=action==="uninstall"?"插件已卸载，稿件已保留。":
        (action==="install"||action==="restore")&&!next.enabled?"安装完成，请手动开启。":"已保存";
    }catch(e){
      if(e.status===409){await sync();catalogReread=true;}
      if(e.status===401)configure(null);
      msg().textContent=e.message;
    }finally{
      collectorBusy=false;
      if(options().open&&info){
        draw();
        if(focus)$("aw-"+focus)?.focus({preventScroll:true});
      }
      renderCollectors();
      if(catalogReread){catalogReread=false;await loadCollectors();}
    }
  }
  function open(copy=null){
    if(!active())return settings();
    if(workspace)return;
    if(options().open)options().close();
    if($("collectorSettings").open)$("collectorSettings").close();
    const generation=info.generation,controller=new AbortController();
    const drafts=async body=>{
      try{
        const data=await request("/drafts",body?{...body,generation}:null,controller.signal);
        if(!active()||controller.signal.aborted||data.generation!==generation)throw Error("写作权限已改变，请重新打开。");
        return data;
      }catch(e){
        if(!controller.signal.aborted&&[401,403].includes(e.status))configure(null);
        throw e;
      }
    };
    workspace=createWritingWorkspace(info.tasks,drafts,controller,()=>{workspace=null;});
    workspace.start(copy);
  }
  function direct(){
    if(location.hash!=="#ai-writing"||guest)return;
    history.replaceState(null,"",location.pathname+location.search);
    if(active())open();
    else if(info)settings();
    else notify("请先登录本机工作台。","warn");
  }
  async function boot(){
    if(started)return;
    started=true;
    $("awControls").addEventListener("click",e=>{
      const op=e.target.closest("[data-write-op]")?.dataset.writeOp;
      if(op)manage(op);
    });
    $("awControls").addEventListener("change",e=>{
      if(e.target.dataset.toggle)manage("toggle",{feature:e.target.dataset.toggle,enabled:e.target.checked});
    });
    $("awFile").addEventListener("change",e=>{
      const file=e.target.files?.[0];e.target.value="";
      if(file)manage("install",{},file);
    });
    $("aiWritingEntry").onclick=()=>open();
    $("aiWritingImport").onclick=()=>{
      if(!active()||$("writingEditorBody").hidden||$("writingEditorInput").disabled)return;
      open({title:$("writingEditorTitle").textContent,body:$("writingEditorInput").value});
    };
    window.addEventListener("focus",sync);
    window.addEventListener("hashchange",direct);
    await sync();direct();
  }
  return {boot,active,configure,sync,manage,open};
})();
