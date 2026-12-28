"""
[INPUT]: 公开目录或用户选择的返工 JSON 包。本机插件库。
[OUTPUT]: 安装、启停、升级、卸载与独立记录配置。支持恢复上一版。
[POS]: 只接收固定来源、字面纠正词和示例文本。路径、扫描与写入由宿主控制。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
import json
import re

from server.standard_collectors import database
from server import official_catalog as catalog
from server.rework_scan import SOURCE

BLOB, AVAILABLE = catalog.BUNDLED_COMPANIONS["ai-rework"]
META = catalog.COMPANIONS["ai-rework"]
FORMAT = "daily-workbench.rework/1"


class Inactive(Exception):
    """当前插件不能读取或写入数据。"""


def _version(p):
    return tuple(map(int, p["version"].split(".")))


def validate(p):
    def text(t, limit):
        return (isinstance(t, str) and 0 < len(t) <= limit and t.strip()
                and all(c.isprintable() for c in t) and not re.search(r"[<>]", t))

    def items(values, size, limit):
        return (isinstance(values, list) and 0 < len(values) <= size
                and all(text(s, limit) for s in values) and len(set(values)) == len(values))

    if (not isinstance(p, dict) or set(p) != {"id", "format", "version", "sources", "phrases", "example"}
            or p["id"] != "ai-rework" or p["format"] != FORMAT or not text(p["version"], 17)
            or not re.fullmatch(r"(?:0|[1-9][0-9]{0,4})(?:\.(?:0|[1-9][0-9]{0,4})){2}", p["version"])
            or not items(p["sources"], len(SOURCE), 16) or not set(p["sources"]) <= SOURCE.keys()
            or not items(p["phrases"], 64, 32) or any(len(s.strip()) < 2 for s in p["phrases"])):
        raise ValueError("请使用兼容的 AI 返工记录插件包。")
    ex = p["example"]
    sizes = {"title": 60, "project": 28, "desc": 500, "rule": 300}
    if (not isinstance(ex, dict) or set(ex) != {*sizes, "steps"}
            or not all(text(ex[key], limit) for key, limit in sizes.items())
            or not items(ex["steps"], 5, 300) or len(ex["steps"]) != 5):
        raise ValueError("示例须包含一次返工、落实规则和三次复查。")
    return p


class Conflict(ValueError):
    pass


def prepare(body):
    if body.get("action") != "install":
        return body
    if type(body.get("generation")) is not int or body["generation"] != status()["generation"]:
        raise Conflict("返工插件已变更，请刷新插件列表。")
    # 在取得返工记录写锁之前读取并校验固定对象。
    raw = body["package"] if "package" in body else json.loads(catalog.github_blob(BLOB, 65536))
    return dict(body, package=validate(raw))


def _row(db):
    db.execute("CREATE TABLE IF NOT EXISTS rework_plugin (id INTEGER PRIMARY KEY, "
               "generation INTEGER NOT NULL, enabled INTEGER NOT NULL, package TEXT, previous TEXT)")
    query = "SELECT generation,enabled,package FROM rework_plugin WHERE id=1"
    row = db.execute(query).fetchone()
    if not row:
        return 0, False, None
    return row


def _standalone(db):
    db.execute("CREATE TABLE IF NOT EXISTS rework_preference (id INTEGER PRIMARY KEY, standalone INTEGER)")
    row = db.execute("SELECT standalone FROM rework_preference WHERE id=1").fetchone()
    return bool(row and row[0])


def standalone():
    with database() as db:
        return _standalone(db)


def status():
    with database() as db:
        gen, enabled, raw = _row(db)
        independent = _standalone(db)
        previous = db.execute("SELECT previous FROM rework_plugin WHERE id=1").fetchone()[0] if gen else None
    previous = json.loads(previous) if previous else None
    package = validate(json.loads(raw)) if raw else None
    bundled = {"version": AVAILABLE}
    return {"id": "ai-rework", "name": META["name"], "description": META["description"],
            "standalone": independent, "generation": gen, "installed": bool(package), "enabled": bool(enabled and package),
            "version": package["version"] if package else AVAILABLE,
            "previous": previous["version"] if previous and previous != package else None,
            "available": AVAILABLE,
            "upgrade": bool(package and _version(bundled) > _version(package)),
            "sources": package["sources"] if package else []}


def active():
    with database() as db:
        gen, enabled, raw = _row(db)
    if not enabled or not raw:
        raise Inactive
    return gen, validate(json.loads(raw))


def change(body):
    action = body.get("action")
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        gen, enabled, raw = _row(db)
        if type(body.get("generation")) is not int or gen != body["generation"]:
            raise Conflict("插件已变更，请刷新插件列表。")
        if action == "standalone" and raw and type(body.get("enabled")) is bool:
            _standalone(db)
            db.execute("INSERT OR REPLACE INTO rework_preference VALUES(1,?)", (body["enabled"],))
            db.execute("UPDATE rework_plugin SET generation=generation+1 WHERE id=1")
            return
        if action == "toggle" and raw and type(body.get("enabled")) is bool:
            if body["enabled"] and body.get("standalone") is True:
                _standalone(db)
                db.execute("INSERT OR IGNORE INTO rework_preference VALUES(1,1)")
            db.execute("UPDATE rework_plugin SET generation=generation+1,enabled=? WHERE id=1",
                       (body["enabled"],))
            return
        if action == "uninstall" and raw:
            replacement = None
            enabled = False
        elif action == "restore":
            previous = db.execute("SELECT previous FROM rework_plugin WHERE id=1").fetchone()[0] if gen else None
            if not previous:
                raise ValueError("没有可恢复的返工插件。")
            validate(json.loads(previous))
            db.execute("UPDATE rework_plugin SET generation=generation+1,previous=package,package=? WHERE id=1",
                       (previous,))
            return
        elif action == "install":
            package = validate(body.get("package"))
            if raw and _version(package) <= _version(json.loads(raw)):
                raise ValueError("已安装同版或更高版本。")
            replacement = json.dumps(package, ensure_ascii=False)
            # 新装后手动开启。更新不得改变总开关。
            enabled = bool(raw and enabled)
        else:
            raise ValueError("请先安装插件，并核对操作。")
        if not gen:
            db.execute("INSERT INTO rework_plugin VALUES(1,1,0,?,NULL)", (replacement,))
            return
        db.execute("UPDATE rework_plugin SET generation=generation+1,enabled=?,"
                   "previous=COALESCE(package,previous),package=? WHERE id=1", (enabled, replacement))
