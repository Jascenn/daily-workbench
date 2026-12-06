/*
 * [INPUT]: 导航、阅读器、视图开关、订阅管理、插件与连接验证。
 * [OUTPUT]: openPreferences 展示并即时保存当前浏览器的偏好。
 * [POS]: 教程完成后的设置入口。访客和离线版只显示浏览器偏好。
 * [PROTOCOL]: Update this header on change, then check AGENTS.md
 */
function openPreferences(){
  if($("wbPreferences")) return;
  const menu=$("settingsBtn").closest("details");
  menu.open=false;
  menu.querySelector("summary").focus();
  const box=document.createElement("dialog");
  box.id="wbPreferences";
  box.setAttribute("aria-labelledby","prefTitle");
  box.innerHTML=`
    <div class="prefHead"><h2 id="prefTitle">偏好设置</h2><button type="button" data-pref="close">关闭</button></div>
    <div class="prefBody">
      <h3>显示与导航</h3><p>更改自动保存在当前浏览器。</p>
      <label for="prefStart">启动页面<select id="prefStart"><option value="">记住上次页面</option>
        ${TYPES.map(([key,name])=>`<option value="${key}">${name}</option>`).join("")}</select></label>
      <label for="prefTheme">主题<select id="prefTheme"><option value="light">浅色</option><option value="dark">深色</option></select></label>
      <label for="prefFont">资讯阅读字体<select id="prefFont">${$("newsReaderFont").innerHTML}</select></label>
      <label for="prefFocus">专注模式<input id="prefFocus" type="checkbox"></label>
      <label for="prefMetrics">展开次要指标<input id="prefMetrics" type="checkbox"></label>
      <p id="prefFocusHint">专注模式下暂时隐藏指标。</p>
      <h3>数据源与插件</h3>
      ${!SERVED||guest?`<p>${guest?"退出访客模式后可管理本机连接。":"启动本机服务后可管理连接。"}</p>`:`
      <p>连接保存在这台电脑上，可逐项修改。</p>
      <div class="prefLinks">
        <button data-pref="rss">资讯订阅</button><button data-pref="x">连接 X</button>
        <button data-pref="xhs">连接小红书</button><button data-pref="plugins">插件设置</button>
      </div>`}
      <div id="prefSaved" role="status"></div><div id="prefError" role="alert"></div>
    </div>`;
  document.body.appendChild(box);
  const sync=()=>{
    $("prefTheme").value=document.documentElement.dataset.theme==="dark"?"dark":"light";
    $("prefFont").value=$("newsReaderFont").value;
    $("prefMetrics").checked=metricsExpanded;
    $("prefMetrics").disabled=focusMode;
    $("prefFocus").checked=focusMode;
    $("prefFocusHint").hidden=!focusMode;
  };
  sync();
  $("prefStart").value=startPage();
  box.onchange=({target})=>{
    try{
      if(target.id==="prefStart") localStorage.setItem("wb_start_type",target.value);
      if(target.id==="prefTheme") toggleTheme();
      if(target.id==="prefFont") applyReaderFont(target.value,true);
      if(target.id==="prefFocus") toggleFocusMode();
      if(target.id==="prefMetrics") toggleMetrics();
    }catch(e){$("prefError").textContent="无法保存，请允许浏览器存储本机数据。";}
    sync();
  };
  box.onclick=async e=>{
    const key=e.target.closest("button")?.dataset.pref;
    if(key==="close"){box.close();return;}
    if(!key||guest||!SERVED) return;
    $("prefSaved").textContent="";
    $("prefError").textContent="";
    if(key==="plugins") return openCollectorSettings();
    if(key==="rss"){
      await loadSections();
      if(box.open&&!guest){box.close();openFeedManage();}
      return;
    }
    if(key==="x"||key==="xhs") await startSetup(false,key);
  };
  box.onkeydown=e=>e.stopPropagation();
  box.onclose=()=>box.remove();
  box.showModal();
}
