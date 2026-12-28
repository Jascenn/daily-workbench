/*
 * [INPUT]: 工作台会话、偏好设置对话框、同源网站配置接口。
 * [OUTPUT]: 分别保存站点、RSS 与搜索资源。清空并保存即停用。
 * [POS]: 手动同步只运行保存的站点、RSS 与 GSC。保存时不联网探测，不接收或展示密钥。关闭设置后丢弃迟到的结果。
 * [PROTOCOL]: Update this header on change, then check AGENTS.md
 */
function bindWebMonitor(box,expand){
  const details=box.querySelector("#prefWeb");
  if(!details||guest||!SERVED)return;
  const form=details.querySelector("form"), status=details.querySelector('[role="status"]');
  const controls=form.querySelector("fieldset");
  const valid=()=>box.open&&!guest&&SERVED;
  let revision="",busy=false;
  const refresh=form.querySelector("#prefWebSync");
  async function request(save,sync=false){
    if(!valid()||busy)return;
    busy=true;controls.disabled=true;
    const lines=id=>$(id).value.split(/\n/).map(v=>v.trim()).filter(Boolean);
    const config=save?{sites:lines("prefSites"),rss:$("prefBlog").value.trim(),gsc:lines("prefGsc")}:null;
    status.textContent=sync?"正在同步已保存的网站来源…":save?"正在保存…":"正在读取…";
    try{
      const res=await fetch("/api/plugins/web-monitor",save||sync?{method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({action:sync?"refresh":"save",revision,config})}:{cache:"no-store"});
      const result=await res.json();
      if(!valid())return;
      if(!res.ok)throw Error(result.error||"请重新打开设置后再试。");
      revision=result.revision;
      const cfg=result.config;
      $("prefSites").value=cfg.sites.join("\n");
      $("prefBlog").value=cfg.rss;
      $("prefGsc").value=cfg.gsc.join("\n");
      const any=cfg.sites.length||cfg.rss||cfg.gsc.length;
      refresh.disabled=!any;
      status.textContent=sync?"已更新快照，请在「自媒体运营 → 网站与博客」查看各来源状态。":save?(any?"已保存，下次网站同步时生效。":"已停用网站、博客和搜索监控。"):"";
      if(cfg.gsc.length&&(!sync||!result.keyReady))status.textContent+=result.keyReady?" 已找到密钥，授权待同步验证。":" 尚未找到服务账号文件，请查看接入说明。";
      if(save||sync){
        if(webPresenceLoading)await webPresenceLoading;
        if(guest)return;
        webPresence=null;
        await loadWebPresence();
        if(!guest&&curType==="content")renderContent();
      }
    }catch(e){if(valid())status.textContent=e.message;}
    finally{busy=false;controls.disabled=!revision;}
  }
  details.addEventListener("toggle",()=>{
    if(details.open){
      details.scrollIntoView({block:"start"});
      if(!revision)request(false);
    }
  });
  const help=details.querySelector("fieldset details");
  help.addEventListener("toggle",()=>{
    if(help.open)help.scrollIntoView({block:"nearest"});
  });
  form.addEventListener("input",()=>{refresh.disabled=true;});
  refresh.onclick=()=>request(false,true);
  form.onsubmit=e=>{e.preventDefault();request(true);};
  if(expand)details.open=true;
}
document.addEventListener("click",e=>{
  if(e.target.closest?.("[data-web-settings]")&&SERVED&&!guest)openPreferences("web");
});
