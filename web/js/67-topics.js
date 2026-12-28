/*
 * [INPUT]: 已登录的插件清单、隔离工具页、主站主题、手选资讯、来源摘要及选题建议。
 * [OUTPUT]: wbTopics 驱动选题视图、关键词、可选联网搜索、来源推荐、灵感、备份与手动建稿。
 * [POS]: 只向校验通过的本机选题包开放消息。旧选题经确认后导入。SQLite 保存选题和分组，工作台原有编辑器负责正文。
 * [PROTOCOL]: Update this header on change, then check AGENTS.md
 */
const wbTopics=(()=>{
  const id="lingyi/topics",key="wb.topics.v1";
  let release=null,original=[],timer=null,busy=null,dirty=false,stale=false,epoch=0;
  let writingView="docs",loadingState=0;
  let frame=null,request=null,book=null,ready=false,total=0,baseline=null,queued=null,failed=false,handshake=false;
  const allowed=()=>SERVED&&!guest&&!!release?.integrity&&release.enabled;
  async function pluginApi(path,body){
    const options={cache:"no-store",redirect:"error"};
    if(body)Object.assign(options,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
    const res=await fetch("/api/plugins"+path,options);
    const data=await res.json();
    if(!res.ok)throw Object.assign(Error(data.error||"选题操作失败。"),{status:res.status});
    return data;
  }
  const theme=()=>document.documentElement.dataset.theme==="dark"?"dark":"light";
  function post(kind,data={}){
    if(frame&&allowed())frame.contentWindow?.postMessage({tag:"wb-topics-host-v1",kind,data},"*");
  }
  // 宿主只把启用规则所选的摘要传给已校验的插件。原始快照不进入选题备份。
  let reading=null,lastRead=0;
  let exploring=null;
  const visible=()=>ready&&allowed()&&writingView==="topics"&&!$("screenWriting").hidden&&!document.hidden;
  function excerpts(source,data){
    const rows=[],list=x=>Array.isArray(x)?x:[],cut=(x,n)=>typeof x==="string"?x.trim().slice(0,n):"";
    function add(item,name,body,url,date){
      const title=cut(item.title,300);
      if(!title)return;
      rows.push({source,title,sourceName:cut(name,100),body:cut(body,2000),
        link:typeof url==="string"&&url.length<=2048?safeUrl(url):"",published:cut(date,40)});
    }
    if(source==="rss"){
      const news=list(data.sections).find(s=>s?.id==="news");
      if(!Array.isArray(news?.items))throw Error();
      for(const row of news.items)add(row,row.source,row.summary,row.link,row.published);
    }else if(source==="wechat"){
      if(data.available!==true)throw Error();
      for(const account of list(data.accounts)){
        for(const row of list(account.learningTopics)){
          if(row.kind==="group")add(row,"群内话题",row.summary,row.sourceUrl,row.at);
        }
      }
      for(const row of list(data.crossGroupTopics)){
        add(row,"跨群讨论","",row.sources?.[0]?.url,row.latest||data.generatedAt);
      }
    }else if(source==="zsxq"){
      if(!Array.isArray(data.items))throw Error();
      for(const row of [...data.items,...list(data.weekly?.items)]){
        add(row,row.group,row.excerpt,row.url||row.mobileUrl,row.publishedAt);
      }
    }
    return rows;
  }
  async function readSources(force=false){
    if(!visible()||(!force&&(reading||Date.now()-lastRead<300000)))return;
    reading?.abort();
    const current=reading=new AbortController(),revision=collectorRevision;
    const wanted=new Set((book?.rules||[]).filter(g=>g.enabled).flatMap(g=>g.sources));
    const paths={rss:SECTIONS_API,wechat:WECHAT_API,zsxq:ZSXQ_DAILY_API};
    const channels=Object.keys(paths).filter(k=>wanted.has(k)),unavailable=[];
    const limit=setTimeout(()=>current.abort(),12000);
    const chunks=await Promise.all(channels.map(async k=>{
      try{
        const r=await fetch(paths[k],{cache:"no-store",signal:current.signal,redirect:"error"});
        if(!r.ok)throw Error();
        return excerpts(k,await r.json());
      }catch{unavailable.push(k);return []}
    }));
    clearTimeout(limit);
    if(current!==reading)return;
    reading=null;
    if(revision!==collectorRevision)return readSources(true);
    if(!visible()){lastRead=0;return}
    lastRead=Date.now();
    post("snapshots",{rows:chunks.flat(),unavailable});
  }
  async function publicSearch(request){
    const target=frame;
    if(!target||!allowed()||!supportsSearch())return;
    const action=request?.action;
    try{
      if(action==="schedule"&&!await flush())throw Error("请先保存关键词组。");
      if(target!==frame||!allowed())return;
      const data=await pluginApi("/topics/search",request);
      if(target===frame)post("publicSearch",{...data,action});
    }catch(e){
      if(target===frame)post("publicSearch",{error:e.message||"公开搜索暂不可用。",action});
    }
  }
  function supportsSearch(){
    const [major,minor]=String(release?.version||"").split(".").map(Number);
    return major>1||major===1&&minor>=3;
  }
  async function discover(replies=false){
    if(!visible()||exploring)return;
    const pending=exploring=new AbortController(),rev=collectorRevision;
    const options={cache:"no-store",redirect:"error",signal:pending.signal};
    if(replies)Object.assign(options,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:"read-x-replies"})});
    try{
      const response=await fetch("/api/plugins/topics/discovery",options),data=await response.json();
      if(!response.ok||!Array.isArray(data.rows))throw Error(data.error||"选题来源暂时不可用");
      if(exploring===pending&&rev===collectorRevision)post("discovery",data);
    }catch(e){
      if(exploring===pending)post("discovery",{error:e.message||"暂时读不到来源，请稍后刷新。"});
    }finally{
      if(exploring===pending)exploring=null;
    }
  }
  function summary(){
    const p=$("wrDescription");
    if(!p||writingView!=="topics"||!allowed())return;
    const items=book?.items||[];
    p.textContent=failed?"选题未保存，请先导出备份再刷新。":!ready?"正在读取选题库…":
      items.filter(t=>t.state!==5).length+" 个选题 · "+items.filter(t=>t.state===2).length+" 个准备写 · "+total+" 条素材 · "+(dirty||busy?"保存中…":"本机 SQLite");
  }
  // 版本号随写入提交，旧窗口不能替其他窗口覆盖新内容。
  const storePath="/topics/library";
  async function readBook(){
    let old;
    try{old=localStorage.getItem(key)}catch{}
    if(!old)return pluginApi(storePath);
    const marker=key+".public.migrated";
    const fingerprint=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(old)))).join(".");
    try{if(localStorage.getItem(marker)===fingerprint)return pluginApi(storePath)}catch{}
    let data;
    // 同一浏览器地址可能曾运行别的工作台。未同意时不上传旧选题内容。
    if(!allowed()||!confirm("发现本浏览器以前的选题和素材。确认属于你并合并到当前公开版？取消会跳过导入，保留原件。"))return pluginApi(storePath);
    try{data=await pluginApi(storePath,{action:"migrate",book:JSON.parse(old)})}
    catch(e){
      if(!(e instanceof SyntaxError)&&e.status!==400&&e.status!==413)throw e;
      notify("未能合并浏览器旧数据，原件仍在。当前显示本机 SQLite 选题。","warn");
      return pluginApi(storePath);
    }
    try{localStorage.setItem(marker,fingerprint)}catch{}
    if(data.conflicts)notify("已有 "+data.conflicts+" 条不同版本，保留了数据库内容与浏览器原件。","warn");
    return data;
  }
  function save(){
    dirty=true;summary();clearTimeout(timer);
    if(!stale)timer=setTimeout(flush,260);
  }
  async function flush(){
    clearTimeout(timer);
    if(busy){await busy;return !failed&&(!dirty||flush())}
    if(!dirty||!book||stale)return !dirty;
    const token=epoch,change=book;
    dirty=false;
    busy=pluginApi(storePath,{action:"save",revision:baseline,book:change}).then(data=>{
      if(token!==epoch)return;
      baseline=data.revision;failed=false;post("memory",{failed:false});
    }).catch(error=>{
      if(token!==epoch)return;
      failed=dirty=true;stale=error.status===409;
      const message=error.message||"选题保存失败，请先导出备份。";
      post("memory",{failed:true,message});notify(message,"warn");
    }).finally(()=>{
      if(token!==epoch)return;
      busy=null;summary();
      if(dirty&&!failed)timer=setTimeout(flush,0);
    });
    await busy;
    return token===epoch&&!failed&&(!dirty||flush());
  }
  function protect(event){
    if(!dirty&&!busy)return;
    if(!failed)flush();
    event.preventDefault();event.returnValue="";
  }
  if(typeof window.addEventListener==="function"){
    window.addEventListener("beforeunload",protect);
    document.addEventListener("visibilitychange",()=>{if(document.hidden&&dirty&&!failed)flush()});
  }
  function unmount(){
    if(!request&&!frame&&!queued)return;
    reading?.abort();reading=null;lastRead=0;exploring?.abort();exploring=null;
    if(dirty&&!stale&&!busy)flush();
    ++epoch;clearTimeout(timer);original=[];dirty=false;stale=false;busy=null;
    request?.abort();request=null;frame=null;book=null;queued=null;baseline=null;
    failed=false;handshake=false;ready=false;
    $("wrTopicsFrame")?.replaceChildren?.();
  }
  function action(kind,data={}){
    if(!allowed())return;
    if(ready)post(kind,data);
    else queued={kind,data};
  }
  function open(){
    if(!allowed())return;
    $("collectorSettings")?.close();
    $("wbPreferences")?.close();
    setType("writing");view(true);
  }
  function download(name,contents){
    if(typeof name!=="string"||typeof contents!=="string"||!/\.(md|json)$/.test(name))return;
    const a=document.createElement("a");
    a.download=name.replace(/[\\/:*?"<>|\x00-\x1f]/g,"-");
    a.href=URL.createObjectURL(new Blob([contents],{type:name.endsWith(".md")?"text/markdown;charset=utf-8":"application/json"}));
    a.click();setTimeout(()=>URL.revokeObjectURL(a.href),4000);
  }
  function source(url){
    if(typeof url!=="string"||!/^https?:\/\//i.test(url))return;
    const panel=$("wrTopicsSource"),a=panel.querySelector("a");
    a.href=url;panel.querySelector("p").textContent=url;
    if(!panel.open)panel.showModal();
  }
  function start(topicId){
    const topic=book?.items?.find(t=>t.id===topicId);
    if(!visible())return;
    if(!topic){view(false);return}
    // 沿用原写作表单。这里只预填标题，不创建文件。
    openWritingCreate("公众号");
    $("writingCreateName").value=topic.title;
  }
  function receive(e){
    if(!frame||e.source!==frame.contentWindow||e.origin!=="null"||!allowed()||e.data?.tag!=="wb-topics-v1")return;
    const d=e.data;
    if(d.kind==="hello"&&!handshake){
      handshake=true;
      return post("init",{theme:theme(),book,original});
    }
    if(!handshake)return;
    if(d.kind==="ready"&&!ready){
      book=d.book;total=d.total;ready=true;
      $("wrTopicsStatus").hidden=true;summary();
      if(queued){post(queued.kind,queued.data);queued=null}
      return;
    }
    if(!ready)return;
    if(d.kind==="save"&&Array.isArray(d.book?.items)&&Array.isArray(d.book?.marks)){
      book=d.book;total=book.raw?.length??total;save();return;
    }
    if(writingView!=="topics"||$("screenWriting").hidden)return;
    if(d.kind==="watch")return readSources(true);
    if(d.kind==="publicSearch")return publicSearch(d.request);
    if(d.kind==="discover")return discover(d.replies===true);
    if(d.kind==="check")return readSources();
    if(d.kind==="write")flush().then(ok=>{if(ok&&visible())start(d.id)});
    if(d.kind==="link")source(d.url);
    if(d.kind==="download")download(d.name,d.contents);
  }
  async function mount(){
    if(request||frame||!allowed())return;
    const pending=new AbortController();
    request=pending;
    const status=$("wrTopicsStatus");
    status.hidden=false;status.textContent="正在打开选题库…";
    try{
      const res=await fetch("/api/plugins/topics/page",
        {cache:"no-store",integrity:release.integrity,signal:pending.signal,redirect:"error"});
      if(!res.ok)throw Error();
      const html=await res.text();
      if(pending.signal.aborted||!allowed())return;
      const data=await readBook();
      if(pending.signal.aborted||!allowed())return;
      baseline=data.revision;book=data.book;original=data.original;
      if(!book||!Array.isArray(book.items)||!Array.isArray(book.marks))throw Error();
      frame=document.createElement("iframe");frame.title="选题库";
      frame.referrerPolicy="no-referrer";frame.setAttribute("sandbox","allow-scripts");
      frame.srcdoc=html;$("wrTopicsFrame").replaceChildren(frame);
    }catch(e){
      if(pending.signal.aborted)return;
      status.textContent="选题库载入失败，请检查插件版本和本机存储后重试。";
      const b=document.createElement("button");b.className="btn ghost";b.textContent="重新载入";
      b.onclick=()=>{unmount();mount()};status.append(b);
      if(writingView==="topics")$("wrDescription").textContent="选题库暂时不可用";
    }finally{if(request===pending)request=null}
  }
  function view(on){
    const show=!!on&&allowed();
    writingView=show?"topics":"docs";
    $("wrViewBar").hidden=!allowed();
    $("wrViewDocs").setAttribute("aria-pressed",String(!show));
    $("wrViewTopics").setAttribute("aria-pressed",String(show));
    $("wrTopicsView").hidden=$("wrTopicsActions").hidden=!show;
    if(curType==="writing")renderTypeBar();
    if($("wrTopicsOnline"))$("wrTopicsOnline").hidden=!show||!supportsSearch();
    if(show){
      $("screenWriting").setAttribute("data-topic-view","");
      summary();mount();
      if(ready&&book?.rules?.length)readSources();
    }else{
      $("screenWriting").removeAttribute?.("data-topic-view");
      if($("wrTopicsSource")?.open)$("wrTopicsSource").close();
      if(dirty&&!failed)flush();
    }
  }
  function configure(next){
    loadingState++;
    if(!next||!next.enabled||release?.generation!==next.generation)unmount();
    release=next;
    if($("wrViewBar"))view(writingView==="topics");
  }
  async function sync(deepLink=false){
    if(!SERVED||guest){configure(null);return}
    const seq=++loadingState;
    try{
      const data=await pluginApi("/topics");
      if(seq!==loadingState||guest)return;
      configure(data);
      if(deepLink&&location.hash==="#topics"){
        if(allowed())open();else openCollectorSettings();
      }
    }catch{
      if(seq===loadingState&&deepLink&&location.hash==="#topics")notify("暂时无法读取选题库。","warn");
    }
  }
  async function change(action,pkg,generation){
    if(guest||!SERVED||!await flush())throw Error("请先处理未保存的选题。");
    const result=await pluginApi("/topics",{action,generation,package:pkg});
    if(!guest)configure(result);
    return result;
  }
  if(typeof window.addEventListener==="function")window.addEventListener("message",receive);
  if(typeof MutationObserver!=="undefined")new MutationObserver(()=>post("theme",{theme:theme()}))
    .observe(document.documentElement,{attributes:true,attributeFilter:["data-theme"]});
  return {id,allowed,configure,sync,view,open,action,flush,change};
})();
