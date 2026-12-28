/*
 * [INPUT]: 工作流顶栏与匿名标识比较模块、内存时钟和模拟的只读摘要。
 * [OUTPUT]: 验证首次读取、关闭来源、跨次已读、自动检查和访客隔离。
 * [POS]: 不访问真实数据源，不写入用户浏览器。
 * [PROTOCOL]: Update this header on change, then check AGENTS.md
 */
import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";

const js=["56-flow-tracker.js","56-workflows.js"].map(file=>
  fs.readFileSync(new URL("../../web/js/"+file,import.meta.url),"utf8")).join("\n");
const tick=5*60000,summary=(ids,issues={})=>({groups:{codex:ids},issues,gaps:[]});
const storage=new Map(),button={addEventListener(){},removeAttribute(){},setAttribute(){},toggleAttribute(){}};
let report=summary(["a"]),now=tick,calls=0,timer,pending=null;
const sandbox={
  SERVED:true,guest:false,hasAuth:()=>true,location:{hash:""},AbortController,
  $:()=>button,Date:{now:()=>now},document:{hidden:false,addEventListener(){}},
  window:{addEventListener(){}},setInterval:fn=>{timer=fn;},
  localStorage:{getItem:key=>storage.get(key),setItem:(key,val)=>storage.set(key,val)},
  fetch:async (path,opts)=>{
    assert.equal(path,"/api/workflows/changes");
    assert.equal(opts.cache,"no-store");
    calls++;
    return pending||{ok:true,json:async()=>report};
  }
};
const {flowDelta,wbFlows}=vm.runInNewContext(js+"\n;({flowDelta,wbFlows})",sandbox);
const seed=flowDelta({},summary(["a"]));
assert.equal(seed.total,0);
const next=flowDelta(seed.seen,summary(["a","b","c"],{b:"error"}));
assert.equal(next.total,2);
assert.deepEqual([...next.fresh],["b","c"]);
const read=flowDelta(next.seen,summary(["b","c"]),["b"]);
assert.deepEqual([...read.fresh],["c"]);
const hidden=flowDelta(read.seen,{groups:{},issues:{},gaps:["codex"]});
assert.equal(hidden.total,0);
assert.equal(flowDelta(hidden.seen,summary(["a","b"])).total,0);
assert.equal(flowDelta(flowDelta({},summary([])).seen,summary(["a"])).total,1);

const flush=()=>new Promise(resolve=>setImmediate(resolve));
wbFlows.configure({enabled:true,configured:true});
wbFlows.boot();
await flush();
assert.equal(button.textContent,"工作流");
assert.equal(calls,1);
report=summary(["a","b"]);
now+=tick-1;
await timer();
assert.equal(calls,1);
now++;
await timer();
assert.equal(button.title,"新发现 1");
sandbox.document.hidden=true;
now+=tick;
await timer();
assert.equal(calls,2);
sandbox.document.hidden=false;
let finish;
pending=new Promise(resolve=>{finish=resolve;});
const active=timer();
sandbox.guest=true;
wbFlows.refreshAccess();
finish({ok:true,json:async()=>report});
await active;
assert.equal(button.hidden,true);
assert.equal(button.textContent,"工作流");
now+=tick;
await timer();
assert.equal(calls,3);
assert.equal(JSON.parse(storage.get("wb-flow:seen:1")).codex.length,1);
console.log("工作流发现、去重、已读、计时和访客隔离通过");
