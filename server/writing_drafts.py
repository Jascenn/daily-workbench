"""
[INPUT]: 已鉴权的本机创作中心请求，写作插件开关和稿件版本。
[OUTPUT]: 稿件目录、按编号读取和手动保存。覆盖时留存上个版本。
[POS]: 只读写本机创作中心。无外部请求，不改原有 Markdown 文件。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
import json
import uuid

from server import writing_plugin as plugin
from server.standard_collectors import database

FIELDS = {"title": 160, "angle": 3000, "sources": 30000, "outline": 30000, "body": 120000,
          "picture": 12000, "audit": 12000, "review": 12000}
CHANNELS = ("公众号", "小红书", "知识星球", "X", "独立博客")


def validate(doc):
    if not isinstance(doc, dict) or set(doc) != set(FIELDS) | {"channels", "versions"}:
        raise ValueError("稿件字段不完整。")
    for key, limit in FIELDS.items():
        if not isinstance(doc[key], str) or len(doc[key]) > limit:
            raise ValueError("请检查稿件内容和字数。")
    if not doc["title"].strip():
        raise ValueError("请填写稿件标题。")
    chosen, variants = doc["channels"], doc["versions"]
    if (not isinstance(chosen, list) or not all(v in CHANNELS for v in chosen)
            or len(set(chosen)) != len(chosen) or not isinstance(variants, dict)
            or not all(k in CHANNELS and isinstance(v, str) and len(v) <= 60000 for k, v in variants.items())):
        raise ValueError("请核对目标平台和平台稿。")
    return json.dumps(doc, ensure_ascii=False)


def handle(body):
    with database() as db:
        action = body.get("action") if body is not None else "list"
        db.execute("BEGIN IMMEDIATE" if action == "save" else "BEGIN")
        gen, package, _, studio, _ = plugin.read(db)
        if not studio or not package:
            raise plugin.Inactive("请先安装 AI 写作并开启创作中心。")
        if body is not None:
            plugin.check(body, gen)
        db.execute("CREATE TABLE IF NOT EXISTS writing_drafts (id TEXT PRIMARY KEY, title TEXT NOT NULL,"
                   "revision INTEGER NOT NULL, content TEXT NOT NULL, previous TEXT, changed TEXT NOT NULL)")
        if action == "list":
            rows = db.execute("SELECT id,title,revision FROM writing_drafts ORDER BY changed DESC,rowid DESC")
            return {"generation": gen, "items": [dict(id=i, title=t, revision=r) for i, t, r in rows]}
        key = body.get("id")
        if not isinstance(key, str) or len(key) > 32:
            raise ValueError("稿件编号无效。")
        row = db.execute("SELECT revision,content,previous FROM writing_drafts WHERE id=?", (key,)).fetchone()
        if key and not row:
            raise ValueError("找不到指定稿件。")
        if action in ("open", "previous") and row:
            raw = row[1] if action == "open" else row[2]
            if raw is None:
                raise ValueError("没有可读取的上个版本。")
            return dict(generation=gen, id=key, revision=row[0], doc=json.loads(raw), previous=bool(row[2]))
        if action != "save":
            raise ValueError("不支持这个稿件操作。")
        revision = row[0] if row else 0
        if type(body.get("revision")) is not int or revision != body["revision"]:
            raise plugin.Conflict("其他窗口已保存新版本。当前修改仍在，请另存为新稿。")
        doc = body.get("doc")
        raw = validate(doc)
        if row:
            db.execute("UPDATE writing_drafts SET revision=revision+1, title=?,previous=content,content=?,"
                       "changed=strftime('%Y-%m-%d %H:%M:%f','now') WHERE id=?", (doc["title"], raw, key))
        else:
            key = uuid.uuid4().hex
            db.execute("INSERT INTO writing_drafts VALUES(?,?,1,?,NULL,strftime('%Y-%m-%d %H:%M:%f','now'))",
                       (key, doc["title"], raw))
        return dict(generation=gen, id=key, revision=revision+1, previous=bool(row))
