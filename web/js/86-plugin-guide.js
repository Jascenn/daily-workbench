/*
 * [INPUT]: 登录态、本机清单和插件开关，在用户选择后检测本机工具。
 * [OUTPUT]: 可跳过的兴趣设置、环境提示、任务与手动流程。
 * [POS]: 仅在插件库打开时读取。关闭或进入访客模式，清空内容并忽略迟到的响应。
 * [PROTOCOL]: Update this header on change, then check AGENTS.md
 */
const wbGuide=(()=>{
  const tabs={profile:"初次使用",checks:"环境检查",tasks:"本机任务",flows:"个人流程"};
  const hints={
    自媒体创作者:"先在选题库记下一个选题，再去 AI 写作整理草稿。接入社交账号是可选步骤。",
    独立开发者:"用个人流程记录一次发布步骤，遇到问题时再添加返工记录。",
    自由职业者:"用本机任务记录待办和负责人，常用的交付步骤可以存为个人流程。",
    团队管理者:"从本机任务和返工复盘开始。多人协作需另接自己的中枢。",
    个人学习:"将读到的问题保存到选题库，整理成自己的学习笔记。",
    自定义:"按需开启下方插件。没有历史数据时，可先手动添加选题、流程或任务。"
  };
  const box=$("pluginGuide"), dialog=$("collectorSettings");
  const button=(op,title,attr="")=>`<button type="button" data-guide="${op}" ${attr}>${title}</button>`;
  let epoch=0, tab="", state=null, busy=false;
  function reset(){
    ++epoch; state=null; tab=""; busy=false;
    if(!box)return;
    box.innerHTML="";
    box.hidden=guest||!SERVED||!dialog.open;
    if(!box.hidden)paint();
  }
  const escValue=value=>esc(value).replaceAll('"',"&quot;").replaceAll("'","&#39;");
  function profile(){
    const {role,terms,domains}=state.profile;
    return `<p>无需注册或连接账号。选择用途只会改变下方建议，不会替你启用插件。</p>
    <label for="guideRole">主要用途<select id="guideRole" name="role">${Object.keys(hints).map(r=>`<option ${r===(role||"自定义")?"selected":""}>${r}</option>`).join("")}</select></label>
    <p id="guideHint">${hints[role||"自定义"]}</p>
    <label for="guideTerms">关注词（选填）<input id="guideTerms" name="terms" value="${escValue(terms.join("，"))}" placeholder="用逗号分隔，最多 30 个"></label>
    <label for="guideDomains">排除域名（选填）<input id="guideDomains" name="domains" value="${escValue(domains.join("，"))}" placeholder="只填域名，多个用逗号分隔"></label>
    <p>仅影响选题库的趋势推荐。关注词留空时，沿用启用的分组关键词或通用词。没有相关素材时不生成推荐。</p>
    <button type="submit">保存到本机</button>`;
  }
  function checks(){
    const c=state.checks;
    if(!c)return "<p>只检查本机工具和登录状态，不联网验证，不安装软件。</p>"+button("check","开始检查");
    return `<p>X · ${c.x}　小红书 · ${c.xhs}</p>
      <p>Reddit · ${c.reddit?"检测到 Ego Lite":"需要 Ego Lite"}　YouTube · ${c.youtube?"检测到 yt-dlp":"需要 yt-dlp"}</p>
      <p>${c.apple?"本机支持小红书引导安装。":"小红书服务需自行配置。"}${c.mac?"":"部分自动化来源只支持 macOS。"}账号仍需在对应插件中连接并验证。未连接也能手动录入。</p>
      ${button("check","重新检查")}`;
  }
  function list(editing){
    const flow=tab==="flows", items=state[tab], row=items.find(i=>i.id===editing);
    if(flow?!state.canFlow:!state.canTask)return flow?
      "<p>请在下方「工作流总览」中开启总览和个人流程来源。手动流程无需配置文件。</p>":
      "<p>请先安装并开启下方的「AI 协作」和任务回执。本机任务无需连接外部服务。</p>";
    return `<p>${flow?"按顺序记录操作步骤，可在工作流总览查看。不会自动执行。":"仅在这台设备保存，不会向负责人发送消息或同步到中枢。"}</p>
      <input type="hidden" name="id" value="${escValue(row?.id||"")}">
      <label for="guideTitle">${flow?"流程名称":"任务名称"}<input id="guideTitle" name="title" required maxlength="80" value="${escValue(row?.title||"")}"></label>
      ${flow?`<label for="guideSteps">步骤<textarea rows="3" id="guideSteps" name="steps" required placeholder="每行一个步骤，最多 20 步">${esc(row?.steps.join("\n")||"")}</textarea></label>`:
        `<label for="guideOwner">负责人<input id="guideOwner" name="owner" maxlength="32" placeholder="自己" value="${escValue(row?.owner||"")}"></label>`}
      <button type="submit">${row?"保存修改":flow?"添加流程":"添加任务"}</button> ${row?button("cancel","取消"):""}
      ${items.map((i,n)=>`<div class="guide-item"><span>${esc(i.title)} · ${flow?i.steps.length+" 步":esc(i.owner)+(i.done?" · 已完成":"")}</span>
        ${button("edit","编辑",'data-n="'+n+'"')}${flow?"":button("finish",i.done?"重新打开":"完成",'data-n="'+n+'"')}</div>`).join("")}`;
  }
  function paint(editing="",message=""){
    const controls=Object.entries(tabs).map(([id,text])=>button(id,text,`aria-pressed="${id===tab}"`)).join("");
    const body=tab&&state?(tab==="profile"?profile():tab==="checks"?checks():list(editing)):"";
    box.innerHTML=`<div class="guide-nav">${controls}</div>${body?`<form>${body}</form>`:""}<div role="status">${esc(message)}</div>`;
  }
  async function read(data){
    if(guest||!SERVED||!dialog.open||busy)return;
    const own=++epoch;
    busy=true;
    const status=box.querySelector('[role="status"]');
    status.textContent="处理中…";
    try{
      const res=await fetch("/api/plugins/local",data?{method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({...data,revision:state.revision})}:{cache:"no-store"});
      const result=await res.json();
      if(own!==epoch||guest||!dialog.open)return;
      if(!res.ok)throw Error(result.error||"保存失败，请重新打开。");
      state=result;
      paint("",data&&data.action!=="check"?"已保存到本机。":"");
      if(data?.action==="flow")await loadCollectors();
    }catch(e){if(own===epoch)status.textContent=e.message;}
    finally{if(own===epoch)busy=false;}
  }
  async function open(kind){
    if(guest||!SERVED||busy)return;
    for(const id of ["workflowOptions","collabOptions"])if($(id)?.open)$(id).close();
    if(!dialog.open)await openCollectorSettings();
    if(guest||!dialog.open)return;
    tab=kind; state=null; dialog.scrollTop=0; paint(); await read();
  }
  const fields=(s,pattern)=>s.split(pattern).map(t=>t.trim()).filter(Boolean);
  box?.addEventListener("change",e=>{
    if(e.target.name==="role")$("guideHint").textContent=hints[e.target.value];
  });
  box?.addEventListener("submit",e=>{
    e.preventDefault();
    const v=Object.fromEntries(new FormData(e.target));
    if(tab==="profile")read({...v,action:"profile",terms:fields(v.terms,/[,，\n]/),domains:fields(v.domains,/[,，\s]/)});
    if(tab==="tasks")read({...v,action:"task"});
    if(tab==="flows")read({...v,action:"flow",steps:fields(v.steps,/\n/)});
  });
  box?.addEventListener("click",e=>{
    const {guide:op,n}=e.target.dataset;
    if(!op||busy||guest)return;
    if(op===tab)return reset();
    if(Object.hasOwn(tabs,op))return open(op);
    if(op==="check")return read({action:"check"});
    if(op==="cancel")return paint();
    const item=state[tab][n];
    if(op==="edit"){paint(item.id);box.querySelector('[name="title"]').focus();}
    if(op==="finish")read({action:"finish",id:item.id,done:!item.done});
  });
  dialog?.addEventListener("close",reset);
  document.addEventListener("click",e=>{
    if(e.target.dataset?.guideLink)open(e.target.dataset.guideLink);
  });
  return {open,reset};
})();
