/*
 * [INPUT]: 工作流快照、flowDelta、宿主发来的新任务标识和刷新信号。
 * [OUTPUT]: 需关注与新发现筛选、核查提示和已读操作。
 * [POS]: 随只读模板注入。仅确认当前可见的新任务。浏览中的数据变化由用户点选载入。
 * [PROTOCOL]: Update this header on change, then check AGENTS.md
 */
const scopes=['常用','需关注','停用与历史','全部流程','新发现']
const scopeOf=f=>['历史单次','停用'].includes(f.flag)?2:f.flag==='待核验'?1:0
const issueLabels={error:'执行异常',late:'计划过期',review:'待核验'}
const rank={error:1,late:2,review:3}
let fresh=new Set(),issueFilter=''
function inScope(f,i=state.scope){
 if(i===4)return fresh.has(f.watchId)
 if(i===1)return !!f.issue
 return i===3||f.scope===i
}
function scopeNav(){
 const order=fresh.size?[0,4,1,2,3]:[0,1,2,3]
 $('scope').innerHTML=order.map(i=>{
  const count=flows.filter(f=>inScope(f,i)).length
  return `<button class="flex ${state.scope===i?'current':''}" data-do="scope" data-key="${i}" ${pressed(state.scope===i)}>${scopes[i]}<span>${count}</span></button>`
 }).join('')
 const current=$('scope').querySelector('.current')
 if(current&&$('scope').scrollWidth>$('scope').clientWidth)$('scope').scrollLeft=current.offsetLeft-$('scope').offsetLeft-20
}
function subset(f){
 return inScope(f)&&(state.scope!==1||!issueFilter||f.issue===issueFilter)
}
function notices(){
 if(state.view!==0)return ''
 if(state.scope===4&&rows.length)return `<div class="runs-by"><span>新发现 ${rows.length} 条</span><button class="heart-filter" data-do="seen">将这 ${rows.length} 条标为已读</button></div>`
 if(state.scope!==1)return ''
 const all=flows.filter(f=>f.issue)
 if(!all.length)return ''
 return '<div class="runs-by" aria-label="按提醒类型筛选">'+['',...Object.keys(issueLabels)].map(k=>{
  const count=k?all.filter(f=>f.issue===k).length:all.length
  return count?`<button data-do="issue" data-key="${k}" ${pressed(issueFilter===k)}>${issueLabels[k]||'全部提醒'} ${count}</button>`:''
 }).join('')+'</div>'
}
function issueText(f){
 if(!f.issue)return ''
 return `<p class="flow-reason"><b class="${f.issue==='error'?'bad':'check'}">${issueLabels[f.issue]}</b>　${f.reason}</p>`
}
function indicator(f){
 if(f.issue)return status(issueLabels[f.issue])
 return status(f.scope?f.flag:f.result)
}
function watchMessage(freshIds,changed=false,offline=false){
 const ids=new Set(freshIds??fresh)
 const update=ids.size!==fresh.size||[...ids].some(id=>!fresh.has(id))
 fresh=ids
 const gaps=data.watch?.gaps.length||0
 const info=$('watchInfo')
 info.hidden=!(changed||offline||gaps)
 info.innerHTML=(offline||changed?`<button class="link" data-do="refresh">${offline?'检查失败，点此重试':'工作流有变化，点击刷新'}</button>`:'')+
  (gaps?`<button class="link" data-do="about">${gaps} 个来源读取不完整，查看来源</button>`:'')
 if(!update)return
 if(!fresh.size&&state.scope===4){resetFilters();state.modal=false;state.view=0}
 if(state.scope===4||!fresh.size)render(false)
 else scopeNav()
}
function syncNotices(ack=[]){
 if(!data.watch)return
 if(embedded){
  host(ack.length?'flow-seen':'flow-snapshot',ack.length?ack:data.watch)
 }else{
  const delta=flowDelta(read('seen:1',{}),data.watch,ack)
  if(!save('seen:1',delta.seen))toast('浏览器未保存新发现记录')
  watchMessage(delta.fresh)
 }
}
function noticeAction(action,k){
 if(action==='seen'){
  const ids=rows.map(f=>f.watchId).filter(id=>fresh.has(id))
  if(ids.length){syncNotices(ids);toast('已标记 '+ids.length+' 条，工作流保留在清单中')}
  return true
 }
 if(action!=='issue')return false
 issueFilter=k;state.focusLog=null;state.id=null;render()
 return true
}
if(embedded)window.addEventListener('message',e=>{
 if(e.source!==window.parent)return
 if(e.data?.action==='flow-notices')watchMessage(e.data.fresh,e.data.changed)
 if(e.data?.action==='flow-offline')watchMessage(fresh,false,true)
})
