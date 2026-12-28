"""
[INPUT]: 按插件声明读取本机主会话。宿主固定来源目录与敏感片段过滤规则。
[OUTPUT]: collect 返回短纠正候选、文件进度和分来源计数。
[POS]: 返工记录的只读采集层。排除提示词、附件、工具输出与敏感片段。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import unicodedata
from pathlib import Path

DAYS = 30
SOURCE = {
    "Codex": (".codex/sessions", "*/*/*/*.jsonl"),
    "Claude Code": (".claude/projects", "*/*.jsonl"),
}
CORRECTION = re.compile(
    r"(?:不对(?:吧|啊|呀|呢|了|$|[，。！？\s])|"
    r"怎么又|为什么又|怎么还[是没]|还是不(?:行|对)|又没(?:有|按|做|选|加|改)|"
    r"之前(?:就)?说过|我(?:已经|之前|不是|刚才).{0,10}说(?:过|了)|说了[几很]次|"
    r"没(?:有)?按(?:照)?我|我没(?:有)?让你|没做过|没改[啊吗吧]|根本没|"
    r"不是让你|不是这个|我说的是|说的是.{1,18}不是|"
    r"you (?:missed|forgot|got .* wrong)|that.s (?:wrong|not what i))", re.I)
RISK = re.compile(
    r"https?[:/]|www\.|@|(?:/Users|/home|~/)|[A-Za-z]:\\|"
    r"密钥|私钥|密码|口令|凭据|令牌|验证码|手机号|银行卡|身份证|微信号|订单号|"
    r"token|cookie|authorization|bearer|secret|password|api[-_ ]?key|"
    r"\d{7}|[a-z0-9_+/=-]{22}|(?:sk|ghp|ntn|tvly|tvly-dev|tavily)[_-]|"
    r"<[^>]+>|[{}]|三方指令|AGENTS\.md|SKILL\.md|\x60|^#|^/", re.I)


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()[:32]


def compact(text):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", text).casefold())


def user_text(provider, obj):
    if provider == "Codex":
        if obj.get("type") != "response_item":
            return ""
        msg = obj.get("payload") or {}
        if msg.get("type") != "message":
            return ""
        kind = "input_text"
    else:
        if obj.get("type") != "user" or any(obj.get(k) for k in
                ("isMeta", "isSidechain", "isCompactSummary", "toolUseResult", "isVisibleInTranscriptOnly")):
            return ""
        msg = obj.get("message") or {}
        kind = "text"
    if msg.get("role") != "user":
        return ""
    content = msg.get("content")
    if isinstance(content, str):
        return content.strip()
    if not isinstance(content, list) or any(
            not isinstance(p, dict) or p.get("type") not in (kind, "image", "input_image") for p in content):
        return ""
    return "\n".join(p["text"] for p in content if p.get("type") == kind).strip()


def candidate(provider, obj, since, now, phrases):
    text = user_text(provider, obj)
    if not text or len(text) > 240 or RISK.search(text) or not (CORRECTION.search(text) or any(p in text for p in phrases)):
        return None
    stamp = dt.datetime.fromisoformat(obj["timestamp"].replace("Z", "+00:00")).astimezone()
    if not since <= stamp <= now:
        return None
    day = stamp.date().isoformat()
    excerpt = " ".join(text.split())
    return {"id": digest(day + compact(excerpt)), "date": day, "source": provider, "text": excerpt}


def already_logged(item, quotes):
    text = compact(item["text"])
    return any(text == q or (min(len(text), len(q)) >= 8 and (q in text or text in q))
               for q in quotes.get(item["date"], ()))


def quote_index(rows):
    quotes = {}
    for row in rows:
        for event in row["events"]:
            if event[0] == "fail" and len(event) == 4 and event[3]:
                quotes.setdefault(event[1], set()).add(compact(event[3]))
    return quotes


def collect(cursors, home=None, *, package, cancel):
    home = home or Path.home()
    now = dt.datetime.now().astimezone()
    since = now - dt.timedelta(days=DAYS)
    result, progress, stats = {}, {}, {}
    for provider in package["sources"]:
        if cancel.is_set():
            return
        directory, pattern = SOURCE[provider]
        base = home / directory
        if base.is_symlink() or not base.resolve().is_relative_to(home.resolve()):
            stats[provider] = {"files": 0, "read": 0, "errors": 0, "available": False}
            continue
        counts = stats[provider] = {"files": 0, "read": 0, "errors": 0, "available": base.is_dir()}
        if not counts["available"]:
            continue
        for path in base.glob(pattern):
            if cancel.is_set():
                return
            try:
                if path.is_symlink() or not path.resolve().is_relative_to(base.resolve()) or not path.is_file():
                    continue
                st = path.stat()
                if st.st_mtime < since.timestamp():
                    continue
                counts["files"] += 1
                key = digest(str(path.relative_to(home)))
                prev = cursors.get(key, {})
                start = prev.get("offset", 0) if prev.get("ino") == st.st_ino else 0
                if start > st.st_size or (start == st.st_size and prev.get("mtime") != st.st_mtime_ns):
                    start = 0
                if start == st.st_size:
                    progress[key] = prev
                    continue
                counts["read"] += 1
                with path.open("rb") as stream:
                    stream.seek(start)
                    while stream.tell() < st.st_size:
                        if cancel.is_set():
                            return
                        line = stream.readline(65537)
                        oversized = len(line) > 65536
                        while line and not line.endswith(b"\n"):
                            if cancel.is_set():
                                return
                            line = stream.readline(65537)
                        if not line:
                            break  # 写入中的最后一行留到下次再读
                        start = stream.tell()
                        if oversized or b'"user"' not in line:
                            continue
                        try:
                            item = candidate(provider, json.loads(line), since, now, package["phrases"])
                        except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
                            continue
                        if item:
                            result.setdefault(item["id"], item)
                progress[key] = {"ino": st.st_ino, "offset": start, "mtime": st.st_mtime_ns}
            except OSError:
                counts["errors"] += 1
    return list(result.values()), progress, {"at": now.isoformat(timespec="seconds"), "sources": stats}
