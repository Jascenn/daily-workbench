/*
 * [INPUT]: 工作流版本与开关、flowDelta、本机变化摘要、会话权限、访客开关、主题变量和同源只读工作流页面。
 * [OUTPUT]: wbFlows 提供自动检查、版本切换、插件分项及顶栏、命令面板和 #workflows 共用的全屏入口。
 * [POS]: 设置变更时丢弃旧快照，保留收藏。沙箱跟随工作台主题。切换访客时取消请求并卸载沙箱。
 * [PROTOCOL]: Update this header on change, then check AGENTS.md
 */
const wbFlows=(()=>{
  let plugin=null,serial=0;
  const allowed=()=>SERVED&&!guest&&!!plugin?.enabled&&!!plugin.configured;
  function configure(next){
    // 其他标签页切换来源时也要卸载旧内容，避免展示已停用的来源。
    const active=p=>[p?.enabled,p?.configured,p?.independent,p?.independent&&p.version,p?.views,p?.sources];
    if(JSON.stringify(active(plugin))!==JSON.stringify(active(next))){
      resetWatch();
      if(request||panel)close();
    }
    plugin=next;
    serial++;
    if($("workflowOptions")?.open){
      if(!next||guest)$("workflowOptions").close();
      else draw();
    }
    refreshAccess();
  }
  const url="/api/plugins/workflows";
  async function sync(){
    if(!SERVED||guest){configure(null);return;}
    const own=++serial;
    try{
      const res=await fetch(url,{cache:"no-store"});
      const data=res.ok?await res.json():null;
      if(serial===own&&!guest)configure(data);
    }catch{if(serial===own)configure(null);}
  }
  function draw(){
    const p=plugin;
    const action=(op,label)=>`<button type="button" data-flow-op="${op}">${label}</button>`;
    const checks=items=>items.map(item=>`<label for="opt-${item.id}">
      <input type="checkbox" id="opt-${item.id}" data-option="${item.id}" ${item.enabled?"checked":""}>${esc(item.name)}</label>`).join("");
    const version=p.installed?"独立包 v"+esc(p.version)+" 已安装":"独立包 v"+esc(p.available)+" 可安装";
    $("flowBody").innerHTML=`<div class="flow-line">
      ${checks([{id:"workflows",name:"开启工作流总览",enabled:p.enabled}])}
      ${allowed()?action("open","打开总览"):""}</div>
      ${p.enabled?'<button type="button" data-guide-link="flows">管理个人流程</button>':""}
      <p>${p.configured?"只读展示已配置的任务。切换来源不会启动或停止任务。":"可以先添加自己的流程，无需配置文件。"}</p>
      <h3>版本管理</h3>
      <p>正在使用${p.independent?"独立版":"内置版"} · ${version}</p>
      <div class="flow-actions">
        ${p.installed?action("switch",p.independent?"切回内置版":"切换到独立版"):action("install","安装独立包")}
        ${p.upgrade?action("install","更新至 v"+esc(p.available)):""}
        ${action("file",p.installed?"从文件更新":"从文件安装")}
        ${p.previous?action("restore","恢复 v"+esc(p.previous)):""}
        ${p.installed&&!p.independent?action("uninstall","卸载独立包"):""}
      </div>
      <h3>视图</h3><p>列表和详情始终可用。关闭运行记录后只保留最近状态。</p>
      <div class="flow-checks">${checks(p.views)}</div>
      <h3>来源</h3><p>仅从本机清单读取已开启的来源。Claude Code 仅提供工具目录。</p>
      <div class="flow-checks">${checks(p.sources)}</div>`;
    $("flowBody").disabled=collectorBusy;
  }
  function settings(){
    if(!plugin||guest)return;
    draw();
    $("flowMessage").textContent="";
    if(!$("workflowOptions").open)$("workflowOptions").showModal();
  }
  async function manage(action,extra={},file){
    if(!plugin||!SERVED||guest||collectorBusy)return;
    if(action==="settings")return settings();
    if(action==="open")return allowed()?open():settings();
    if(action==="file")return $("flowPackageFile").click();
    if(action==="uninstall"&&!confirm("卸载独立包？内置版、清单、开关和收藏都会保留。"))return;
    if(action==="restore"&&!confirm("恢复工作流独立包 v"+plugin.previous+"？"))return;
    if(action==="switch")extra.independent=!plugin.independent;
    if(action==="enable"){action="toggle";extra={key:"workflows",enabled:true};}
    const info=$($("workflowOptions").open?"flowMessage":"collectorMessage");
    const body={action,generation:plugin.generation,...extra};
    const focus=document.activeElement?.dataset?.option;
    collectorBusy=true;collectorRevision++;
    $("flowBody").disabled=true;
    info.textContent="正在保存…";
    renderCollectors();
    try{
      if(file){
        if(file.size>65536)throw Error("工作流声明包不能超过 64 KB。");
        try{body.package=JSON.parse(await file.text());}catch{throw Error("请选择有效的 .wbplugin.json 文件。");}
      }
      const res=await fetch(url,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
      const next=await res.json();
      if(guest)return;
      if(res.status===409){await sync();catalogReread=true;}
      if(!res.ok)throw Error(next.error||"设置未保存，请重试。");
      configure(next);
      const row=standardCollectors.find(r=>r.id==="workflows");
      if(row)Object.assign(row,next);
      if(action==="install"&&!$("workflowOptions").open){info.textContent="";settings();}
      const message=action==="install"&&!next.independent?"安装完成。切换到独立版后生效。":
        action==="uninstall"?"已卸载独立包，内置版和原设置已保留。":"已保存";
      $($("workflowOptions").open?"flowMessage":"collectorMessage").textContent=message;
    }catch(e){info.textContent=e.message;}
    finally{
      collectorBusy=false;
      $("flowBody").disabled=false;
      if($("workflowOptions").open&&plugin){
        draw();
        if(focus)$("opt-"+focus)?.focus({preventScroll:true});
      }
      renderCollectors();
      if(catalogReread){catalogReread=false;await loadCollectors();}
    }
  }
  function bind(){
    $("flowBody").addEventListener("click",e=>{
      const button=e.target.closest("button[data-flow-op]");
      if(button)manage(button.dataset.flowOp);
    });
    $("flowBody").addEventListener("change",e=>{
      const key=e.target.dataset.option;
      if(key)manage("toggle",{key,enabled:e.target.checked});
    });
    $("flowPackageFile").addEventListener("change",e=>{
      const file=e.target.files?.[0];e.target.value="";
      if(file)manage("install",{},file);
    });
  }
  let request=null,frame=null,panel=null;
  const seenKey="wb-flow:seen:1", interval=5*60*1000;
  let poll=null,checked=0,latest=null,shown=null,started=false,seen={};
  function resetWatch(){
    poll?.abort();poll=null;checked=0;latest=null;shown=null;
    const button=$("workflowEntry");
    if(button){button.textContent="工作流";button.title="";button.removeAttribute?.("aria-label");button.removeAttribute?.("data-notice");}
  }
  function updateWatch(watch,ack=[]){
    if(!allowed()||!watch)return;
    latest=watch;
    // 浏览器只保存匿名标识。同一浏览器的其他标签页也能确认新增。
    try{seen=JSON.parse(localStorage.getItem(seenKey))||seen;}catch{}
    const delta=flowDelta(seen,watch,ack);
    if(JSON.stringify(delta.seen)!==JSON.stringify(seen)){
      seen=delta.seen;
      try{localStorage.setItem(seenKey,JSON.stringify(seen));}catch{}
    }
    const parts=[],n=Object.keys(watch.issues).length,btn=$("workflowEntry");
    if(delta.fresh.length)parts.push("新发现 "+delta.fresh.length);
    if(n)parts.push("需关注 "+n);
    if(watch.gaps.length)parts.push(watch.gaps.length+" 个来源读取不完整");
    if(btn){
      btn.textContent="工作流"+(delta.total?" · "+delta.total+" 条提醒":watch.gaps.length?" !":"");
      btn.title=parts.join(" · ")||"工作流总览";
      btn.setAttribute("aria-label",["工作流",...parts].join("，"));
      btn.toggleAttribute("data-notice",!!parts.length);
    }
    if(shown){
      const changed=JSON.stringify(shown)!==JSON.stringify(watch);
      frame?.contentWindow?.postMessage({action:"flow-notices",fresh:changed?null:delta.fresh,changed},"*");
    }
  }
  async function scan(){
    if(!started||!allowed()||document.hidden||poll||Date.now()-checked<interval)return;
    const own=poll=new AbortController();
    checked=Date.now();
    try{
      const res=await fetch("/api/workflows/changes",{cache:"no-store",signal:own.signal});
      if(poll!==own||!allowed())return;
      if([401,403,404,409].includes(res.status)){
        if(request||panel)close();
        resetWatch();
        checked=Date.now();
        sync();
        return;
      }
      if(!res.ok)throw Error();
      const data=await res.json();
      if(poll!==own||!allowed())return;
      if(document.hidden){checked=0;return;}
      updateWatch(data);
    }catch{
      if(poll!==own||!allowed())return;
      const btn=$("workflowEntry");
      if(btn){btn.textContent="工作流 !";btn.title="本次检查失败，打开工作流重新读取";btn.setAttribute("aria-label","工作流，检查失败");btn.toggleAttribute("data-notice",true);}
      frame?.contentWindow?.postMessage({action:"flow-offline"},"*");
    }finally{if(poll===own)poll=null;}
  }
  // 沙箱没有同源权限，只传界面所需的样式值。
  const themeVars=[
    "bg","card","ink","muted","line","line-strong","accent","paper-2","workspace-wash","ok","warn","pos",
    "fs-xs","fs-sm","fs-base","fs-lg","fs-xl","radius-sm","radius-md","radius-lg","radius-full","shadow-md","shadow-lg"
  ];
  function appearance(){
    const root=document.documentElement,styles=getComputedStyle(root);
    const tokens={"--font-ui":getComputedStyle(document.body).fontFamily};
    for(const key of themeVars)tokens["--"+key]=styles.getPropertyValue("--"+key).trim();
    return {theme:root.dataset.theme==="dark"?"dark":"light",tokens};
  }
  function syncTheme(){
    frame?.contentWindow?.postMessage({action:"flow-style",...appearance()},"*");
  }
  let themeObserver=null;
  function close(){
    themeObserver?.disconnect();
    themeObserver=null;
    request?.abort();
    request=null;
    frame=null;shown=null;
    if(panel){panel.close();panel.remove();panel=null;}
    if(location.hash==="#workflows")history.replaceState(null,"",location.pathname+location.search);
  }
  function refreshAccess(){
    const entry=$("workflowEntry");
    if(entry)entry.hidden=!allowed();
    if(!allowed()){
      resetWatch();
      if(panel||request)close();
    }else scan();
  }
  async function open(){
    if(!allowed())return;
    request?.abort();
    const own=request=new AbortController();
    try{
      const response=await fetch("/api/workflows",{cache:"no-store",signal:own.signal});
      if(response.status===403||response.status===409){
        if(own===request){close();notify("工作流设置已变化，请检查插件开关。","warn");sync();}
        return;
      }
      if(response.status===404)throw Error("尚未配置本机工作流来源。");
      if(!response.ok||!response.headers.get("content-type")?.startsWith("text/html"))throw Error("无法读取工作流，请检查本地登录和配置。");
      const markup=await response.text();
      if(own!==request||!allowed())return;
      if(!panel){
        panel=document.createElement("dialog");
        panel.id="workflowPanel";
        panel.setAttribute("aria-label","工作流总览");
        panel.addEventListener("cancel",e=>{e.preventDefault();close();});
        document.body.appendChild(panel);
        panel.showModal();
        themeObserver=new MutationObserver(syncTheme);
        themeObserver.observe(document.documentElement,{attributes:true,attributeFilter:["data-theme"]});
      }
      const next=document.createElement("iframe");
      next.title="工作流总览";
      next.setAttribute("sandbox","allow-scripts");
      next.referrerPolicy="no-referrer";
      const prefs={...appearance(),stars:[]};
      try{prefs.stars=JSON.parse(localStorage.getItem("wb-flow:stars")||"[]");}catch{}
      next.name=JSON.stringify(prefs);
      next.addEventListener("load",syncTheme,{once:true});
      next.srcdoc=markup;
      shown=null;frame=next;
      panel.replaceChildren(frame);
      frame.focus();
    }catch(err){
      if(own!==request||err.name==="AbortError"||!allowed())return;
      notify(err.message||"工作流读取失败","warn");
    }
  }
  function message(e){
    if(!frame||!allowed()||e.source!==frame.contentWindow||e.origin!=="null")return;
    const {action,ids}=e.data||{};
    if(action==="flow-snapshot"&&ids?.groups&&ids?.issues&&Array.isArray(ids.gaps)){
      poll?.abort();poll=null;checked=Date.now();shown=ids;updateWatch(ids);
    }
    if(action==="flow-seen"&&shown&&latest&&Array.isArray(ids)){
      const visible=new Set(Object.values(shown.groups).flat());
      updateWatch(latest,ids.filter(id=>visible.has(id)));
    }
    if(action==="flow-close")close();
    if(action==="flow-refresh")open();
    if(action==="flow-stars"&&Array.isArray(ids)&&ids.length<=1000&&ids.every(id=>typeof id==="string"&&/^[a-z0-9-]{1,60}$/.test(id))){
      try{localStorage.setItem("wb-flow:stars",JSON.stringify(ids));}catch{notify("收藏仅保留到本次关闭。","warn");}
    }
  }
  function boot(){
    const entry=$("workflowEntry");
    if(!entry||typeof window.addEventListener!=="function")return;
    entry.onclick=open;
    if(started)return;
    bind();
    started=true;
    setInterval(scan,30000);
    document.addEventListener("visibilitychange",scan);
    window.addEventListener("focus",scan);
    window.addEventListener("storage",e=>{if(e.key===seenKey&&latest)updateWatch(latest);});
    refreshAccess();
    const direct=()=>{
      if(location.hash!=="#workflows"||guest)return;
      if(allowed())open();else if(plugin)settings();else notify("未能读取工作流设置。","warn");
    };
    window.addEventListener("message",message);
    window.addEventListener("hashchange",direct);
    if(plugin)direct();else sync().then(direct);
  }
  return {open,allowed,boot,refreshAccess,configure,sync,manage};
})();
