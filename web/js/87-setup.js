/*
 * [INPUT]: 本机环境、可导入的 X 用户名、插件开关和使用方式。
 * [OUTPUT]: startSetup 引导首次使用或单独配置来源，按需安装、登录后自动验证与区分访客和本地模式的页面实操。
 * [POS]: 新手教程入口，复用访客模式和订阅管理，首次教程在当前标签页保存填写进度，完成前阻止工作台启动，所选来源全部验证通过才保存配置。
 * [PROTOCOL]: Update this header on change, then check AGENTS.md
 */
const guestFocusHint="演示模式可以查看专注时长。点「退出访客」后，才能开始计时。";
async function startSetup(automatic=false,source=""){
  if(!SERVED||guest){
    if(!automatic) notify(guest?"请先退出访客模式。":"请先启动本机工作台。");
    return;
  }
  if($("wbSetup")) return;
  const box=document.createElement("dialog");
  box.id="wbSetup";
  const fromCatalog=source&&$("collectorSettings")?.open;
  if(source) box.classList.add("setupSource");
  box.setAttribute("aria-labelledby","setupTitle");
  document.body.appendChild(box);
  const modes={
    local:["本地使用","从空白账本开始，无需注册。以后也能连接数据源。"],
    demo:["体验演示","用示例数据试一遍，随时可以退出。"],
    connect:["连接数据源","接入资讯订阅、X 或小红书，逐项验证后开始。"]
  };
  let resolveFirst;
  const finished=automatic?new Promise(resolve=>{resolveFirst=resolve;}):null;
  const lastStep=()=>automatic&&mode==="connect"?3:2;
  let step=0, mode="local", selected=new Set(), info, account="", busy=false;
  if(source){step=2;mode="connect";selected.add(source);}
  let guide="", touched=false;
  let url="";
  const results={}, names={x:"X",xhs:"小红书",rss:"资讯订阅"};
  const verified=k=>results[k]?.expires>Date.now();
  // 草稿只用于刷新续填。验证回执留在当前页面，恢复时重新检测来源。
  const draftKey="wb_first_setup_draft_v1";
  function rememberDraft(){
    if(!automatic) return;
    try{
      sessionStorage.setItem(draftKey,JSON.stringify({step,mode,selected:[...selected],account,touched,url,guide}));
    }catch{}
  }
  function clearDraft(){
    try{sessionStorage.removeItem(draftKey);}catch{}
  }
  function restoreDraft(){
    let draft;
    try{draft=JSON.parse(sessionStorage.getItem(draftKey));}catch{return;}
    if(!draft||!Object.hasOwn(modes,draft.mode)||!Number.isInteger(draft.step)||
        draft.step<0||draft.step>3||!Array.isArray(draft.selected)) return;
    mode=draft.mode;
    step=Math.min(draft.step,2);
    selected=new Set(draft.selected.filter(k=>k==="rss"||(["x","xhs"].includes(k)&&Object.hasOwn(info.switches,k))));
    touched=!info.managed&&draft.touched===true&&typeof draft.account==="string";
    if(touched) account=draft.account;
    if(typeof draft.url==="string") url=draft.url;
    if(step===2&&mode==="connect"&&["x","xhs"].includes(draft.guide)&&selected.has(draft.guide)) guide=draft.guide;
  }
  function updateGate(){
    const xActions=guide==="x"?'[data-do="verify"]':'[data-do="test-x"]';
    for(const button of box.querySelectorAll(xActions)) button.disabled=!validAccount();
    const progress=$("setupProgress");
    if(!progress) return;
    const pending=[...selected].filter(k=>!verified(k));
    const ready=selected.size>0&&!pending.length;
    progress.textContent=!selected.size?"请至少选一项，或返回选择本地使用。":
      ready?"所选来源已全部验证通过。":"待验证　"+pending.map(k=>names[k]).join("、");
    progress.className=ready?"setupGood":"setupWarn";
    box.querySelector(".setupNext").disabled=!ready;
    box.querySelectorAll("[data-status]").forEach(el=>{
      const key=el.dataset.status;
      el.textContent=sourceStatus(key);
      el.className=verified(key)?"setupGood":"setupWarn";
    });
  }
  const handle=()=>{
    const value=account.trim().replace(/^@/,"");
    const m=value.match(/^(?:https?:\/\/)?(?:www\.|mobile\.)?(?:x|twitter)\.com\/@?([a-z0-9_]{1,15})\/?(?:[?#].*)?$/i);
    if(m&&!/^(home|explore|notifications|messages|i|search|settings|login|intent|compose|hashtag|share)$/i.test(m[1])) return m[1];
    return value;
  };
  const validAccount=()=>info.managed?info.validOverride:/^[a-z0-9_]{1,15}$/i.test(handle());
  const link=(url,name)=>`<a href="${url}" target="_blank" rel="noopener noreferrer">${name} ↗</a>`;
  const command=text=>`<div class="setupCmd"><code>${esc(text)}</code><button data-do="copy">复制</button></div>`;

  function sourceStatus(key){
    if(verified(key)) return "验证通过 · "+results[key].message;
    if(key==="rss") return url?"待验证":"待填写订阅地址";
    const s=info.sources[key];
    if(!s) return "请重新检测";
    if(key==="x"&&!validAccount()) return "待填写有效用户名";
    if(!s.installed) return "待安装 · "+(key==="x"?"xreach":"mcporter");
    if(key==="x"&&!s.session) return "待登录";
    if(s.scan) return "待扫码";
    if(key==="xhs"&&!s.configured) return "待添加本机服务";
    return "待测试连接";
  }
  function accountField(){
    const s=info.sources.x;
    if(info.managed) return `<p>要导入的 X 用户　${s.username?"@"+esc(s.username):"请在 WB_X_ACCOUNT 中填写有效用户名并重启工作台。"}</p>`;
    const users=s.usernames||[];
    const picks=users.length>1?`<div class="setupLinkRow" role="group" aria-label="已识别的 X 用户">${users.map(name=>
      `<button type="button" data-user="${esc(name)}" aria-pressed="${name.toLowerCase()===handle().toLowerCase()}">@${esc(name)}</button>`).join("")}</div>`:"";
    return `<label for="setupAccount">要导入的 X 用户</label>${picks}<input id="setupAccount" autocomplete="off" aria-describedby="setupHint" placeholder="@用户名或 X 主页链接" value="${esc(account)}">
      <small id="setupHint">${accountHint()}</small>`;
  }
  function accountHint(){
    if(!account) return "选择或输入一个用户名，也可以粘贴 X 主页链接。";
    return /^[a-z0-9_]{1,15}$/i.test(handle())?"将导入 @"+handle()+" 的公开推文。":"请输入有效的用户名或 X 主页链接。";
  }
  function xLoginHint(){
    return "<p>请先在本机配置 xreach 账号，再点「重新检测」。也可以取消勾选 X，以后在插件设置里连接。</p>";
  }
  function installGuide(key){
    const s=info.sources[key], x=key==="x", tool=x?"xreach":"mcporter";
    const cli=s.owned?`~/.config/daily-workbench/tools/${tool}/node_modules/.bin/node ~/.config/daily-workbench/tools/${tool}/node_modules/.bin/${tool}`:s.localBin||!s.installed?"~/.local/bin/"+tool:tool;
    const current=!s.installed?1:((x?s.session:s.configured)?3:2);
    const stage=(title,done,detail)=>`<details name="setupStages" class="setupStage" ${Number(title[0])===current?"open":""}>
      <summary>${title}${done?" · 已检测到":""}</summary>${detail}
      ${title[0]!=="3"?'<button data-do="advance">查看下一步</button>':""}</details>`;
    let html=stage("1　安装 "+tool,s.installed,
      `<p>${s.node>=24?"已找到 Node.js "+s.node+"。":"先安装 "+link("https://nodejs.org/en/download","Node.js 24 或更新版")+"。"} 在 Mac 按 ⌘ 空格搜索「终端」，粘贴下面的命令并回车。安装完成后点「重新检测」。</p>`
      +command("npm install -g --prefix ~/.local "+(x?"xreach-cli@0.3.3":"mcporter@0.14.2"))
      +link(x?"https://www.npmjs.com/package/xreach-cli":"https://github.com/openclaw/mcporter","查看工具来源"));
    if(x){
      html+=stage("2　登录 X",s.session,
        xLoginHint());
      html+=stage("3　确认要读取的账号",false,accountField());
    }else{
      html+=stage("2　下载服务并扫码登录",false,
        "<p>已有服务可跳过。"+link("https://github.com/xpzouying/xiaohongshu-mcp/releases/latest","下载小红书 MCP 和登录工具")+"</p>"
        +(s.macArm?`<p>这台 Mac 用 Apple 芯片。下载名称以 darwin-arm64 结尾的两个文件，放在同一个新文件夹。终端输入 cd 和空格，把文件夹拖进终端并回车。</p>
        <p>运行登录工具，用小红书 App 扫码。登录记录保存在本机，请勿共享文件夹。</p>`
        +command("chmod u+x xiaohongshu-login-darwin-arm64 xiaohongshu-mcp-darwin-arm64 && ./xiaohongshu-login-darwin-arm64")
        +"<p>登录后在同一目录启动服务，保留该窗口。服务有账号操作权限，只监听本机。</p>"
        +command("./xiaohongshu-mcp-darwin-arm64 -port=127.0.0.1:18060")
        :"<p>请按项目说明选择适合本机的版本，运行登录工具，再启动仅监听 127.0.0.1 的服务。</p>")
        +link("https://github.com/xpzouying/xiaohongshu-mcp#readme","安装说明与常见问题"));
      html+=stage("3　添加本机连接",s.configured,
        "<p>另开终端窗口，运行一次。已有同名配置请先核对地址，避免覆盖。</p>"
        +command(cli+" config add xiaohongshu http://127.0.0.1:18060/mcp --scope home"));
    }
    if(s.service) html='<p>工作台已配置小红书服务。登录过期时可重新打开扫码窗口。</p><button data-do="scan">扫码并验证</button>';
    return html+`<p>点「重新检测」，再点「测试连接」。测试会通过本机工具读取${x?"指定账号的公开主页":"已登录账号的主页"}，不会发布内容。</p>
      <div id="setupResult" role="status">${esc(sourceStatus(key))}</div>`;
  }
  const request=async(payload=null)=>{
    const checks=new URLSearchParams();
    if(!payload&&step===2&&mode==="connect") for(const key of selected) checks.append("check",key);
    const response=await fetch("/api/setup?"+checks,payload?{
      method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify(payload)
    }:{cache:"no-store"});
    const data=await response.json();
    if(!response.ok) throw Error(data.error||"请重试。");
    return data;
  };
  const row=(label,value,ok)=>`<div class="setupLine"><span>${label}</span><span class="${ok?"setupGood":"setupWarn"}">${esc(value)}</span></div>`;
  const choice=(key,title,detail,radio=false,disabled=false)=>`<label for="pick-${key}" class="setupChoice">
    <input type="${radio?"radio":"checkbox"}" id="pick-${key}" name="setupPick" value="${key}" ${disabled?"disabled":""} ${(radio?mode===key:selected.has(key))?"checked":""}>
    <span><b>${title}</b><small>${detail}</small></span></label>`;
  // 左侧图形只作装饰。步骤文字和状态始终可由键盘与读屏访问。
  const artwork=`<svg class="setupArt" viewBox="0 0 204 124" aria-hidden="true" fill="var(--card)" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M12 110h178M21 115h35m102 0h14" stroke="var(--line-strong)"/>
    <g transform="rotate(-8 81 62)">
      <rect x="44" y="15" width="82" height="92" rx="6" fill="var(--line)"/>
      <rect x="40" y="11" width="82" height="92" rx="6"/>
      <path d="M40 31h82M56 6v12M73 6v12M90 6v12M107 6v12M71 46h37m-37 18h28m-28 18h32"/>
      <path d="m52 46 4 4 7-9m-11 23 4 4 7-9" stroke="var(--ok)" stroke-width="3" fill="none"/>
      <rect x="52" y="77" width="10" height="10" rx="2" stroke="var(--line-strong)"/>
    </g>
    <circle cx="137" cy="84" r="26" fill="var(--ok)"/><circle cx="137" cy="84" r="22"/>
    <path d="M137 68v16l11 4m11-44 4-6m2 13 7-2" fill="none"/>
  </svg>`;
  function rail(steps){
    return `<aside class="setupRail">
      <div class="setupBrand"><img src="assets/favicon.svg" width="32" height="32" alt=""><b>每日工作台</b></div>
      <ol aria-label="教程步骤">${steps.map((name,i)=>{
        const done=i<step, mark=`<span aria-hidden="true">${done?"✓":i+1}</span>`;
        return `<li ${i===step?'aria-current="step"':""}>${done?
          `<button data-do="goto-${i}" aria-label="返回${name}">${mark}${name}</button>`:
          `<div>${mark}${name}</div>`}</li>`;
      }).join("")}</ol>${artwork}</aside>`;
  }
  function body(){
    if(guide) return installGuide(guide);
    if(step===0){
      const ok=info.ca&&info.writable;
      const status=ok?"这台电脑已准备好":info.writable?"可以离线使用":"账本暂时无法保存";
      return `<p>把记账、项目和专注时间放在一起。可以从空白账本或示例开始。</p>
        <div class="setupHealth"><b class="${ok?"setupGood":"setupWarn"}"><span aria-hidden="true">${ok?"✓":"!"}</span>${status}</b>
        <small>${info.writable?"工作台已启动，账本保存在这台电脑上。":"请移到可写的文件夹后重试，或先体验演示。"}</small>
        <details ${ok?"":"open"}><summary>环境检测明细</summary>`
        +row("Python",info.python,true)+row("本机服务","已启动 · "+location.port,true)
        +row("数据文件夹",info.writable?"可写入":"不可写入",info.writable)
        +row("HTTPS 根证书",info.ca?"已加载":"未检测到",info.ca)
        +(!info.ca?`<p>连接数据源可能失败。如果从 Python 官网安装，请打开「应用程序 → Python ${esc(info.python.split(".").slice(0,2).join("."))}」并运行 Install Certificates.command。</p>`:"")
        +"</details></div>";
    }
    if(step===1) return Object.entries(modes).map(([key,v])=>choice(key,...v,true)).join("");
    if(automatic&&step===lastStep()){
      const lessons=mode==="connect"
        ? [...selected].map(k=>k==="rss"?["阅读订阅","在「资讯」查看已添加的订阅，点标题阅读。"]:[names[k],"在「自媒体运营」同步数据，查看账号与作品。"])
        : [["记一笔","点右上角「记一笔」，选择收入或支出，填写金额后保存。"],
           ["建项目","在「项目」新建项目，写下下一步。记账和计时都可以关联它。"],
           mode==="demo"?["查看专注",guestFocusHint]:["开始专注","在「时间」选择时长和项目，再点「开始」。"]];
      return lessons.map(([title,detail],i)=>`<div class="setupLesson"><span aria-hidden="true">0${i+1}</span><div><b>${title}</b><small>${detail}</small></div></div>`).join("")
        +`<p>${mode==="demo"?"即将进入演示，练习不会写入账本。点「退出访客」回到自己的工作台。":"进入后可在「更多 → 偏好设置」调整显示和连接，也可从「更多」重看教程。"}</p>`;
    }
    if(mode!=="connect") return "<p>"+(mode==="demo"?"用示例数据练习。点「退出访客」或刷新页面回到自己的账本。":"用自己的账本操作。每一步都可以跳过，点保存才会写入。")+"</p>"
      +row("第一步","记一笔收入或支出",true)+row("第二步","建一个本地项目",true)+row("第三步",mode==="demo"?"退出访客后可开始计时":"选时长，开始专注",true);
    let html=source?"":choice("rss","资讯订阅","验证公开的 RSS 或 Atom 地址，保存时加入订阅。");
    if(selected.has("rss")) html+=`<div class="setupDetail">
      <label for="setupUrl">订阅地址<input id="setupUrl" type="url" placeholder="https://…" value="${esc(url)}"></label>
      <div class="setupLinkRow"><span data-status="rss"></span><button data-do="test-rss">验证订阅</button></div></div>`;
    for(const [key,title] of [["x","X"],["xhs","小红书"]]){
      const installed=key in info.switches;
      if(source&&key!==source) continue;
      if(!source) html+=choice(key,title,!installed?"请先从「更多 → 插件设置」安装。":key==="x"?"使用本机已配置的 xreach 账号读取公开推文。":selected.has(key)&&!info.sources.xhs?.configured?"安装小红书 MCP 和专用浏览器，扫码后读取主页。":"读取本人主页和公开笔记。",false,!installed&&!selected.has(key));
      if(!selected.has(key)) continue;
      const s=info.sources[key]||{}, x=key==="x";
      const install=!s.installed||(!x&&!s.configured), login=x&&s.installed&&!s.session;
      const label=install?"一键安装并验证":s.scan?"扫码并验证":verified(key)?"重新验证":"验证连接";
      html+=`<div class="${source?"":"setupDetail"}">${x&&info.sources.x?accountField():""}
        <div class="setupLinkRow"><span data-status="${key}"></span>
        <button data-do="${key}" aria-label="${title}手动设置">手动设置</button>
        ${login?"":`<button class="setupPrimary" data-do="test-${key}" aria-label="${title} ${label}">${label}</button>`}</div>
        ${login?'<details class="setupStage"><summary>连接 X 账号</summary>'+xLoginHint()+"</details>":""}</div>`;
    }
    if(selected.has("x")||selected.has("xhs")){
      html+="<p>按需安装工具与 Node.js，无需管理员权限。"+(info.trial?"隔离预览不开放账号登录。":"")+"</p>";
    }
    if(source) return html+"<p>验证通过并保存后将开启"+names[source]+"，其他来源保持原样。</p>";
    return html+"<p>请验证每项，或取消勾选。保存后未选的 X、小红书会关闭，历史数据保留。</p>";
  }
  function render(focus){
    rememberDraft();
    const steps=automatic?["环境检测","使用方式",...(lastStep()===3?["验证来源"]:[]),"上手指南"]:["环境检测","使用方式","开始使用"];
    const title=source&&!guide?"连接 "+names[source]:automatic&&step===lastStep()?"上手指南":guide?(guide==="x"?"X":"小红书")+" · 安装与连接":step===0?"欢迎使用每日工作台":step===1?"你想怎么开始？":mode==="connect"?"选择数据源":modes[mode][0];
    const finish={local:"跟着做",demo:"跟着做",connect:"保存并继续"};
    const nextLabel=guide?"测试连接":source?"保存连接":!automatic?(step===2?finish[mode]:"继续"):
      step===lastStep()?"完成教程":step===0?"选择使用方式":step===1&&mode==="connect"?"选择数据源":"查看上手指南";
    box.classList.toggle("setupFirst",automatic);
    const nav=source?'<div class="setupHead"><span>'+(fromCatalog?"插件库":"偏好设置")+'</span><button data-do="close">返回设置</button></div>':automatic?rail(steps):`<div class="setupHead"><span>每日工作台 · 新手教程</span><button data-do="close">关闭</button></div>
      <ol>${steps.map((s,i)=>`<li ${i===step?'aria-current="step"':""}>${i+1} ${s}</li>`).join("")}</ol>`;
    box.innerHTML=nav+`${automatic?'<section class="setupPane">':""}
      <div class="setupBody">${automatic?`<div class="setupPosition">新手教程 <span>0${step+1} / 0${steps.length}</span></div>`:""}<h2 tabindex="-1" id="setupTitle">${title}</h2>${body()}
      <div id="setupError" role="alert"></div></div>
      ${step===2&&mode==="connect"&&!guide?'<div id="setupProgress" role="status"></div>':""}
      <div class="setupFoot">${step&&(!source||guide)?'<button data-do="back">上一步</button>':""}
      ${!step||step===2&&mode==="connect"?'<button data-do="check">重新检测</button>':""}
      ${!automatic&&step===2&&mode!=="connect"?'<button data-do="direct">直接进入</button>':""}
      <button class="setupNext" data-do="${guide?"verify":"next"}">${nextLabel}</button></div>${automatic?"</section>":""}`;
    updateGate();
    (box.querySelector(focus||"#setupTitle")||$("setupTitle")).focus();
  }
  async function act(action,focus){
    if(busy) return;
    if(action==="close"){if(!automatic)box.close();return;}
    busy=true;
    $("setupError").textContent="";
    box.setAttribute("aria-busy","true");
    box.querySelectorAll("input,button").forEach(el=>el.disabled=true);
    const previous=step, oldGuide=guide;
    try{
      const auth=action==="scan";
      if(auth||action==="verify"||action.startsWith("test-")){
        const key=guide||(auth?"xhs":action.slice(5));
        delete results[key];
        const button=box.querySelector(`[data-do="${action}"]`);
        const announce=msg=>{
          button.textContent=msg;
          ($("setupResult")||$("setupProgress")).textContent=names[key]+" · "+msg;
        };
        const args={id:key,...(key==="rss"?{url}:key==="x"?{account:handle()}:{})};
        let consent=auth?action:"";
        if(!auth&&!guide&&key!=="rss"){
          const s=info.sources[key];
          announce(s?.installed&&(key==="x"||s.configured)?"检查中…":"正在安装…");
          const prepared=await request({action:"prepare",...args});
          info.sources[key]=prepared;
          if(key==="x"&&!prepared.session){
            render('[data-do="x"]');
            return;
          }
          if(prepared.scan) consent="scan";
        }
        if(consent){
          announce("准备扫码窗口…");
          ($("setupResult")||$("setupProgress")).textContent="首次下载可能需要几分钟。请在弹出的窗口扫码，登录后自动验证。";
          info.sources[key]=await request({action:"authorize",consent,...args});
        }
        announce("验证中…");
        const result=await request({action:"verify",...args});
        if(!result.receipt||!result.validSeconds) throw Error("未收到验证结果，请重试。");
        results[key]={...result,expires:Date.now()+result.validSeconds*1000};
        render(`[data-do="${action}"]`);
        $("setupResult")?.scrollIntoView({block:"nearest"});
        return;
      }
      if(action==="back"&&guide){
        guide="";render(`[data-do="${oldGuide}"]`);return;
      }
      if(action==="x"||action==="xhs"){
        guide=action;render();return;
      }
      if(action==="back") step--;
      if(action.startsWith("goto-")){guide="";step=Number(action.slice(5));}
      if((action==="next"||action==="direct")&&step>=2){
        if(mode==="connect"&&!selected.size) throw Error("请选择来源，或返回选择本地使用。");
        if(!info.writable&&mode!=="demo") throw Error("请先移到可写的文件夹，或返回选择体验演示。");
        if(mode==="connect"&&[...selected].some(k=>!verified(k))) throw Error("请先验证所选来源。");
        if(step<lastStep()){step++;render();return;}
        let saved;
        const receipts=Object.fromEntries([...selected].map(k=>[k,results[k]?.receipt]));
        try{
          saved=await request({mode,first:automatic,...(source?{action:"save-source"}:{}),...(mode==="connect"?{account:handle(),url,selected:[...selected],receipts}:{})});
          if(!saved.ok) throw Error("设置未保存，请重试。");
        }catch(e){
          for(const key of selected) delete results[key];
          throw e;
        }
        if(automatic) clearDraft();
        box.close("done");
        if(automatic){
          resolveFirst(saved.alreadyCompleted?null:{mode,rss:selected.has("rss")});
          return;
        }
        if(source){
          if(fromCatalog&&!guest)await loadCollectors();
          if($("prefSaved")) $("prefSaved").textContent=names[source]+" 已验证并开启。";
          await socialLoading;
          if(!guest){
            social=null;
            localStorage.removeItem("wb_social");
            await loadSocial();
            if(!guest) renderAll();
          }
          return;
        }
        if(mode==="demo") toggleGuest();
        if(mode!=="connect"&&action==="next") startWorkbenchTour();
        if(mode==="connect"){
          social=null;
          localStorage.removeItem("wb_social");
          setType(selected.has("rss")?"news":"content");
          if(selected.has("rss")) {await loadSections();renderSections();}
        }
        return;
      }
      if(action==="next") step++;
      if(action==="check"||step===2&&mode==="connect"){
        rememberDraft();
        const before=info;
        info=await request();
        for(const k of ["x","xhs"]){
          if(JSON.stringify(before.sources[k])!==JSON.stringify(info.sources[k])) delete results[k];
        }
        if((!touched||info.managed)&&info.sources.x) account=info.sources.x.username||"";

        if(guide&&!info.sources[guide]) guide="";

      }
      render(focus);
    }catch(e){
      step=previous===3?2:previous; guide=oldGuide;
      if(action.startsWith("test-")||action==="scan"){
        try{info=await request();}catch(_){}
      }
      render(focus);
      $("setupError").textContent=e.message;
      $("setupError").scrollIntoView({block:"center"});
    }finally{busy=false;box.removeAttribute("aria-busy");}
  }
  box.oninput=e=>{
    $("setupError").textContent="";
    if(e.target.id==="setupUrl"){
      url=e.target.value.trim();rememberDraft();delete results.rss;updateGate();return;
    }
    if(e.target.id!=="setupAccount") return;
    account=e.target.value.trim();
    touched=true;
    rememberDraft();
    delete results.x;
    updateGate();
    const label=$("setupResult");
    if(label) label.textContent=sourceStatus("x");
    $("setupHint").textContent=accountHint();
    box.querySelectorAll("[data-user]").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.user.toLowerCase()===handle().toLowerCase())));
  };
  box.onchange=e=>{
    const {value,type,checked}=e.target;
    if(type==="radio"){mode=value;if(automatic)render(`input[value="${value}"]`);}
    if(type==="checkbox"){
      delete results[value];
      if(checked) selected.add(value); else selected.delete(value);
      rememberDraft();
      act("check",`input[value="${value}"]`);
    }
  };
  box.onclick=async e=>{
    const b=e.target.closest('button');
    if(!b) return;
    if(b.dataset.user){
      const input=$("setupAccount");
      input.value=b.dataset.user;
      input.dispatchEvent(new Event("input",{bubbles:true}));
      input.focus();
    }else if(b.dataset.do==="advance"){
      const current=b.closest("details"), following=current.nextElementSibling;
      current.open=false;following.open=true;
      following.querySelector("summary").focus();
      following.scrollIntoView({block:"start"});
    }else if(b.dataset.do==="copy"){
      try{await navigator.clipboard.writeText(b.previousElementSibling.textContent);b.textContent="已复制";}
      catch(_){const sel=window.getSelection();sel.selectAllChildren(b.previousElementSibling);b.textContent="按 ⌘C";}
    }else if(b.dataset.do) act(b.dataset.do);
  };
  box.onkeydown=e=>e.stopPropagation();
  box.oncancel=e=>{if(automatic||busy)e.preventDefault();};
  let expiryTimer;
  box.onclose=()=>{
    clearInterval(expiryTimer);
    box.remove();

  };
  try{

    info=await request(automatic?{action:"first-visit"}:null);
    if(automatic&&typeof info.show!=="boolean") throw Error("无法确认教程完成状态。");
    if(automatic&&!info.show){clearDraft();box.remove();return;}
    $("wbTour")?.querySelector('[data-tour="exit"]').click();
    if(source&&(!$(fromCatalog?"collectorSettings":"wbPreferences")?.open||guest)){box.remove();return;}
    if(source&&!info.sources[source]) throw Error("请先在「插件设置」安装"+names[source]+"采集插件。");
    if(!source&&info.mode) mode=info.mode;
    if(!source&&(info.mode==="connect"||info.existing)) selected=new Set(Object.keys(info.switches).filter(k=>info.switches[k]));
    account=source==="x"?info.sources.x.username||"":info.account;
    if(automatic){
      restoreDraft();
      if(step===2&&mode==="connect"){
        info=await request();
        if(!touched&&info.sources.x) account=info.sources.x.username||"";
        if(!info.sources[guide]) guide="";
      }
    }
    document.querySelector(".actionmenu").open=false;
    render();
    box.showModal();
    expiryTimer=setInterval(()=>{
      if(busy) return;
      for(const k of Object.keys(results)){
        if(!verified(k)){
          delete results[k];updateGate();
          if(guide===k) $("setupResult").textContent="验证已过期，请重新测试连接。";
        }
      }
    },1000);
    $("setupTitle").focus();
  }catch(e){
    if(!automatic){
      box.remove();
      if(fromCatalog)$("collectorMessage").textContent=e.message;
      else if(source&&$("prefError")) $("prefError").textContent=e.message;
      else notify(e.message,"warn");
      return;
    }
    box.classList.remove("setupFirst");
    box.innerHTML=`<h2 id="setupTitle">暂时无法打开工作台</h2><p>${esc(e.message)}</p><a href="/">重新连接本机工作台</a>`;
    if(!box.open) box.showModal();
  }
  return finished;
}

// ---------- 在真实页面练习，教程本身不代填、不保存、不启动计时 ----------
function startWorkbenchTour(){
  $("wbTour")?.remove();
  const tour=document.createElement("aside");
  tour.id="wbTour";
  tour.setAttribute("aria-label","新手教程");
  const lessons=[
    ["ledger",'#actions button[onclick="openEarn()"]',"记一笔","选收入或支出，填写金额。"+(guest?"演示中不会写入真实账本。":"只有点保存才会写入本地账本。"),"打开记账"],
    ["project",'#screenProject button[onclick="openProj()"]',"建一个项目","填写项目名，把下一步写进备注。以后记账或计时，可以关联这个项目。","打开项目表单"],
    guest?["time","#focusDurationSeg","查看专注",guestFocusHint,"查看时长"]:
    ["time","#focusDurationSeg","开始专注","选时长和项目，准备好再点「开始」。以后从「更多 → 新手教程」重看。","选择时长"]
  ];
  let i=0,target;
  $("guestBtn").addEventListener("click",leave);
  document.querySelector(".gl-exit").addEventListener("click",leave);
  function leave(){
    target?.classList.remove("tourTarget");
    $("guestBtn").removeEventListener("click",leave);
    document.querySelector(".gl-exit").removeEventListener("click",leave);
    tour.remove();
  }
  function locate(){
    target?.classList.remove("tourTarget");
    setType(lessons[i][0]);
    target=document.querySelector(lessons[i][1]);
    target?.classList.add("tourTarget");
    target?.scrollIntoView({block:"center"});
  }
  function render(){
    const [,,title,desc,action]=lessons[i];
    tour.innerHTML=`<div class="setupHead"><b tabindex="-1">新手教程　${i+1} / 3　${title}</b><button data-tour="exit">结束</button></div>
      <p>${desc}</p><div class="setupHead">${i?'<button data-tour="back">上一步</button>':""}
      <button data-tour="try">${action}</button><button data-tour="next">${i===2?"完成教程":"下一步"}</button></div>`;
    locate();
    tour.querySelector("b").focus({preventScroll:true});
  }
  tour.onclick=e=>{
    const action=e.target.dataset.tour;
    if(action==="exit"||action==="next"&&i===2){leave();return;}
    if(action==="try"){
      locate();
      if(i===2) $("dur25").focus();else target?.click();
    }else if(action==="next"||action==="back"){
      i+=action==="next"?1:-1;
      render();
    }
  };
  document.body.appendChild(tour);
  render();
}
