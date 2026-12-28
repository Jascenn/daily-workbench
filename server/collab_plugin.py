"""
[INPUT]: 官方目录或本机选择的 AI 协作 JSON，依赖工作台插件数据库。
[OUTPUT]: 安装、更新、回退、卸载和四项开关。状态带安装代次。
[POS]: 包声明协作视图、分析顺序、预览条数和助手别名。宿主控制权限与执行。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
import json
import re
import sqlite3

from server.standard_collectors import database
from server import official_catalog as catalog

BLOB, AVAILABLE = catalog.BUNDLED_COMPANIONS["ai-collab"]
META = catalog.COMPANIONS["ai-collab"]
MODULES = ("receipts", "analysis", "rework", "weekly")
AGENTS = ("codex", "muse", "claude", "antigravity", "grok-bot", "todayai", "openclaw")


def validate(p):
    def sequence(values, allowed):
        return (isinstance(values, list) and 0 < len(values) <= len(allowed)
                and all(isinstance(k, str) and k in allowed for k in values)
                and len(set(values)) == len(values))

    if (not isinstance(p, dict) or set(p) != {"id", "format", "version", "agents", "modules", "preview", "analysis"}
            or p["id"] != "ai-collab" or p["format"] != "daily-workbench.collab/1"
            or not isinstance(p["version"], str)
            or not re.fullmatch(r"(?:0|[1-9][0-9]{0,4})(?:\.(?:0|[1-9][0-9]{0,4})){2}", p["version"])
            or not sequence(p["modules"], MODULES)
            or not sequence(p["analysis"], ("stages", "handoffs", "trend"))
            or not isinstance(p["preview"], dict) or set(p["preview"]) != {"tasks", "handoffs", "rework"}
            or not all(type(v) is int and 1 <= v <= 12 for v in p["preview"].values())
            or not isinstance(p["agents"], dict) or len(p["agents"]) > 64
            or any(not re.fullmatch("[a-z0-9][a-z0-9-]{0,39}", k) or k in AGENTS or v not in AGENTS
                   for k, v in p["agents"].items())):
        raise ValueError("请选择兼容的 AI 协作插件包。")
    return p


class Conflict(ValueError):
    pass


def _version(package):
    return tuple(map(int, package["version"].split(".")))


def _read(db):
    db.execute("CREATE TABLE IF NOT EXISTS collab_plugin (id INTEGER PRIMARY KEY, generation INTEGER NOT NULL,"
               "enabled INTEGER NOT NULL, prefs TEXT NOT NULL, package TEXT, previous TEXT)")
    query = "SELECT generation,enabled,prefs,package,previous FROM collab_plugin WHERE id=1"
    row = db.execute(query).fetchone()
    if not row:
        return 0, False, {}, None, None
    gen, enabled, prefs, raw, prev = row
    return gen, bool(enabled), json.loads(prefs), validate(json.loads(raw)) if raw else None, prev


def status():
    with database() as db:
        gen, enabled, prefs, p, prev = _read(db)
    available = {"version": AVAILABLE}
    switches = {"ai-collab": bool(p and enabled)}
    for key in MODULES:
        switches["ai-collab-" + key] = bool(p and key in p["modules"] and prefs.get(key, True))
    return {"id": "ai-collab", "name": META["name"], "description": META["description"],
            "version": p["version"] if p else AVAILABLE, "generation": gen, "installed": bool(p), "enabled": switches["ai-collab"], "flags": switches,
            "package": p, "available": AVAILABLE,
            "upgrade": bool(p and _version(available) > _version(p)),
            "previous": json.loads(prev)["version"] if prev else None}


def allowed(*modules):
    try:
        with database() as db:
            _, enabled, prefs, p, _ = _read(db)
        return bool(enabled and p and any(k in p["modules"] and prefs.get(k, True) for k in modules))
    except (OSError, ValueError, sqlite3.Error):
        return False


def change(body):
    action = body.get("action")
    generation = body.get("generation")
    if type(generation) is not int:
        raise ValueError("请刷新插件列表后重试。")
    if action == "install":
        with database() as db:
            if generation != _read(db)[0]:
                raise Conflict("协作插件已变更，请刷新插件列表。")
        # 网络等候期间不占用数据库写锁，官方声明固定到已审核的 Git 对象。
        new = validate(body["package"] if "package" in body else json.loads(catalog.github_blob(BLOB, 65536)))
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        gen, enabled, prefs, p, prev = _read(db)
        if generation != gen:
            raise Conflict("协作插件已变更，请刷新插件列表。")
        if action == "toggle" and p and type(body.get("enabled")) is bool:
            feature = body.get("feature")
            if feature is None:
                enabled = body["enabled"]
            elif feature in p["modules"]:
                prefs[feature] = body["enabled"]
            else:
                raise ValueError("协作分项无效。")
        elif action == "uninstall" and p:
            prev, p, enabled = json.dumps(p), None, False
        elif action == "restore" and prev:
            p, prev = validate(json.loads(prev)), json.dumps(p) if p else None
        elif action == "install":
            if p and _version(new) <= _version(p):
                raise ValueError("已安装相同或更高版本。")
            prev = json.dumps(p) if p else None
            enabled = bool(p and enabled)
            p = new
        else:
            raise ValueError("请核对插件状态和操作。")
        db.execute("INSERT OR REPLACE INTO collab_plugin VALUES(1,?,?,?,?,?)",
                   (gen+1, enabled, json.dumps(prefs), json.dumps(p) if p else None, prev))
    return status()
