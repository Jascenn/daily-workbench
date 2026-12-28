"""
[INPUT]: 官方固定对象或用户选择的九条纯文本提示词。复用本机插件库。
[OUTPUT]: 安装、分项启停、升级、恢复、卸载和版本状态。
[POS]: 声明只提供任务文本。稿件、交接和发布边界由宿主控制。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
import json
import re

from server import official_catalog as catalog
from server.standard_collectors import database

BLOB, AVAILABLE = catalog.BUNDLED_COMPANIONS["ai-writing"]
META = catalog.COMPANIONS["ai-writing"]


class Conflict(ValueError):
    """版本已改变，禁止旧窗口覆盖。"""


class Inactive(ValueError):
    """创作中心当前不可访问。"""


def validate(p):
    if not (isinstance(p, dict) and set(p) == {"id", "format", "version", "tasks"}
            and p["id"] == "ai-writing" and p["format"] == "daily-workbench.writing/1"
            and isinstance(p["version"], str)
            and re.fullmatch(r"(?:0|[1-9][0-9]{0,4})(?:\.(?:0|[1-9][0-9]{0,4})){2}", p["version"])
            and isinstance(p["tasks"], list) and len(p["tasks"]) == 9
            and all(isinstance(t, str) and t.strip() and len(t) <= 600 and t.isprintable()
                    and not re.search(r"[<>]", t) for t in p["tasks"])):
        raise ValueError("请选择含九条纯文本提示词的 AI 写作包。")
    return p


def _version(p):
    return tuple(map(int, p["version"].split(".")))


def read(db):
    db.execute("CREATE TABLE IF NOT EXISTS writing_plugin (id INTEGER PRIMARY KEY,"
               "generation INTEGER NOT NULL, package TEXT, previous TEXT,"
               "studio INTEGER NOT NULL DEFAULT 0, ai INTEGER NOT NULL DEFAULT 0)")
    row = db.execute("SELECT generation,package,previous,studio,ai FROM writing_plugin WHERE id=1").fetchone()
    if not row:
        return 0, None, None, False, False
    gen, raw, prev, studio, ai = row
    return gen, validate(json.loads(raw)) if raw else None, prev, bool(studio), bool(ai)


def status():
    with database() as db:
        gen, p, prev, studio, ai = read(db)
    enabled = bool(p and studio and ai)
    return {"id": "ai-writing", "name": META["name"], "description": META["description"],
            "generation": gen, "installed": bool(p), "enabled": enabled,
            "studio": bool(p and studio), "ai": bool(p and ai),
            "version": p["version"] if p else AVAILABLE, "tasks": p["tasks"] if enabled else [],
            "available": AVAILABLE, "upgrade": bool(p and _version({"version": AVAILABLE}) > _version(p)),
            "previous": json.loads(prev)["version"] if prev else None}


def check(body, generation):
    if type(body.get("generation")) is not int or body["generation"] != generation:
        raise Conflict("写作插件已变化，请刷新后重试。")


def change(body):
    action = body.get("action")
    if action == "install":
        # 读取官方对象时不持有写锁。下载完成后再次核对代次。
        check(body, status()["generation"])
        target = validate(body["package"] if "package" in body else json.loads(catalog.github_blob(BLOB, 65536)))
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        gen, p, prev, studio, ai = read(db)
        check(body, gen)
        if action == "toggle" and p and type(body.get("enabled")) is bool:
            field = body.get("feature")
            if field not in (None, "studio", "ai"):
                raise ValueError("不支持这个写作分项。")
            if field in (None, "studio"):
                studio = body["enabled"]
            if field in (None, "ai"):
                ai = body["enabled"]
            db.execute("UPDATE writing_plugin SET generation=generation+1,studio=?,ai=? WHERE id=1",
                       (studio, ai))
        else:
            if action == "install":
                if p and _version(target) <= _version(p):
                    raise ValueError("已安装相同或更高版本。")
            elif action == "restore" and prev:
                target = validate(json.loads(prev))
            elif action == "uninstall" and p:
                target = None
            else:
                raise ValueError("请核对 AI 写作插件状态。")
            if not p or not target:
                studio = ai = False
            # 插件与稿件分表。卸载保留上一包，恢复后需手动开启。
            db.execute("INSERT OR REPLACE INTO writing_plugin(id,generation,package,previous,studio,ai)"
                       " VALUES(1,?,?,?,?,?)", (gen + 1, json.dumps(target) if target else None,
                                              json.dumps(p) if p else None, studio, ai))
    return status()
