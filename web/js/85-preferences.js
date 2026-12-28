/*
 * [INPUT]: 导航、阅读器、视图开关、订阅管理、插件与连接验证。
 * [OUTPUT]: openPreferences 展示浏览器偏好和需要主动保存的站点清单。
 * [POS]: 教程完成后的设置入口。访客和离线版只显示浏览器偏好。
 * [PROTOCOL]: Update this header on change, then check AGENTS.md
 */
function openPreferences(section=""){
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
      <details id="prefNav"><summary>页签顺序与显示</summary><div id="prefNavRows"></div>
        <button data-pref="reset-tabs" type="button">恢复默认页签</button></details>
      <label for="prefDuration">默认专注时长<select id="prefDuration">
        ${FOCUS_DURATIONS.map(n=>`<option value="${n}">${n} 分钟</option>`).join("")}</select></label>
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
      </div>
      <details id="prefWeb"><summary>网站与博客</summary>
        <form autocomplete="off">
          <p>只填想监控的来源。保存后，下次同步才会访问这些地址。清空对应字段并保存即可停用。</p>
          <fieldset disabled>
            <label for="prefSites">网站地址</label>
            <textarea id="prefSites" rows="2" spellcheck="false" placeholder="输入域名或网址，每行一个"></textarea>
            <label for="prefBlog">博客 RSS 地址</label>
            <input id="prefBlog" type="text" spellcheck="false" maxlength="512" placeholder="粘贴公开的 RSS 链接">
            <label for="prefGsc">Google 搜索资源（GSC）</label>
            <textarea id="prefGsc" rows="2" spellcheck="false" placeholder="域名或完整网址前缀，每行一个"></textarea>
            <details><summary>搜索流量接入说明</summary>
              <p>请使用自己的 Search Console 资源，向服务账号授予读取权限。将密钥文件保存在本机的 <code>~/.config/daily-workbench/public/gsc-service-account.json</code>。请勿在这里粘贴密钥。</p>
            </details>
            <button type="submit">保存网站设置</button>
            <button type="button" id="prefWebSync" disabled>仅同步网站</button>
          </fieldset>
          <p role="status"></p>
        </form>
      </details>`}
      <div id="prefSaved" role="status"></div><div id="prefError" role="alert"></div>
    </div>`;
  document.body.appendChild(box);
  const labels=Object.fromEntries(TYPES);
  function renderTabs(){
    const order=navOrder(), hidden=hiddenTabs();
    $("prefNavRows").innerHTML=order.map((id,i)=>`<div class="prefNavRow" data-tab="${id}">
      <span>${esc(labels[id])}</span><button type="button" data-pref="up" aria-label="上移${esc(labels[id])}" ${i===0?"disabled":""}>↑</button>
      <button type="button" data-pref="down" aria-label="下移${esc(labels[id])}" ${i===order.length-1?"disabled":""}>↓</button>
      <button type="button" data-pref="visibility" aria-label="${hidden.includes(id)?"显示":"隐藏"}${esc(labels[id])}" ${id==="ledger"?"disabled":""}>${hidden.includes(id)?"显示":"隐藏"}</button></div>`).join("");
    for(const option of $("prefStart").options) option.disabled=hidden.includes(option.value);
    $("prefStart").value=startPage();
  }
  renderTabs();
  const sync=()=>{
    $("prefDuration").value=String(focusDefaultMinutes());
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
      if(target.id==="prefDuration"){
        localStorage.setItem("wb_focus_default_min",target.value);
        if(!focusTimer.running&&focusTimer.status!=="paused") setFocusDuration(+target.value);
      }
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
    if(["up","down","visibility","reset-tabs"].includes(key)){
      const id=e.target.closest("[data-tab]")?.dataset.tab;
      try{
        if(key==="reset-tabs"){
          localStorage.removeItem("wb_nav_order");
          localStorage.removeItem("wb_nav_hidden");
        }else if(key==="visibility"&&id!=="ledger"){
          const hidden=new Set(hiddenTabs());
          if(hidden.has(id)) hidden.delete(id); else hidden.add(id);
          localStorage.setItem("wb_nav_hidden",JSON.stringify([...hidden]));
          if(hidden.has(localStorage.getItem("wb_start_type"))) localStorage.removeItem("wb_start_type");
          if(hidden.has(curType)) setType("ledger");
        }else if(key==="up"||key==="down"){
          const order=navOrder(), i=order.indexOf(id), j=i+(key==="up"?-1:1);
          if(i>=0&&j>=0&&j<order.length){
            [order[i],order[j]]=[order[j],order[i]];
            localStorage.setItem("wb_nav_order",JSON.stringify(order));
          }
        }
        applyTabLayout();renderTabs();
        const row=id&&$("prefNavRows").querySelector(`[data-tab="${id}"]`);
        if(row) (row.querySelector(`[data-pref="${key}"]:not(:disabled)`)||row.querySelector("button:not(:disabled)"))?.focus();
      }catch{$("prefError").textContent="无法保存，请允许浏览器存储本机数据。";}
      return;
    }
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
  bindWebMonitor(box,section==="web");
}
