"""
[INPUT]: 已鉴权的选题数据、旧版浏览器副本和本机工具的启用状态。
[OUTPUT]: 提供 SQLite 版本读写、旧数据合并和上一份选题快照。
[POS]: 复用插件库连接。拒绝覆盖并行编辑，不读写创作中心稿件。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
import datetime
import hashlib
import json
import re
from server import standard_collectors as packages

LIMIT = 32 * 1024 * 1024


class Conflict(Exception):
    pass


class Disabled(Exception):
    pass


def check(ok):
    if not ok:
        raise ValueError("选题数据格式不正确，已保留原记录。")


def encode(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def strings(x):
    return isinstance(x, list) and all(isinstance(i, str) for i in x)


def fields(d, names):
    return isinstance(d, dict) and all(isinstance(d.get(k), str) for k in names.split())


def date(value):
    try:
        datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError):
        check(False)


def rows(book, key):
    seen = set()
    check(isinstance(book.get(key), list))
    for row in book[key]:
        check(fields(row, "id") and row["id"] and row["id"] not in seen)
        seen.add(row["id"])
        yield row


def validate(book):
    check(isinstance(book, dict) and strings(book.get("marks")))
    for key in ("rules", "ignored", "raw"):
        book.setdefault(key, [])
    check(strings(book["ignored"]))
    for t in rows(book, "items"):
        check(fields(t, "title quote by url angle note draft at") and re.fullmatch(r"[\w-]+", t["id"], re.ASCII))
        check(all(type(t.get(k)) is int and 0 <= t[k] < 6 for k in ("src", "state")))
        date(t["at"])
        check(strings(t.get("extra")) and isinstance(t.get("refs"), list)
              and all(fields(r, "name label url") for r in t["refs"]))
        check(isinstance(t.get("forks"), list) and all(strings(x) and len(x) == 3 for x in t["forks"]))
        if t.get("pic"):
            check(isinstance(t["pic"], str) and re.fullmatch(r"data:image/(?:png|jpeg|webp);base64,[a-zA-Z0-9+/=]+", t["pic"]))
    for r in rows(book, "raw"):
        check(fields(r, "title link sourceName summary published"))
        date(r["published"])
    for g in rows(book, "rules"):
        check(fields(g, "name mode") and re.fullmatch(r"[\w-]{1,80}", g["id"], re.ASCII))
        check(0 < len(g["name"].strip()) <= 40 and type(g.get("enabled")) is bool and g["mode"] in ("exact", "any", "all"))
        check(strings(g.get("sources")) and 1 <= len(g["sources"]) <= 5
              and set(g["sources"]) <= {"rss", "wechat", "zsxq", "reddit", "youtube"})
        for k in ("terms", "exclude"):
            check(strings(g.get(k)) and len(g[k]) <= 80 and all(0 < len(x.strip()) <= 100 for x in g[k]))
        check(g["terms"])
    check(len(book["rules"]) <= 50)
    if len(encode(book).encode()) > LIMIT:
        raise ValueError("选题库超过 32 MB，请先导出完整备份。")
    return book


def initialize(db):
    db.execute("CREATE TABLE IF NOT EXISTS topic_library(id INTEGER PRIMARY KEY,revision INTEGER NOT NULL,"
               "book TEXT NOT NULL,original TEXT NOT NULL,previous TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS topic_imports(digest TEXT PRIMARY KEY)")
    if db.execute("SELECT 1 FROM topic_library WHERE id=1").fetchone():
        return
    base = {"items": [], "marks": [], "rules": [], "ignored": [], "raw": [], "mode": "auto"}
    db.execute("INSERT INTO topic_library VALUES(1,1,?,?,NULL)", (encode(validate(base)), encode(base["items"])))


def merge(book, legacy, original):
    # 同一编号仅在数据库仍为初始值时恢复旧编辑，冲突时保留数据库和浏览器两份。
    current = {t["id"]: t for t in book["items"]}
    initial = {t["id"]: t for t in original}
    added, conflicts = [], 0
    for t in legacy["items"]:
        prior = current.get(t["id"])
        seed = initial.get(t["id"])
        if prior is None:
            added.append(t)
        elif prior == seed:
            prior.clear()
            prior.update(t)
        elif t != seed and t != prior:
            conflicts += 1
    book["items"] = added + book["items"]
    # 迁移时保留旧素材；同编号且内容不同则保留数据库版本并提醒。
    materials = {r["id"]:r for r in book["raw"]}
    for row in legacy["raw"]:
        if row["id"] not in materials:
            book["raw"].append(row)
        elif materials[row["id"]] != row:
            conflicts += 1
    for k in ("ignored", "marks"):
        book[k] = list(dict.fromkeys(book[k] + legacy[k]))
    known = {r["id"] for r in book["rules"]}
    names = {r["name"].casefold().strip() for r in book["rules"]}
    for r in legacy["rules"]:
        if r["id"] in known or r["name"].casefold().strip() in names:
            if r not in book["rules"]:
                conflicts += 1
        else:
            book["rules"].append(r)
            known.add(r["id"])
            names.add(r["name"].casefold().strip())
    return conflicts


def library(body=None):
    from server import topic_plugin
    with packages.database() as db:
        db.execute("BEGIN IMMEDIATE")
        topic_plugin.active(db)
        initialize(db)
        rev, saved, initial = db.execute("SELECT revision,book,original FROM topic_library WHERE id=1").fetchone()
        book = json.loads(saved)
        original = json.loads(initial)
        conflicts = 0
        if body is not None:
            if body.get("action") == "migrate":
                old = validate(body.get("book"))
                fingerprint = hashlib.sha256(encode(old).encode()).hexdigest()
                if db.execute("INSERT OR IGNORE INTO topic_imports VALUES(?)", (fingerprint,)).rowcount:
                    conflicts = merge(book, old, original)
            elif body.get("action") == "save":
                if type(body.get("revision")) is not int or body["revision"] != rev:
                    raise Conflict("其他窗口已保存新版本。请先导出本页备份，再刷新合并。")
                updated = validate(body.get("book"))
                for k in ("items", "raw"):
                    if not {r["id"] for r in book[k]} <= {r["id"] for r in updated[k]}:
                        raise Conflict("此次保存会遗漏原有记录，请先备份后刷新。")
                book = updated
            else:
                raise ValueError("不支持的选题操作。")
            text = encode(validate(book))
            if text != saved:
                rev += 1
                db.execute("UPDATE topic_library SET previous=book,book=?,revision=? WHERE id=1", (text, rev))
            if body["action"] == "save":
                return {"revision": rev}
        return {"revision": rev, "book": book, "original": original, "conflicts": conflicts}
