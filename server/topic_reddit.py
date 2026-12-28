"""
[INPUT]: 主机校验的公开搜索词与本机 Ego Lite。
[OUTPUT]: 返回 Reddit 公开帖子的短链接、原标题、板块和可核验的发布时间。
[POS]: 独立采集器。仅操作专用临时标签。由 topic_search 决定何时运行。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import uuid
from pathlib import Path
from urllib.parse import urlencode, urlsplit

VERSION = "1.0.0"
# 只读搜索页可见条目。搜索词仅经 URL 编码传入，页面文本永不作为脚本执行。
_READ = r"""
const task=await createTaskSpace(name),page=task.page('p1');
await page.goto(target,{waitUntil:'domcontentloaded',timeout:20000});
if(new URL(await page.url()).hostname!=='www.reddit.com')throw Error('SITE');
await page.waitForFunction(()=>document.querySelector('a[data-testid="post-title-text"],a[data-testid="post-title"]')||
 /no results|没有找到结果/i.test(document.body.innerText),undefined,{timeout:9000});
const rows=await page.evaluate(()=>{
 const byId=new Map();
 for(const a of document.querySelectorAll('a[data-testid="post-title-text"],a[data-testid="post-title"]')){
  const path=new URL(a.href).pathname;
  const id=path.match(/^\/r\/\w+\/comments\/([a-z0-9]+)\//i)?.[1];
  if(!id||a.closest('[promoted],shreddit-ad-post'))continue;
  const title=a.getAttribute('aria-label')||a.innerText.split('\n')[0];
  const row=byId.get(id)||{link:a.href,title};
  const time=a.parentElement.querySelector('time')?.dateTime;
  if(time)row.date=time;
  byId.set(id,row);
 }
 return [...byId.values()].slice(0,15);
});
console.log('WBROWS:'+JSON.stringify(rows));
"""
_CLOSE = """
const cur=(await listTaskSpaces()).find(t=>t.name===name);
if(cur?.ownership==='agent'){
 const task=await useTaskSpace(name);
 await task.finish({keep:[]});
}
"""


def parse(entries):
    rows = {}
    for entry in entries:
        u = urlsplit(entry.get("link", ""))
        m = re.match(r"^/r/(\w{2,30})/comments/([a-z0-9]+)/", u.path, re.I)
        title = " ".join((entry.get("title") or "").split())[:300]
        if not m or not title or u.netloc != "www.reddit.com" or u.scheme != "https":
            continue
        sub, key = m.groups()
        try:
            date = dt.datetime.fromisoformat(entry.get("date", "").replace("Z", "+00:00")).isoformat()
        except ValueError:
            date = ""
        rows[key] = dict(source="reddit", key="reddit:"+key, title=title, body="",
                         sourceName="r/"+sub, published=date, link="https://www.reddit.com"+u.path)
    return list(rows.values())


def fetch(query):
    exe = os.getenv("WB_EGO_BROWSER") or shutil.which("ego-browser") or str(Path.home()/".local/bin/ego-browser")
    name = "选题库公开搜索 "+uuid.uuid4().hex[:12]
    url = "https://www.reddit.com/search/?"+urlencode({"q":'"'+query.strip('"')+'"', "sort":"new", "type":"posts"})
    prefix = "const name="+json.dumps(name)+";\n"
    def run(script, timeout):
        return subprocess.run([exe, "nodejs"], input=prefix+script, text=True, capture_output=True,
                              timeout=timeout, check=True)
    try:
        result = run("const target="+json.dumps(url)+";\n"+_READ, 42)
        # Ego Lite 不同版本的控制台输出通道不同，只读取有标记的数据行。
        lines = result.stdout.splitlines()+result.stderr.splitlines()
        payload = next((s[7:] for s in lines if s.startswith("WBROWS:")), "")
        return parse(json.loads(payload))
    finally:
        try:
            run(_CLOSE, 12)
        except (OSError, subprocess.SubprocessError):
            pass
