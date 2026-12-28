/*
 * [INPUT]: 已完整读取的来源、任务匿名标识和上次确认的标识。
 * [OUTPUT]: flowDelta 返回分来源基线、尚未看过的任务和去重后的提醒数。
 * [POS]: 工作台顶栏与独立页面共用。首次见到来源只建基线。缺失来源保留旧值。
 * [PROTOCOL]: Update this header on change, then check AGENTS.md
 */
function flowDelta(previous,watch,acknowledged=[]){
  const seen={...previous},fresh=[],confirmed=new Set(acknowledged);
  for(const [group,ids] of Object.entries(watch.groups)){
    const known=new Set(Array.isArray(seen[group])?seen[group]:ids);
    for(const id of ids){
      if(confirmed.has(id))known.add(id);
      else if(!known.has(id))fresh.push(id);
    }
    seen[group]=[...known];
  }
  const total=new Set([...fresh,...Object.keys(watch.issues)]).size;
  return {seen,fresh,total};
}
