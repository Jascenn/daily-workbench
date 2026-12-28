"""
[INPUT]: 已启用的账号作品、个人实践、兴趣、排除域名、资讯与选题雷达快照。按需只读本人 X 原帖的公开回复。
[OUTPUT]: 为选题插件返回旧文、问题和趋势建议，附出处与写作角度。
[POS]: 只读本机选题。公开对话仅在内存短暂复用。收录由写作页确认。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
import datetime as dt
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

from server import standard_collectors as packages, topic_store, topic_plugin
from server.collector_views import LABELS
from server.runtime import cfg
from scripts.sync.social.common import parse_date, run_json, xreach_ready

ROOT = Path(__file__).resolve().parents[1]
TZ = dt.timezone(dt.timedelta(hours=8))
# 用明确产品名和具体主题找交集。AI、工具等泛词不能单独触发。
NAMES = ("Claude Code", "OpenClaw", "ChatGPT", "Claude", "Codex", "Gemini", "Notion",
         "Cloudflare", "Vercel", "Obsidian", "Antigravity", "Supabase", "Raycast",
         "GitHub", "iPhone", "iOS", "macOS", "MacBook", "Mac", "Chrome", "Bitwarden",
         "Cursor", "Docker", "n8n", "MCP", "Figma", "Telegram", "DeepSeek", "Windows",
         "小红书", "公众号", "知识星球", "浏览器扩展", "独立开发", "支付回调", "选题库", "远程开发", "微信")
ENTITY = re.compile(r"(?<![a-z0-9])("+"|".join(map(re.escape, NAMES))+r")(?![a-z0-9])", re.I)
QUESTION = re.compile(r"[?？]|怎么|怎样|如何|为什么|哪个|哪种|哪里|哪儿|能否|是否|求教|请问|能不能|有没有|吗[。！\s]*$|咋[用做弄办]|卡在|报错|失败|用不了|找不到")
_cache = {}
_lock = threading.Lock()


def clean(value, n=240):
    return re.sub(r"\s+", " ", value).strip()[:n] if isinstance(value, str) else ""


def url(value):
    try:
        u = urlsplit(clean(value, 2048))
        if u.scheme in {"https", "http"} and u.hostname and not u.username and not u.password:
            return u.geturl()
    except ValueError:
        pass
    return ""


def snapshot(key, file, missing):
    try:
        data = json.loads(Path(cfg(key, ROOT / file)).read_text(encoding="utf8"))
        if isinstance(data, dict):
            return data
    except (ValueError, OSError):
        pass
    missing.append(key)
    return {}


def rows(values):
    return [x for x in values if isinstance(x, dict)] if isinstance(values, list) else []


def date(value):
    d = parse_date(value)
    if d:
        return (d if d.tzinfo else d.replace(tzinfo=TZ)).astimezone(TZ).isoformat(timespec="seconds")
    return ""


def subjects(value, pattern=ENTITY):
    return {k.casefold() for k in pattern.findall(re.sub(r"https?://\S+", "", value))}


def platform_enabled(row, flags):
    key = row.get("collector")
    if key:
        return flags.get(key, False)
    return all(flags.get(k, False) for k, label in LABELS.items() if row.get("platform") == label)


def collector_flags():
    return {item["id"]: item["enabled"] for item in packages.inventory()}


def owned(posts, flags):
    seen = set()
    for p in posts:
        platform = p.get("platform")
        if platform not in ("X", "小红书", "公众号", "知识星球") or not platform_enabled(p, flags):
            continue
        if platform == "知识星球" and p.get("authorMine") is not True:
            continue
        if platform == "公众号" and p.get("contentState") != "published":
            continue
        title = clean(p.get("title"), 165)
        key = clean(p.get("id")) or url(p.get("url")) or title
        if not title or (platform, key) in seen:
            continue
        seen.add((platform, key))
        count = p["metrics"].get("comments") if isinstance(p.get("metrics"), dict) else None
        yield dict(key=platform+"|"+key, title=title, sourceName=platform, link=url(p.get("url")),
                   published=date(p.get("publishedAt")), excerpt=clean(p.get("excerpt"), 420),
                   comments=count if type(count) is int and count > 0 else 0)


def reference(row):
    return dict(name=row["title"], label=row["sourceName"], url=row["link"])


def followup(row):
    title = row["title"]
    subject = re.split(r"[。！？\n]| https?://", title)[0].strip(" …，,：:").replace("「","").replace("」","")
    if len(subject) > 24:
        subject = re.split(r"[，,：:]", subject)[0] if re.search(r"^.{8,24}?[，,：:]", subject) else subject
    short = subject if len(subject) <= 26 else subject[:24].rstrip(" ，,")+"…"
    numbers = re.search(r"(\d+)\s*个(插件|扩展|软件|工具)",title)
    product = ENTITY.search(title)
    if numbers:
        headline = (product[0]+" 的 " if product else "")+numbers[1]+" 个"+numbers[2]+"，我真正常用的有几个？"
        angle = "对照使用记录，把装过、打开过、每周都用分开统计。挑一个最常用的展示实际步骤。"
    elif product and re.search("手机版|移动端",title):
        headline = "离开电脑，"+product[0]+" 手机版能独立完成哪些事？"
        angle = "挑一个平时要在电脑上完成的任务，记录手机上做完的步骤，以及第一次不得不切回电脑的位置。"
    elif re.search(r"怎么|为什么|如何|怎样|[？?]", title):
        headline = "再答一次「"+short+"」"
        angle = "先给出今天的答案，再用同一个场景复测。标明旧文里哪些判断仍然成立，哪些需要改。"
    elif re.search(r"安装|部署|教程|配置|搭建|迁移|接入|注册|指南", title):
        headline = "重走一遍「"+short+"」，哪一步变了？"
        angle = "从空环境复做一遍。保留旧步骤和现在的操作截图，把第一个分叉点写成读者能照做的修订。"
    elif re.search(r"用过|用了|工具|软件|插件|扩展|折腾|体验|推荐", title):
        headline = "「"+short+"」之后，我还在用什么？"
        angle = "翻一下最近的实际使用记录。选一个留下的用法和一个放弃的用法，写清楚各自解决了什么问题。"
    else:
        headline = "回看「"+short+"」，我还会这样选吗？"
        angle = "从原文挑出一个判断，找一件后来亲手做过的事验证它。最后写清适用条件和例外。"
    reason = "来自自己发布的内容"
    if row["comments"]:
        reason += "，快照记录了 "+str(row["comments"])+" 条评论。具体问题以原文为准"
    return dict(source="history", key=row["key"], title=headline, sourceName=row["sourceName"],
                published=row["published"], link=row["link"], body=row["excerpt"] or title,
                original=title, reason=reason, angle=angle, refs=[])


def trends(news, radar, posts, book, now, preferences=None):
    preferences = preferences or {}
    domains = preferences.get("domains", [])
    # 显式关注词优先，未填写时沿用启用规则。没有历史交集时不制造推荐。
    selected = preferences.get("terms") or [t for rule in book.get("rules", [])
                                           if rule.get("enabled") for t in rule.get("terms", [])]
    names = sorted(dict.fromkeys(selected[:160]), key=len, reverse=True) or NAMES
    pattern = re.compile(r"(?<![a-z0-9])("+"|".join(map(re.escape, names))+r")(?![a-z0-9])", re.I) if selected else ENTITY
    old = [p for p in posts if not p["title"].startswith("@")]
    hands = [dict(title=t["title"], sourceName="我的实践", link=url(t["url"]), topic=t["id"],
                  extra=t["quote"]+" "+t["angle"]+" "+t["note"])
             for t in book["items"] if t["src"] == 1 and t["state"] != 5]
    indexed = [(p, subjects(p["title"]+" "+p.get("extra",""), pattern)) for p in hands + old]
    found = {}
    for n in radar + news:
        when = date(n.get("at") or n.get("published"))
        title, link = clean(n.get("title"), 160), url(n.get("link") or n.get("url"))
        if not when or not title or not link or not (now-dt.timedelta(days=7) <= dt.datetime.fromisoformat(when) <= now):
            continue
        host = (urlsplit(link).hostname or "").rstrip(".")
        if any(host == d or host.endswith("."+d) for d in domains):
            continue
        # 同用一类设备不足以证明同一个问题值得续写。
        terms = subjects(title, pattern)
        if not selected:
            terms -= {"ios","mac","iphone","macos","windows","macbook","微信"}
        if not terms:
            continue
        matches = [(p, keys & terms) for p, keys in indexed if keys & terms and p["link"] != link
                   and p["title"].casefold() != title.casefold()]
        if not matches:
            continue
        prior, common = max(matches, key=lambda pair: (bool(pair[0].get("topic")), len(pair[1])))
        name = next(v for v in names if v.casefold() in common)
        topic = prior.get("topic")
        reason = "这条资讯和"+("你的实践" if topic else "你在"+prior["sourceName"]+"发布的内容")+"都提到了 "+name
        angle = "回到「"+prior["title"][:42]+"」的场景。先核对消息，再对比步骤和结果，写清谁需要调整。"
        if selected:
            headline = name+" 有了新变化，之前的经验还适用吗？"
        elif "图床" in prior["title"]:
            headline = name+" 里的图片换台设备还能打开吗？"
            angle = "回看上次的图床配置。用同一张图分别测试本地预览、跨设备同步和对外分享，标出哪一步仍依赖外部服务。"
        elif "手机版" in title:
            headline = name+" 手机版，免费账号实际能做到哪一步？"
            angle = "对照原帖里提到的功能，用同一个任务比较手机和桌面端。记下版本、账号条件以及需要付费或切回电脑的步骤。"
        elif re.search("故障|失败|排障|出错|白耗",title):
            headline = "用 "+name+" 解决问题，什么时候该停下来自己查？"
        elif re.search("发布|上线|更新|升级|新版",title):
            headline = name+" 更新了，原来的操作能省掉哪一步？"
        else:
            headline = "再试一次 "+name+"，以前的用法还值得保留吗？"
        value = dict(source="trend", key=link, sourceName=clean(n.get("sourceName") or n.get("source"), 56) or "资讯",
                     published=when, title=headline, original=title, link=link, body=clean(n.get("summary"), 380) or title,
                     reason=reason, refs=[reference(prior)], related=topic,
                     angle=angle)
        score = (bool(topic), len(common), when)
        if name not in found or score > found[name][0]:
            found[name] = (score, value)
    return [v for _, v in sorted(found.values(), reverse=True, key=lambda x:x[0])[:12]]


def questions(thread, parent, ident, handle):
    # 返回值没有父回复编号。只保留同一对话内明确提及本人、由其他账号发表的问题。
    if not isinstance(thread, list):
        return None
    def author(r):
        u = r.get("user")
        return clean(u.get("screenName"), 40).casefold() if isinstance(u, dict) else ""
    thread = rows(thread)
    if not any(str(r.get("id")) == ident and author(r) == handle.casefold()
               and not r.get("isReply") and not r.get("isRetweet") for r in thread):
        return None
    result = []
    for r in thread:
        rid, user = str(r.get("id")), author(r)
        if not (r.get("isReply") and str(r.get("conversationId")) == ident and rid.isdigit()
                and user and user != handle.casefold() and not r.get("isRetweet")):
            continue
        text = clean(r.get("text"), 620)
        if not re.match("@"+re.escape(handle)+r"(?:\s|$)", text, re.I):
            continue
        text = re.sub(r"^(?:@\w+\s+)+", "", text).strip()
        if not QUESTION.search(text):
            continue
        result.append(dict(source="question", key=rid, title=text[:86], original=parent["title"],
                           published=date(r.get("createdAt")), sourceName="X 公开回复", link="https://x.com/i/status/"+rid,
                           body=text, reason="读者在你的原帖下提出了具体问题或使用障碍", refs=[reference(parent)],
                           angle="先用一句话直接回答，再按原帖的条件复现。给出可执行的步骤、判断结果的方法和适用范围。"))
    return result


def replies(posts, fetch):
    from plugins.x.collector import xreach_command
    HANDLE = packages.x_account()
    if not HANDLE:
        return [], dict(eligible=0, read=0, failed=0)
    pattern = re.compile(r"https://x\.com/"+re.escape(HANDLE)+r"/status/(\d{8,22})",re.I)
    work = {}
    for p in posts:
        m = pattern.fullmatch(p["link"])
        if p["sourceName"] == "X" and p["comments"] and m:
            work[m[1]] = p
        if len(work) == 6:
            break
    info = dict(eligible=len(work), read=0, failed=0)
    if not work:
        return [], info
    if fetch:
        if not xreach_ready():
            raise ValueError("X 采集器尚未登录，可先粘贴评论。")
        if not _lock.acquire(blocking=False):
            raise ValueError("本机正在读取 X 回复，请稍后刷新推荐。")
        try:
            def read(ident):
                cmd = xreach_command("thread", ident)
                return ident, questions(run_json(cmd, timeout=18), work[ident], ident, HANDLE)
            needed = [k for k in work if time.monotonic()-_cache.get((HANDLE, k), (-1000,))[0] >= 300]
            with ThreadPoolExecutor(max_workers=2) as pool:
                for k, result in pool.map(read, needed):
                    if result is None:
                        info["failed"] += 1
                    else:
                        _cache[HANDLE, k] = (time.monotonic(),result)
            for k in list(_cache):
                if k[0] != HANDLE or k[1] not in work:
                    _cache.pop(k, None)
        finally:
            _lock.release()
    result = []
    for k in work:
        stamp, entries = _cache.get((HANDLE, k), (-10000, []))
        if time.monotonic()-stamp < 3600:
            result.extend(entries)
            info["read"] += 1
    return result, info


def discover(fetch=False):
    library = topic_store.library()
    flags = collector_flags()
    if fetch and not flags.get("x"):
        raise topic_store.Disabled("请先启用 X 采集器。")
    missing = []
    social = snapshot("SOCIAL", "social.json", missing)
    posts = sorted(owned(rows(social.get("posts")), flags),key=lambda p:p["published"],reverse=True)
    sections = snapshot("SECTIONS", "sections.json", missing)
    news = next((rows(s.get("items")) for s in rows(sections.get("sections")) if s.get("id")=="news"), [])
    radar = rows(snapshot("RADAR", "radar.json", missing).get("items"))
    feedback, info = replies(posts, fetch) if flags.get("x") else ([], dict(eligible=0, read=0, failed=0))
    if fetch and (not collector_flags().get("x") or not topic_plugin.status()["enabled"]):
        raise topic_store.Disabled("选题库或 X 采集已停用。")
    from server import plugin_guide
    pairs = trends(news+library["book"]["raw"], radar, posts, library["book"], dt.datetime.now(TZ), plugin_guide.profile())
    history = [followup(p) for p in posts if not p["title"].startswith("@")]
    return dict(rows=feedback+pairs+history, count=len(posts), missing=missing, replies=info)
