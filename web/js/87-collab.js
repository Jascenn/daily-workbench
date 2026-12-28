/*
 * [INPUT]: 插件目录、协作与返工包安装代次、分项开关与本机会话状态。
 * [OUTPUT]: 插件安装、配置、独立返工及本机任务入口。工作台可见时按分钟读取回执。
 * [POS]: 变更、停用或进入访客模式时清空旧内容并中止在途请求。
 * [PROTOCOL]: Update this header on change, then check AGENTS.md
 */
const wbCollab=(()=>{
  const url="/api/plugins/collab";
  const features=[["receipts","任务回执"],["analysis","协作分析"],["rework","返工记录"],["weekly","每周返工复盘"]];
  let rw=null,editingRework=false,info=null,started=false,serial=0,timer=null;
  const pkg=()=>info?.package;
  const generation=()=>info?.generation;
  const on=key=>(!!rw?.enabled&&rw.standalone&&["rework","weekly"].includes(key))||!!info?.flags?.["ai-collab"]&&(!key||!!info.flags["ai-collab-"+key]);
  const hub=()=>on("receipts")||on("analysis");
  const reworkInfo=()=>rw;
  const review=()=>!!rw?.enabled&&(on("rework")||on("weekly"));
  function refreshAccess(){
    if(!started)return;
    if(timer!==null){clearInterval(timer);timer=null;}
    resetMemoryHub();
    if(guest||!SERVED||(!hub()&&!review()))return;
    if(hub())loadMemoryHub(false);
    timer=setInterval(()=>{
      if(guest||document.hidden)return;
      if(hub())loadMemoryHub(false);
      if(review())wbRework.poll();
    },60000);
  }
  function configure(next,source=next?.rework||null){
    if(started&&guest)next=null;
    if(info&&next&&next.generation<info.generation)return;
    if(next&&source&&rw&&source.generation<rw.generation)return;
    const changed=generation()!==next?.generation||rw?.generation!==source?.generation;
    info=next;rw=next?source:null;serial++;
    if(!started)return;
    wbRework.configure(rw);
    if($("collabOptions").open){
      if(info)draw();else $("collabOptions").close();
    }
    if(changed)refreshAccess();
  }
  async function sync(){
    if(!SERVED||guest){configure(null);return;}
    const own=++serial;
    try{
      const res=await fetch(url,{cache:"no-store"});
      const data=res.ok?await res.json():null;
      if(own===serial&&!guest)configure(data);
    }catch{if(own===serial)configure(null);}
  }
  function draw(){
    const p=editingRework?rw:info;
    if(!p){$("collabOptions").close();return;}
    $("collabTitle").textContent=p.name;
    $("collabBody").setAttribute("aria-label",p.name+"配置");
    $("collabFile").setAttribute("aria-label","选择 "+p.name+" 声明包");
    const button=(op,label)=>`<button type="button" data-collab-action="${op}">${label}</button>`;
    const checkbox=(key,label,locked=false)=>`<label for="opt-${key}">
      <input type="checkbox" id="opt-${key}" data-feature="${key}" ${!locked&&(key==="ai-rework"?rw.enabled:key==="standalone"?rw.standalone:info.flags[key])?"checked":""} ${locked?"disabled":""}>${label}</label>`;
    const list=features.filter(([key])=>pkg()?.modules.includes(key));
    const active=list.filter(([key])=>["receipts","analysis"].includes(key));
    const parts=list.filter(([key])=>["rework","weekly"].includes(key));
    const reviewChecks=`<div class="flow-checks">${parts.map(([key,label])=>checkbox("ai-collab-"+key,label,!rw?.enabled)).join("")}</div>`;
    const content=editingRework?`
      <div class="flow-line">${p.installed?checkbox("ai-rework","开启 AI 返工记录"):"尚未安装"}
        ${review()&&on("rework")?button("book","查看记录"):""} ${review()&&on("weekly")?button("week","每周复盘"):""}</div>
      <p>候选经确认后才计入返工。示例不计入统计。自动扫描默认关闭，可在「待确认」中设置。</p>
      <h3>返工与复盘</h3>
      ${p.installed?'<div class="flow-checks">'+checkbox("standalone","独立记录与复盘")+'</div>':""}
      ${!p.standalone&&on()&&parts.length?reviewChecks:""}
      <p>${p.standalone?"本机手动登记，停用 AI 协作不影响返工。":!on()?"可选择独立记录，或接入 AI 协作。":!parts.length?"请更新 AI 协作以支持返工与复盘。":!p.enabled?"开启返工插件后可调整分项。":"只开周报时隐藏原话、备注和候选。"}
      ${button("collabSettings","配置 AI 协作")}</p>
      `:`
      <div class="flow-line">${p.installed?checkbox("ai-collab","开启 AI 协作"):"尚未安装"}
        ${hub()?button("open","查看总览"):""}</div>
      <p>${on("receipts")?button("localTasks","管理本机任务"):""} 外部任务和交接只读。停用后停止读取，保留记录和分项设置。</p>
      ${active.length?`<h3>总览</h3>
        <div class="flow-checks">${active.map(([key,label])=>checkbox("ai-collab-"+key,label)).join("")}</div>
        <p>仅开启协作分析时，页面只接收统计所需字段。</p>`:""}
      ${parts.length?`<h3>返工与复盘</h3>
        ${rw?.standalone?"":reviewChecks}
        <p>${rw?.standalone?"独立记录已开启，返工与复盘不受协作开关影响。":rw?.enabled?"停用协作会同时暂停返工与复盘。":"需安装并开启「AI 返工记录」。"} ${rw?button("rwSettings","配置返工记录"):""}</p>`:""}`;
    $("collabBody").innerHTML=content+`
      <h3>版本管理</h3>
      <p>${p.installed?"已安装":"可安装"} v${esc(p.version)}</p>
      <div class="flow-actions">
        ${!p.installed?button("install","安装"):p.upgrade?button("install","更新至 v"+esc(p.available)):""}
        ${button("file",p.installed?"从文件更新":"从文件安装")}
        ${p.previous?button("restore","恢复 v"+esc(p.previous)):""}
        ${p.installed?button("uninstall","卸载"):""}
      </div>`;
    $("collabBody").disabled=collectorBusy;
  }
  function settings(forRework=false){
    if(!info||guest||(forRework&&!rw))return;
    editingRework=forRework;
    draw();
    $("collabMessage").textContent="";
    if(!$("collabOptions").open)$("collabOptions").showModal();
  }
  function open(analysis=false){
    if(!SERVED||guest)return;
    if(!hub())return settings();
    if($("collabOptions").open)$("collabOptions").close();
    if($("collectorSettings").open)$("collectorSettings").close();
    if(document.body.classList.contains("focus-mode")){
      notify("请先退出专注模式，再查看总览中的 AI 协作。","warn");
      return;
    }
    setType("ledger");
    mhubCollapsed=false;
    if(mhubViewMode==="pulse")mhubViewMode="single";
    mhubAnalysisOpen=!!analysis&&on("analysis");
    renderMemoryHub();
    requestAnimationFrame(()=>{
      const card=$("memoryHubCard");
      if(guest||card.hidden)return;
      // 固定导航在窄屏会换行，按实际高度留出可点击区域。
      card.style.setProperty("--mhub-offset",($("typeBar").offsetHeight+16)+"px");
      card.focus({preventScroll:true});
      card.scrollIntoView({block:"start"});
    });
  }
  async function manage(action,values={},file,forRework=false){
    if(!info||!SERVED||guest||collectorBusy)return;
    const p=forRework?rw:info;
    if(!p)return;
    if(action==="localTasks")return wbGuide.open("tasks");
    if(action==="collabSettings")return settings();
    if(action==="rwSettings")return settings(true);
    if(action==="settings")return settings(forRework);
    if(action==="open"&&!forRework)return open();
    if(["book","week","open"].includes(action)){
      if(!review())return settings(true);
      if($("collabOptions").open)$("collabOptions").close();
      if($("collectorSettings").open)$("collectorSettings").close();
      return wbRework.open(action==="week"||!on("rework"));
    }
    if(action==="file")return $("collabFile").click();
    if(action==="uninstall"&&!confirm("卸载 "+p.name+"？分项设置和原有记录都会保留。"))return;
    if(action==="restore"&&!confirm("恢复 "+p.name+" v"+p.previous+"？"))return;
    if(["enable","disable"].includes(action)){values={enabled:action==="enable"};action="toggle";}
    const body={action,generation:p.generation,...values};
    const status=()=>$($("collabOptions").open?"collabMessage":"collectorMessage");
    const focus=document.activeElement?.dataset?.feature;
    collectorBusy=true;collectorRevision++;
    $("collabBody").disabled=true;
    status().textContent="正在保存…";
    renderCollectors();
    try{
      if(file){
        if(file.size>65536)throw Error("请选择不超过 64 KB 的插件声明。");
        try{body.package=JSON.parse(await file.text());}catch{throw Error("请选择有效的 .wbplugin.json 文件。");}
      }
      const res=await fetch(forRework?"/api/plugins/rework":url,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
      const next=await res.json();
      if(guest)return;
      if(res.status===409){await sync();catalogReread=true;}
      if(!res.ok)throw Error(next.error||"未能保存插件设置。");
      if(forRework)configure(info,next);else configure(next);
      for(const updated of [info,rw]){
        if(!updated)continue;
        const row=standardCollectors.find(row=>row.id===updated.id);
        if(row)Object.assign(row,updated);
      }
      if(action==="install"&&!$("collabOptions").open){status().textContent="";settings(forRework);}
      status().textContent=action==="uninstall"?"已卸载，可恢复上个版本。":
        (action==="install"||action==="restore")&&!next.enabled?"安装完成，请手动开启。":"已保存";
    }catch(e){status().textContent=e.message;}
    finally{
      collectorBusy=false;
      $("collabBody").disabled=false;
      if($("collabOptions").open&&info){
        draw();
        if(focus)$("opt-"+focus)?.focus({preventScroll:true});
      }
      renderCollectors();
      if(catalogReread){catalogReread=false;await loadCollectors();}
    }
  }
  async function boot(){
    if(started)return;
    started=true;
    wbRework.boot();
    $("collabBody").addEventListener("click",e=>{
      const b=e.target.closest("[data-collab-action]");
      if(b)manage(b.dataset.collabAction,{},null,editingRework);
    });
    $("collabBody").addEventListener("change",e=>{
      const key=e.target.dataset.feature;
      if(key==="standalone")return manage("standalone",{enabled:e.target.checked},null,true);
      if(key==="ai-rework")return manage("toggle",{enabled:e.target.checked},null,true);
      if(key)manage("toggle",{feature:key==="ai-collab"?null:key.slice("ai-collab-".length),enabled:e.target.checked});
    });
    $("collabFile").addEventListener("change",e=>{
      const file=e.target.files?.[0];e.target.value="";
      if(file)manage("install",{},file,editingRework);
    });
    const direct=()=>{
      if(["#collab","#collab-analysis"].includes(location.hash)&&!guest){
        if(info)open(location.hash==="#collab-analysis");
        else notify("请检查工作台登录状态和插件设置。","warn");
      }
    };
    window.addEventListener("hashchange",direct);
    window.addEventListener("focus",()=>{if(!guest)sync();});
    if(info){wbRework.configure(rw);refreshAccess();}else await sync();
    direct();
  }
  return {configure,sync,on,hub,pkg,generation,boot,manage,open,reworkInfo,review};
})();
