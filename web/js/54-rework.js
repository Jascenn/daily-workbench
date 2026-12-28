/**
 * [INPUT]: 协作开关、返工包安装代次、工作台登录与访客状态、51-rework.html、同源 /api/rework。
 * [OUTPUT]: wbRework.configure 按插件状态挂载或释放总览与返工子页。
 * [POS]: 两个入口共享一份数据。列表与详情共用状态灯。只读示例仅按需在视图层追加。候选经确认才进入时间线与周报。
 * [PROTOCOL]: Update this header on change, then check AGENTS.md
 */
const wbRework=(()=>{
 let app=null,started=false,generation=null,mode='';
 function configure(info){
  const next=info?.enabled?info.generation:null;
  if(generation===next){
   if(started&&mode!==accessMode())return refreshAccess();
   if(started&&app&&app.revision()!==info?.revision)app.refresh(false,true);
   return;
  }
  generation=next;
  app?.dispose();app=null;
  if(started)refreshAccess();
 }
 const allowed=()=>generation!==null&&wbCollab.review()&&SERVED&&!guest&&!!document.getElementById('wbReworkStyle')?.content;
 const entry=()=>document.getElementById('wbReworkEntry');
 const accessMode=()=>allowed()?[wbCollab.on('rework'),wbCollab.on('weekly')].join():'';
 function open(weekly=false){
  if(!app||!allowed()||!wbCollab.on(weekly?'weekly':'rework')){
   notify('请先在插件库开启返工记录，选择独立记录或协作分项。','warn');return;
  }
  return app.refresh(!weekly,false,weekly);
 }
 function refreshAccess(){
  const next=accessMode();
  if(next!==mode){app?.dispose();app=null;mode=next}
  if(!next){
   if(entry())entry().hidden=true;
   return;
  }
  if(!app)app=createReworkBook(allowed,notify);
  const writable=wbCollab.on('rework');
  entry().hidden=!writable;
  entry().onclick=writable?()=>app.refresh(true):null;
  if(location.hash==='#rework-weekly'&&wbCollab.on('weekly'))return open(true);
  return app.refresh(writable&&location.hash==='#rework');
 }
 function boot(){
  if(!document.getElementById('wbReworkStyle')?.content)return;
  started=true;
  window.addEventListener('hashchange',()=>{if(['#rework','#rework-weekly'].includes(location.hash))open(location.hash==='#rework-weekly')});
 }
 return {open,configure,refreshAccess,boot,poll(){if(allowed()&&app)app.refresh(false,true)}};
})();

function createReworkBook(allowed,showNotice){
const controller=new AbortController(),{signal}=controller;
const doc=id=>document.getElementById(id);
const home=doc('wbReworkHome'),book=doc('wbReworkBook'),entry=doc('wbReworkEntry');
function mount(host){
 const root=host.shadowRoot||host.attachShadow({mode:'open'});
 root.replaceChildren(doc('wbReworkStyle').content.cloneNode(true),doc(host.id+'Template').content.cloneNode(true));
 return root;
}
const pulse=mount(home),root=mount(book);
const $=id=>root.getElementById(id)||pulse.getElementById(id);
const small=matchMedia('(max-width:700px)'),modal=$('rwModal');
let rows=[],sel='',tab='all',project='',last=null,timer,scrollYList=0;
let revision=-1,candidates=[],enabled=false,scan={},writing=false,loading=0;
const paths={
 undo:'M9 14 4 9l5-5M4 9h10a6 6 0 0 1 0 12h-3',sun:'M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0',
 moon:'M20.7 14.1A9 9 0 0 1 9.9 3.3 9 9 0 1 0 20.7 14.1Z',data:'M3 4h18v4H3zM5 8v12h14V8m-9 5h4',plus:'M5 12h14M12 5v14',info:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 11v5m0-9v.4',search:'M18 10.5A7.5 7.5 0 1 1 3 10.5a7.5 7.5 0 1 1 15 0M16 16l5 5',down:'m6 9 6 6 6-6',filter:'M3 6h18M6 12h12m-9 6h6',close:'m6 6 12 12M6 18 18 6',
 folder:'M3 6a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z',copy:'M10 8h9a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-9a2 2 0 0 1-2-2v-9a2 2 0 0 1 2-2ZM15 5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2',check:'m5 12 4 4L19 6',repeat:'M4 10V8a3 3 0 0 1 3-3h13l-3-3m3 3-3 3M20 14v2a3 3 0 0 1-3 3H4l3 3m-3-3 3-3',rule:'M9 5H6a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2h-3M9 3h6v4H9zM8 14l3 3 5-6',
 edit:'m14 5 5 5m-15 6 13-13q1-1 2 0l2 2q1 1 0 2L8 20l-5 1ZM14 21h7',back:'m10 5-7 7 7 7M3 12h18',export:'M4 16v4h16v-4M12 3v12m-5-5 5 5 5-5',import:'M4 16v4h16v-4M12 15V3M7 8l5-5 5 5'
};
const ic=name=>'<svg class="i" aria-hidden="true" viewBox="0 0 24 24"><path d="'+paths[name]+'"/></svg>';
const esc=v=>String(v??'').replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
const day=()=>{const d=new Date();return new Date(+d-d.getTimezoneOffset()*60000).toISOString().slice(0,10)};
const get=()=>rows.find(x=>x.id===sel);
const fails=x=>x.events.filter(e=>e[0]==='fail').length;
const ruled=x=>x.events.slice().reverse().find(e=>['rule','edit'].includes(e[0]))?.[0]==='rule';
function streak(x){let n=0;for(const e of x.events.slice().reverse()){if(e[0]!=='pass')break;n++}return n}
const date=x=>x.events.at(-1)[1];
const dt=d=>d.slice(5).replace('-','/');
const need=x=>ruled(x)&&streak(x)<3;
function state(x){
 const light=(tone,label)=>'<span class="status '+tone+'">'+label+'</span>';
 if(x.archived)return light('archived','已归档');
 if(!ruled(x))return light('fail','待落实');
 const n=streak(x);
 if(n>=3)return light('ok','已验证');
 return light('fail',n?'验证中':'待复查');
}
const button=(k,label,icon='',type='simple',title='')=>'<button type="button" class="'+type+'" data-act="'+k+'" '+(title?'title="'+title+'" aria-label="'+title+'"':'')+'>'+(icon?ic(icon):'')+label+'</button>';
function notify(msg){clearTimeout(timer);$('rwToast').textContent=msg;$('rwToast').hidden=false;timer=setTimeout(()=>$('rwToast').hidden=true,3000)}
for(const [id,name,label] of [['new','plus','记录返工'],['checks','rule','<span>检查清单</span>'],['close','close'],['searchIcon','search']])$(id).innerHTML=ic(name)+(label||'');
// ===== 本机数据与备份。写入前检查其他标签页，导入前校验事件顺序 =====
function validate(data){
 const valid=(s,n)=>typeof s==='string'&&s.trim()&&s.length<=n;
 const seen=new Set();
 if(data?.format!=='lingyi-rework/1'||!Array.isArray(data.rows)||data.rows.length>2500)throw Error('请选择由本工具导出的完整 JSON 备份。');
 return data.rows.map(x=>{
  if(!x||!valid(x.id,64)||!/^[\w-]+$/.test(x.id)||seen.has(x.id)||!valid(x.title,60)||!valid(x.project,28)||!valid(x.desc,1000)||!valid(x.rule,600)||!Array.isArray(x.events)||x.events[0]?.[0]!=='fail'||(x.archived!=null&&typeof x.archived!=='boolean'))throw Error('记录格式不正确或编号有重复。');
  seen.add(x.id);let prev='',hasRule=false;
  for(const ev of x.events){
   if(!Array.isArray(ev)||ev.length<3||ev.length>4)throw Error('记录缺少必要信息。');
   const [type,d,text,quote]=ev;
   if(!['pass','rule','fail','edit'].includes(type)||!valid(d,10)||!/^\d{4}-\d{2}-\d{2}$/.test(d)||isNaN(Date.parse(d))||new Date(d).toISOString().slice(0,10)!==d||d<prev||!valid(text,1500)||(quote!=null&&quote!==''&&!valid(quote,400))||(type==='pass'&&!hasRule))throw Error('请检查事件日期、类型和内容。');
   if(type==='rule'||type==='edit')hasRule=type==='rule';prev=d;
  }
  return {id:x.id,title:x.title,project:x.project,desc:x.desc,rule:x.rule,events:x.events,archived:!!x.archived}
 });
}
const encode=v=>JSON.stringify({format:'lingyi-rework/1',rows:v});
// ===== 所有写入都以服务回读为准。后台刷新不能覆盖正在编辑的表单 =====
function dispose(){
 controller.abort();
 clearTimeout(timer);
 if(modal.open)modal.close();
 for(const el of [home,book]){el.hidden=true;el.shadowRoot.replaceChildren()}
 entry.onclick=null;entry.textContent='AI 返工记录';
 book.classList.remove('reading');
}
function accept(data){
 if(data.example){
  const {steps,...text}=data.example;
  const events=steps.map((note,i)=>[i===0?'fail':i===1?'rule':'pass',i<2?'':'第 '+(i-1)+' 次',note]);
  example={...text,id:exampleId,events};
 }
 if(data.revision!==revision)last=null;
 rows=data.rows;revision=data.revision;candidates=data.candidates;
 enabled=data.enabled;scan=data.scan;
}
async function request(action,values={}){
 if(signal.aborted||!allowed())throw Error('请登录本机工作台。');
 const opts={cache:'no-store',signal};
 if(action)Object.assign(opts,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action,revision,generation:wbCollab.reworkInfo()?.generation,...values})});
 const res=await fetch('/api/rework',opts);
 if(res.status===401&&!signal.aborted){wbCollab.configure(null);showNotice('登录已失效。请重新打开工作台。');throw Error('登录已失效。')}
 if(res.status===403&&!signal.aborted){
  const info=await res.json().catch(()=>null);
  if(info?.disabled){wbRework.configure(null);wbCollab.sync()}
  throw Error(info?.error||'返工记录不可用。');
 }
 if(!res.ok)throw Error((await res.json().catch(()=>null))?.error||'返工记录读取失败。');
 const data=await res.json();
 if(signal.aborted||!allowed())throw Error('本次读取已取消。');
 if(data.generation!==wbCollab.reworkInfo()?.generation||(!action&&data.weeklyOnly!==!wbCollab.on('rework'))){
  wbRework.configure(null);wbCollab.sync();throw Error('返工权限已变更。');
 }
 return data;
}
async function refresh(open=false,quiet=false,weekly=false){
 if(writing||modal.open)return;
 const ticket=++loading;
 try{
  const data=await request();
  if(ticket!==loading||writing||modal.open)return;
  if(quiet&&!home.hidden&&revision===data.revision&&data.scan.at===scan.at)return;
  accept(data);home.hidden=false;entry.textContent='AI 返工记录';
  if(weekly){
   openWeek();
   if(location.hash==='#rework-weekly')history.replaceState(null,'',location.pathname+location.search);
  }else if(open){
   setScreen('review');
   if(location.hash==='#rework')history.replaceState(null,'',location.pathname+location.search);
  }else render();
 }catch(err){
  if(signal.aborted)return;
  entry.textContent='重试读取返工记录';
  if(open||weekly)showNotice(err.message);
 }
}
async function write(action,values={}){
 if(writing)throw Error('上次操作仍在保存。');
 writing=true;loading++;
 try{accept(await request(action,values))}
 finally{writing=false}
}
function previous(candidateId){return {rows,sel,tab,project,q:$('q').value,candidateId}}
async function save(next,id,message,candidateId){
 validate(JSON.parse(encode(next)));
 const restore=previous(candidateId);
 await write('save',{rows:next,candidateId});
 last=restore;sel=id;project='';tab=get()?.archived?'archive':'all';$('q').value='';
 modal.close();render();notify(message);
}
async function undo(){
 if(!last)return;
 const restore=last;
 await write('undo',{rows:restore.rows,candidateId:restore.candidateId});
 sel=restore.sel;tab=restore.tab;project=restore.project;$('q').value=restore.q;
 last=null;render();notify('已撤销上次操作');
 if(!get())goBack();
}
function backup(){
 const url=URL.createObjectURL(new Blob([encode(rows)],{type:'application/json'}));
 const a=document.createElement('a');a.href=url;a.download='返工记录本-'+day()+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),5000);
}
// ===== 只读示例。独立标识不会与导入的记录编号重合 =====
const exampleId=Symbol('返工示例');
let example=null;
const exampleKey='wb_rework_show_example';
let showExample=false;
try{showExample=localStorage.getItem(exampleKey)==='1'}catch{}
function toggleExample(){
 showExample=!showExample;
 try{localStorage.setItem(exampleKey,showExample?'1':'0')}catch{notify('示例设置仅在当前页面生效')}
 if(!showExample&&sel!==example.id){render();return}
 setScreen('review','all',showExample?example.id:'');
 const focus=book.classList.contains('reading')?$('detail').querySelector('.back'):trigger;
 focus.focus({preventScroll:true});
}
// ===== 列表与时间线 =====
function entryHTML(x){
 const demo=x===example;
 const attr=demo?'data-act="example"':'data-id="'+x.id+'"';
 const count=fails(x),label=demo?'示例':count>1?'返工 '+count+' 次':'';
 const stamp=demo?'':'<time>'+dt(date(x))+'</time>';
 return '<button class="entry" '+attr+' aria-current="'+(x.id===sel)+'">'+
  '<span class="line"><strong>'+esc(x.title)+'</strong>'+(label?'<span class="count">'+label+'</span>':'')+'</span>'+
  '<span class="meta"><span class="cut">'+esc(x.project)+'</span>'+state(x)+stamp+'</span></button>';
}
function render(){
 updateHome();
 if(!wbCollab.on('rework'))return;
 const active=rows.filter(x=>!x.archived);
 $('summary').textContent=active.length+' 个问题 · '+active.reduce((n,x)=>n+fails(x),0)+' 次返工 · '+active.filter(x=>fails(x)>1).length+' 个重复出现';
 const projects=Array.from(new Set(rows.map(x=>x.project)));
 $('scope').innerHTML='<option value="">全部项目</option>'+projects.map(p=>'<option>'+esc(p)+'</option>').join('');
 $('scope').value=project;$('rwUndo').disabled=!last;
 const q=$('q').value.trim().toLowerCase();
 const matched=rows.filter(x=>(!project||project===x.project)&&(!q||[x.project,x.title,x.desc,x.rule,...x.events.flat()].join(' ').toLowerCase().includes(q)));
 const open=matched.filter(x=>!x.archived);
 const tabs={all:['全部',open],repeat:['重复出现',open.filter(x=>fails(x)>1)],verify:['待复查',open.filter(need)],archive:['已归档',matched.filter(x=>x.archived)]};
 $('tabs').innerHTML=Object.entries(tabs).map(([id,[label,arr]])=>'<button data-tab="'+id+'" aria-pressed="'+(tab===id)+'">'+label+'<span>'+arr.length+'</span></button>').join('');
 $('checks').disabled=!tabs[tab][1].length||tab==='archive';
 const shown=tabs[tab][1].sort((a,b)=>date(b).localeCompare(date(a)));
 $('toggleExample').textContent=showExample?'隐藏示例':'显示示例';
 if(example&&showExample&&tab==='all'&&!q&&!project)shown.push(example);
 const selected=shown.find(x=>x.id===sel)||shown[0];
 sel=selected?.id||'';
 $('list').innerHTML=shown.map(entryHTML).join('')||'<div class="empty">'+ic('search')+(q||project?'没有符合条件的问题':tab==='archive'?'还没有归档记录':'这里暂时没有记录')+'<br>'+button('clear','查看全部','','btn')+'</div>';
 showDetail(selected);
}
function showDetail(x){
 const demo=x===example,el=$('detail'),back=button('back','问题列表','back','simple back');
 if(!x){book.classList.remove('reading');el.replaceChildren();return}
 const n=streak(x),count=fails(x),applied=ruled(x);
 const info=applied?'<div class="progress flex" title="每次再次返工或变更规则后，连续通过次数重新计算">'+[1,2,3].map(k=>'<span class="tick '+(n>=k?'on':'')+'"></span>').join('')+'连续通过 '+n+(n<3?' / 3':' 次')+'</div>':'<span class="small">尚未登记规则落地</span>';
 const actions=demo||x.archived?'':button('fail','再次返工','repeat','btn')+(applied?button('pass','复查通过','check','btn'):button('apply','登记已落实','rule','btn'));
 let failNum=0;
 const events=x.events.map(([k,d,text,quote])=>{
  const type=k==='edit'?'检查项已修改，待落实':k==='fail'?(++failNum===1?'首次返工':'再次返工'):k==='pass'?'复查通过':'规则已落实';
  const when=demo?'<span class="small">'+d+'</span>':'<time datetime="'+d+'">'+d+'</time>';
  return '<section class="event"><div class="evHead">'+type+when+'</div><p>'+esc(text)+'</p>'+(quote?'<blockquote>「'+esc(quote)+'」</blockquote>':'')+'</section>';
 }).reverse().join('');
 const edit=button('edit','编辑','','plain','编辑问题与检查项');
 const archive=button('archive',x.archived?'恢复跟踪':'归档','','plain',x.archived?'恢复跟踪':'归档问题');
 const tools=demo?button('toggleExample','隐藏示例','','plain'):edit+archive;
 const copyRule=demo?'':button('copy','复制','','plain');
 el.innerHTML='<div class="detail-title">'+back+'<h3>'+esc(x.title)+'</h3><div class="tools">'+tools+'</div></div>'+
 '<div class="badges"><span>'+(demo?'只读示例 · 不计入统计':esc(x.project))+'</span>'+state(x)+'</div><p class="desc">'+esc(x.desc)+'</p>'+
 '<section class="rule"><div class="row"><h4>'+(applied?'下次检查':'建议检查项')+'</h4>'+copyRule+'</div><p>'+esc(x.rule)+'</p><div class="row ruleFoot">'+info+'<div class="flex">'+actions+'</div></div></section>'+
 '<section class="history"><div class="row"><h4>返工时间线</h4><span class="small">'+count+' 次返工 · '+x.events.filter(e=>e[0]==='pass').length+' 次通过</span></div><div class="timeline">'+events+'</div></section>';
}
function goBack(){book.classList.remove('reading');window.scrollTo(0,scrollYList);$('list').querySelector('[aria-current=true]')?.focus({preventScroll:true})}
function readRow(id){
 sel=id;render();
 if(small.matches){
  scrollYList=window.scrollY;book.classList.add('reading');window.scrollTo(0,0);
  $('detail').querySelector('.back').focus({preventScroll:true});
 }else $('list').querySelector('[aria-current=true]')?.focus({preventScroll:true});
}
const openDialog=(title,body)=>{if(signal.aborted)return;$('heading').textContent=title;$('panel').innerHTML=body;$('error').textContent='';if(!modal.open)modal.showModal();modal.scrollTop=0;};
function form(title,body,confirm,handler){
 openDialog(title,'<form id="form">'+body+'<div class="actions">'+button('close','取消','','btn')+'<button type="submit" class="primary">'+confirm+'</button></div></form>');
 $('form').onsubmit=async e=>{
  e.preventDefault();const obj=Object.fromEntries(new FormData(e.currentTarget));
  for(const [k,v] of Object.entries(obj))obj[k]=v.trim();
  try{await handler(obj)}catch(err){if(!signal.aborted)$('error').textContent=err.message}
 };
}
const field=(id,label,html)=>'<label class="field" for="'+id+'">'+label+html+'</label>';
const txt=(key,label,val='',max=60,attr='')=>field('rw-'+key,label,'<input id="rw-'+key+'" required name="'+key+'" maxlength="'+max+'" value="'+esc(val)+'" autocomplete="off" '+attr+'>');
const area=(key,label,val='',max=600,required=true,lines=3)=>field('rw-'+key,label,'<textarea id="rw-'+key+'" name="'+key+'" rows="'+lines+'" maxlength="'+max+'" '+(required?'required':'')+'>'+esc(val)+'</textarea>');
const when=(min='',value=day())=>field('rw-date','发生日期','<input id="rw-date" name="date" type="date" required min="'+min+'" max="'+day()+'" value="'+value+'">');
function change(x,fn,info,candidateId){
 const next=structuredClone(rows),item=next.find(v=>v.id===x.id);fn(item);return save(next,item.id,info,candidateId);
}
function issueForm(x,candidate){
 const groups=[...new Set(rows.map(v=>v.project))];
 const match=rows.filter(v=>!v.archived);
 const choose=!x&&match.length?field('existing','记录到','<select id="existing"><option value="">新问题</option>'+match.map(v=>'<option value="'+v.id+'">再次返工 · '+esc(v.title)+'</option>').join('')+'</select>'):'';
 const description=area('desc',x?'问题说明':'哪里需要返工？',x?.desc||candidate?.text,1000,true,2)+area('rule','下次怎么检查？',x?.rule);
 form(x?'编辑问题':(candidate?'确认纠正 · '+candidate.source:'记录返工'),choose+txt('title','问题标题',x?.title)+
 '<div class="formrow">'+txt('project','所属项目',x?.project||project,28,'list="projects"')+(x?'':when('',candidate?.date))+'</div><datalist id="projects">'+groups.map(p=>'<option>'+esc(p)+'</option>').join('')+'</datalist>'+
 description+(x?'':area('quote','纠正原话（选填）',candidate?.text||'',400,false,2))+
 '<div class="small">'+(x&&ruled(x)?'修改检查项会保留旧版。新版需重新登记落实情况，再开始复查。':'仅存本机。请省略密钥、账号和私人资料。')+'</div>',x?'保存修改':'保存记录',async v=>{
  const {title,project,desc,rule}=v;
  if(!title||!project||!desc||!rule)throw Error('请填好标题、项目、问题说明和检查项。');
  if(rows.some(item=>item.id!==x?.id&&item.project===project&&item.title===title))throw Error('已有同名问题。请打开原记录，选择「再次返工」。');
  if(x){await change(x,item=>{
   if(item.rule!==rule)item.events.push(['edit',day(),'检查项已修改。此前版本为「'+item.rule+'」。新版为「'+rule+'」。']);
   Object.assign(item,{title,project,desc,rule})
  },'修改已保存');return}
  const id='r'+Date.now();await save([{id,title,project,desc,rule,events:[['fail',v.date,desc,v.quote]]},...rows],id,'返工已记录',candidate?.id);readRow(id);
 });
 if(choose)$('existing').onchange=e=>{const target=match.find(v=>v.id===e.target.value);if(target)eventForm(target,'fail',candidate)};
}
function eventForm(x,type,candidate){
 const pass=type==='pass',apply=type==='apply';
 const title=pass?'复查通过':apply?'登记规则已落实':'再次返工';
 const label=pass?'本次任务和核验结果':apply?'写进了哪里？如何生效？':'新任务里又发生了什么？';
 const hint=pass?'请记下另一项实际任务的核验依据。当场补救不算独立复查。':apply?'这里只记录你已完成的修改，不会替你修改 Skill。':'只登记新的返工。同一任务中的多条提醒只算一次。';
 form(title,'<div class="nudge"><b>'+esc(x.title)+'</b><br>'+esc(x.rule)+'</div>'+when(candidate?'':date(x),candidate?.date)+area('note',label,candidate?.text||'',1000)+(type==='fail'?area('quote','纠正原话（选填）',candidate?.text||'',400,false,2):'')+'<div class="small">'+hint+'</div>','保存记录',async v=>{
  if(!v.note)throw Error('请填写本次记录的依据。');
  if(x.events.some(e=>e[1]===v.date&&e[2]===v.note))throw Error('同一天已有这条记录，未重复计入。');
  await change(x,y=>{
   y.events.push([apply?'rule':type,v.date,v.note,v.quote||'']);
   y.events.sort((a,b)=>a[1].localeCompare(b[1]));
  },'已记录 · '+title,candidate?.id);
  if(small.matches&&!book.classList.contains('reading'))readRow(x.id)
 })
}
// ===== 组件入口 =====
function dataDialog(){
 openDialog('本地数据','<p>共 '+rows.length+' 个问题，包含已归档记录。正式记录保存在本机工作台。可导入独立版导出的 JSON。备份不含未确认候选和扫描设置。</p><div class="stack">'+button('export','导出 JSON 备份','export','btn')+button('import','从备份恢复','import','btn')+'</div><input id="file" hidden type="file" accept=".json,application/json"><div class="small">备份含全部记录和原话。仅在本机工作台读取和写入，请妥善保管。</div>');
 $('file').onchange=async e=>{
  try{const f=e.target.files[0];if(!f)return;
   if(f.size>12e6)throw Error('文件超过 12 MB，请选择小一些的备份。');
   const next=validate(JSON.parse(await f.text()));
   if(!next.length)throw Error('备份为空。');
   if(signal.aborted||!modal.open||!$('file'))return;
   form('恢复备份','<div class="nudge">将用 '+next.length+' 个问题替换当前 '+rows.length+' 个问题。恢复前会先导出当前备份，还可撤销一次。<br>来源文件：'+esc(f.name)+'</div>','确认恢复',()=>{
    backup();return save(next,next[0].id,'已恢复备份');
   });
  }catch(err){$('error').textContent='未导入。'+err.message;e.target.value=''}
 }
}
function about(){
 openDialog('统计口径与隐私','<h3>哪些算返工？</h3><p>每个问题的首次纠正和后续独立任务里再次发生的纠正各算一次。补充需求与同轮提醒不重复计数。待确认条目不参与统计。</p><h3>复查规则</h3><p>登记检查项已落实后，用独立任务验证，连续通过 3 次标为已验证。再次返工或修改检查项会重新计数。修改后需重新登记落实。</p><p>列表默认隐藏归档问题。自然周从周一开始，周报保留归档前的事件，重复问题按当周再次发生的问题去重。</p><h3>本机数据</h3><p>自动扫描只从近 30 天的本地用户短消息中按关键词筛选，可能漏选或误选。过滤常见敏感格式，确认前请再次检查。不会发送消息、修改 Skill 或写入知识库。</p>');
}
// ===== 候选与正式记录分离。仅建议归并，不自动判定两次任务相同 =====
function suggest(item){
 const norm=s=>s.toLowerCase().replace(/[^\p{L}\p{N}]/gu,'');
 const phrase=norm(item.text);
 let top=1,match;
 for(const row of rows){
  if(row.archived)continue;
  const sample=norm([row.project,row.title,row.desc,row.rule,...row.events.map(e=>e[3]||'')].join(' '));
  const grams=new Set();
  for(let i=0;i<phrase.length-1;i++){
   const pair=phrase.slice(i,i+2);
   if(sample.includes(pair))grams.add(pair);
  }
  const score=grams.size+(phrase.includes(norm(row.project))?2:0);
  if(score>top){top=score;match=row}
 }
 return match;
}
function inbox(note=''){
 const sources=Object.entries(scan.sources||{}).map(([s,v])=>esc(s)+' '+(v.available?v.files+' 份'+(v.errors?'，'+v.errors+' 份读取失败':''):'未找到目录')).join(' · ');
 const stamp=scan.at?esc(scan.at.slice(0,16).replace('T',' '))+' · '+sources:'还没有扫描本机历史';
 const cards=candidates.map(c=>{
  const match=suggest(c);
  return '<section class="audit" data-key="'+esc(c.id)+'"><div class="small">'+esc(c.source)+' · '+esc(c.date)+'</div><p>'+esc(c.text)+'</p>'+
   (match?'<div class="small">可能关联「'+esc(match.title)+'」</div>':'')+
   '<div class="actions">'+button('ignore','忽略','','simple')+(match?button('merge','记为再次返工','','btn'):'')+button('accept','整理入册','','btn')+'</div></section>';
 }).join('');
 openDialog('待确认 · '+candidates.length,'<p>近 30 天的本机纠正候选。确认后才计数，重复提醒可直接忽略。请在保存前核对并脱敏。</p>'+
  '<div class="tools-line">'+button('scan','立即扫描','','btn')+button('auto',enabled?'暂停自动扫描':'开启自动扫描','','textlink')+(last?.candidateId?button('undo','撤销上次审核','','textlink'):'')+'</div>'+
  '<div id="scanInfo">'+(enabled?'每 6 小时自动扫描':'自动扫描已暂停')+'<br>'+stamp+(note?'<br>'+esc(note):'')+'</div>'+(cards||'<p>暂无待确认的纠正。</p>'));
}
async function audit(act,b){
 const item=candidates.find(c=>c.id===b.closest('[data-key]')?.dataset.key);
 if(act==='accept')return issueForm(null,item);
 if(act==='merge')return eventForm(suggest(item),'fail',item);
 if(act==='ignore'){
  const before=previous(item.id),scroll=modal.scrollTop;
  await write('ignore',{candidateId:item.id});last=before;render();
  if(modal.open){inbox('已忽略，后续扫描不会重复提示。');modal.scrollTop=scroll}
  return;
 }
 if(act==='scan'||(act==='auto'&&!enabled)){
  const sources=wbCollab.reworkInfo().sources.join('、');
  const schedule=act==='scan'?'本次':'每 6 小时';
  if(!confirm(schedule+'读取本机 '+sources+' 近 30 天的用户消息？匹配的纠正片段会保存在本机，确认后才计入返工。'))return;
 }
 if(act==='scan')$('scanInfo').textContent='正在扫描本机会话…';
 await write(act,act==='auto'?{enabled:!enabled}:{});
 if(act==='auto')try{localStorage.setItem('wb_plugins_changed',String(Date.now()))}catch{}
 render();
 if(modal.open)inbox(act==='scan'?'扫描完成，新增 '+scan.added+' 条候选。':'');
}
function checklist(){
 const selected=[...$('list').querySelectorAll('[data-id]')].map(el=>rows.find(x=>x.id===el.dataset.id)).filter(x=>x&&!x.archived);
 if(!selected.length)return;
 const output=['开始前，只采用与本次任务有关的检查项。遵守我当次授权的操作范围。','',...selected.map((x,i)=>(i+1)+'. 【'+x.project+'】'+x.rule),'','完成时说明核对结果，指出未能确认的部分。'].join('\n');
 openDialog('本次检查清单','<p>按当前列表提取 '+selected.length+' 条检查项。只含项目与检查方法，不带对话原文。可编辑后粘贴到下一次任务中。</p>'+area('checklist','任务提示词',output,90000,true,10)+'<div class="actions">'+button('close','关闭','','btn')+button('copyAll','复制清单','copy','primary')+'</div>');
}
async function copy(x){
 const text=x.rule;
 try{await navigator.clipboard.writeText(text);if(!signal.aborted){if(modal.open)modal.close();notify('已复制到剪贴板')}}
 catch{if(signal.aborted)return;openDialog('手动复制',area('copy','请复制下方检查项',text));$('panel').querySelector('textarea').select()}
}
// ===== 子页在 Shadow DOM 中。用事件路径区分菜单内外的操作 =====
const more=$('bookMore'),trigger=more.querySelector('summary');
function closeMore(){
 more.open=false;
 trigger.focus({preventScroll:true});
}
more.addEventListener('click',e=>{if(e.target.closest('button'))closeMore()},{signal});
for(const type of ['click','focusin']){
 document.addEventListener(type,e=>{
  if(more.open&&!e.composedPath().includes(more))more.open=false;
 },{capture:true,signal});
}
more.addEventListener('keydown',e=>{
 if(e.key==='Escape'&&more.open){e.preventDefault();closeMore();return}
 if(!['ArrowDown','ArrowUp'].includes(e.key))return;
 const items=[...more.querySelectorAll('button:enabled')];
 e.preventDefault();more.open=true;
 const i=items.indexOf(root.activeElement);
 items[e.key==='ArrowDown'?(i+1)%items.length:(i<=0?items.length-1:i-1)].focus();
},{signal});
async function handleClick(e){
 if(!allowed()||writing)return;
 const b=e.target.closest('button');if(!b||b.disabled)return;
 const x=get(),act=b.dataset.act;
 if(b.dataset.id){readRow(b.dataset.id);return}
 if(b.dataset.tab){
  tab=b.dataset.tab;sel='';render();
  $('tabs').querySelector('[aria-pressed=true]').focus({preventScroll:true});return
 }
 try{
  switch(act){
   case 'return':book.hidden=true;window.scrollTo(0,0);doc('rvTools')?.querySelector('summary')?.focus({preventScroll:true});break;
   case 'inbox':if(book.hidden||curType!=='review')setScreen('review');inbox();break;
   case 'ignore':case 'accept':case 'merge':case 'auto':case 'scan':await audit(act,b);break;
   case 'example':readRow(example.id);break;
   case 'toggleExample':toggleExample();break;
   case 'about':about();break;
   case 'back':goBack();break;
   case 'data':dataDialog();break;
   case 'export':backup();modal.close();notify('已请求下载备份');break;
   case 'import':$('file').click();break;
   case 'undo':await undo();if(modal.open)inbox();break;
   case 'clear':tab='all';project='';$('q').value='';render();break;
   case 'close':modal.close();break;
   case 'checks':checklist();break;
   case 'copyAll':copy({rule:$('panel').querySelector('textarea').value});break;
   case 'copy':copy(x);break;
   case 'new':issueForm(null);break;
   case 'edit':issueForm(x);break;
   case 'pass':case 'apply':case 'fail':eventForm(x,act);break;
   case 'archive':
    await change(x,item=>item.archived=!x.archived,x.archived?'已恢复跟踪':'已归档，可在归档页恢复');
    if(!x.archived){tab='all';render()}if(small.matches)goBack();break;
  }
 }catch(err){
  if(!signal.aborted){if(modal.open)$('error').textContent=err.message;else notify(err.message)}
 }
}
for(const view of [pulse,root]){
 view.addEventListener('click',handleClick,{signal});
 view.addEventListener('click',navigate,{signal});
}
$('q').oninput=()=>{sel='';render()};
$('scope').onchange=e=>{project=e.target.value;sel='';render()};
root.addEventListener('keydown',e=>{
 e.stopPropagation();
 if(modal.open)return;
 if(e.key==='/'&&!e.metaKey&&!e.ctrlKey&&!e.altKey&&root.activeElement!==$('q')){
  e.preventDefault();if(more.open)more.open=false;if(book.classList.contains('reading'))goBack();$('q').focus();
 }
 if(e.key==='Escape'&&book.classList.contains('reading'))goBack();
},{signal});
small.addEventListener('change',()=>book.classList.remove('reading'),{signal});
// ===== 保留工作台原有主导航，复盘内切换子页 =====
let collapsed=true,picked='',currentWeek='';
const stamp=d=>new Date(d+'T00:00:00Z');
const offsetDay=(d,i)=>new Date(+stamp(d)+i*86400000).toISOString().slice(0,10);
const monday=d=>offsetDay(d,-((stamp(d).getUTCDay()+6)%7));
const shortDay=d=>d.slice(5).replace('-','.');
const monthDay=d=>Number(d.slice(5,7))+' 月 '+Number(d.slice(-2))+' 日';
const sortedEvents=()=>rows.flatMap(item=>{
 let prior=0;
 return item.events.map(([kind,d,note],i)=>({item,kind,d,note,i,again:kind==='fail'&&++prior>1}));
}).sort((a,b)=>b.d.localeCompare(a.d)||b.i-a.i);
function setScreen(name,filter='all',target=''){
 book.classList.remove('reading');
 book.hidden=name!=='review';
 setType(name);
 if(name==='review'){
  $('q').value='';project='';tab=filter;sel=target;render();
  if(target&&small.matches){scrollYList=0;book.classList.add('reading')}
  window.scrollTo(0,0);
 }else updateHome();
}
function openWeek(){
 collapsed=false;currentWeek=monday(day());picked='';setScreen('ledger');
 requestAnimationFrame(()=>{
  if(signal.aborted||home.hidden)return;
  const week=$('week');
  week.style.scrollMarginTop=(doc('typeBar').offsetHeight+16)+'px';
  week.scrollIntoView({block:'start'});
 });
}
function updateHome(){
 const weekly=wbCollab.on('weekly'),writable=wbCollab.on('rework');
 home.classList.toggle('weekly-only',!writable);
 home.classList.toggle('joined',wbCollab.hub());
 $('pulse').hidden=!writable;
 $('week').hidden=!weekly||(writable&&collapsed);
 root.querySelector('[data-act="weekly"]').hidden=!weekly;
 if(!writable){if(weekly)renderWeek();return}
 const open=rows.filter(x=>!x.archived),pending=open.filter(need).sort((a,b)=>streak(a)-streak(b)||date(b).localeCompare(date(a)));
 const repeats=open.filter(x=>fails(x)>1).length;
 $('candidateLink').textContent=$('inbox').textContent='待确认 '+candidates.length;
 $('inbox').title='查看纠正候选与本机扫描设置';
 $('verifyLink').textContent='待复查 '+pending.length;
 $('repeatLink').textContent='重复出现 '+repeats;
 $('fold').innerHTML=(collapsed?'展开':'收起')+ic('down');
 $('fold').setAttribute('aria-expanded',!collapsed);$('fold').setAttribute('aria-label',collapsed?'展开复查项':'收起复查项');
 $('pending').hidden=collapsed;
 $('pending').innerHTML=pending.slice(0,(wbCollab.pkg()?.preview.rework??3)).map(x=>{
  const n=streak(x);
  return '<button class="workline" data-open="'+x.id+'"><span class="textblock"><span class="flex"><strong>'+esc(x.title)+'</strong><span class="topic">'+esc(x.project)+'</span></span><span class="teaser">'+esc(x.rule)+'</span></span>'+
   '<span class="progress"><span class="progress-label">连续通过 <b>'+n+'/3</b></span>'+[1,2,3].map(k=>'<span class="tick '+(k<=n?'on':'')+'"></span>').join('')+'</span><span class="cta">查看记录</span></button>';
 }).join('')+(pending.length>(wbCollab.pkg()?.preview.rework??3)?'<button class="textlink" style="margin-bottom:15px" data-act="verify">查看全部 '+pending.length+' 项</button>':'')||'<div class="blankline">暂时没有待复查的规则。可以在复盘页查看全部检查项。</div>';
 if(weekly)renderWeek();
}
function weekSlice(){
 const all=sortedEvents();
 if(!currentWeek)currentWeek=monday(day());
 const from=currentWeek,to=offsetDay(from,6);
 return {all,from,to,pool:all.filter(e=>e.d>=from&&e.d<=to)};
}
function renderWeek(){
 const {all,from,to,pool}=weekSlice();
 $('weekRange').textContent=from.slice(0,4)+' / '+shortDay(from)+' – '+(to.slice(0,4)===from.slice(0,4)?'':to.slice(0,4)+' / ')+shortDay(to);
 $('earlier').disabled=!all.some(e=>e.d<from);
 $('later').disabled=from>=monday(day());
 const days=Array.from({length:7},(_,i)=>{
  const d=offsetDay(from,i),ev=pool.filter(e=>e.d===d);
  return {d,bad:ev.filter(e=>e.kind==='fail').length,good:ev.filter(e=>e.kind==='pass').length};
 });
 const peak=Math.max(2,...days.map(v=>v.bad+v.good));
 const metrics=[['返工次数',pool.filter(e=>e.kind==='fail').length],['重复问题',new Set(pool.filter(e=>e.again).map(e=>e.item.id)).size],['复查通过',pool.filter(e=>e.kind==='pass').length]];
 $('totals').innerHTML=metrics.map(([label,n])=>'<div class="metric"><span>'+label+'</span><b>'+n+'</b></div>').join('');
 $('bars').innerHTML=days.map(({d,bad,good},i)=>{
  const tag=monthDay(d)+' · '+bad+' 次返工，'+good+' 次复查通过';
  return '<button aria-pressed="'+(picked===d)+'" title="'+tag+'" aria-label="'+tag+'" data-day="'+d+'" class="day '+(picked===d?'picked':'')+'" '+(d>day()?'disabled':'')+'><b>'+(bad+good||'')+'</b>'+
  '<span class="barstack"><i style="height:'+60*bad/peak+'px"></i><i style="height:'+60*good/peak+'px"></i></span><span class="weekday">周'+'一二三四五六日'[i]+'</span></button>';
 }).join('');
 const events=picked?pool.filter(e=>e.d===picked):pool;
 $('logHead').innerHTML='<h3>'+(picked?monthDay(picked):'当周')+'记录</h3>'+(picked?button('weekAll','查看整周','','textlink'):wbCollab.on('rework')?button('report','复盘摘要','copy','textlink'):'');
 $('weekItems').innerHTML=events.map(e=>{
  const type=e.again?'再次返工':{rule:'落实规则',edit:'修改规则',fail:'首次返工',pass:'复查通过'}[e.kind];
  const attrs=wbCollab.on('rework')?'data-open="'+e.item.id+'" title="'+esc(e.note)+'"':'disabled';
  return '<button class="logline" '+attrs+'><time>'+shortDay(e.d)+'</time><span class="eventType '+(e.kind==='pass'?'ok':e.again?'missed':'')+'">'+type+'</span><b class="cut">'+esc(e.item.title)+'</b><span class="cut projectName">'+esc(e.item.project)+'</span></button>';
 }).join('')||'<p style="color:var(--muted);margin-top:16px">这段时间没有登记事件。</p>';
 $('weekItems').scrollTop=0;
}
function report(){
 const {from,to,pool}=weekSlice();
 const lines=['AI 返工复盘 · '+from+' 至 '+to,'',...Array.from($('totals').children,x=>x.firstElementChild.textContent+' '+x.lastElementChild.textContent),''];
 const issues=new Set(pool.map(e=>e.item));
 for(const item of issues){
  const events=pool.filter(e=>e.item===item);
  lines.push('【'+item.project+'】'+item.title,events.slice().reverse().map(e=>shortDay(e.d)+' '+(e.again?'再次返工':{rule:'落实规则',edit:'修改检查项',fail:'首次返工',pass:'复查通过'}[e.kind])).join('，'));
  if(!item.archived)lines.push('下次检查：'+item.rule);
  lines.push('');
 }
 if(!issues.size)lines.push('本周没有登记记录。');
 openDialog('复盘摘要','<p>按所选自然周汇总，保留当时的事件和当前检查项。不会带出纠正原话或自动发送。</p>'+area('recap','可编辑摘要',lines.join('\n'),99000,true,11)+'<div class="actions">'+button('close','关闭','','btn')+button('copyAll','复制摘要','copy','primary')+'</div>');
}
$('earlier').innerHTML=$('later').innerHTML=ic('down');
function navigate(e){
 if(!allowed()||writing)return;
 const b=e.target.closest('button');if(!b||b.disabled)return;
 if(b.dataset.open&&wbCollab.on('rework')){
  const item=rows.find(x=>x.id===b.dataset.open);
  if(item)setScreen('review',item.archived?'archive':b.classList.contains('workline')?'verify':'all',item.id);
  return
 }
 if(b.dataset.day){picked=picked===b.dataset.day?'':b.dataset.day;renderWeek();return}
 switch(b.dataset.act){
  case 'review':case 'repeat':case 'verify':setScreen('review',b.dataset.act==='review'?'all':b.dataset.act);break;
  case 'fold':collapsed=!collapsed;updateHome();break;
  case 'weekly':openWeek();break;
  case 'prev':case 'next':currentWeek=offsetDay(currentWeek,b.dataset.act==='prev'?-7:7);picked='';renderWeek();break;
  case 'today':currentWeek=monday(day());picked='';renderWeek();break;
  case 'weekAll':picked='';renderWeek();break;
  case 'report':setScreen('review');report();break;
 }
}
return {refresh,dispose,revision:()=>revision};
}
