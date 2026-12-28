"""
[INPUT]: 插件库、工作流原有偏好和经过校验的本地或仓库声明包。
[OUTPUT]: 提供内置版和独立版切换、安装、升级、回退、卸载及当前生效的配置。
[POS]: 只允许宿主支持的视图、来源和布局。工作流清单与读取权限留在宿主。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
import json
import re
from pathlib import Path

from server import standard_collectors as packages, official_catalog as catalog

BLOB, AVAILABLE = catalog.BUNDLED_COMPANIONS["workflows"]
META = catalog.COMPANIONS["workflows"]
WORKFLOW_VIEWS = {"graph": "关系图谱", "logs": "运行记录", "timeline": "时间轴", "tools": "工具反查"}
WORKFLOW_SOURCES = {
    "personal": "个人流程", "codex": "Codex", "openclaw": "OpenClaw", "workbuddy": "WorkBuddy",
    "alma": "Alma", "n8n": "n8n", "launchd": "launchd", "hermes": "Hermes",
    "workbench": "Daily Workbench", "claude": "Claude Code", "skills": "Skill", "mcp": "MCP",
}
WORKFLOW_KEYS = {"workflows", *("workflows-"+k for k in WORKFLOW_VIEWS),
                 *("workflows-source-"+k for k in WORKFLOW_SOURCES)}


class Conflict(ValueError):
    pass


def wb_config_dir():
    return Path.home() / ".config" / "daily-workbench" / "public"


def workflow_flags(db):
    flags = {"workflows": False}
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='workflow_options'").fetchone():
        flags.update({key: bool(value) for key, value in db.execute("SELECT option, value FROM workflow_options")})
    return flags


def validate(p):
    def known(keys, allowed):
        return (isinstance(keys, list) and 0 < len(keys) <= len(allowed)
                and all(isinstance(key, str) and key in allowed for key in keys)
                and len(keys) == len(set(keys)))

    if not (isinstance(p, dict) and set(p) == {"id", "format", "version", "views", "sources", "layout"}
            and p["id"] == "workflows" and p["format"] == "daily-workbench.workflows/1"
            and isinstance(p["version"], str)
            and re.fullmatch(r"(?:0|[1-9][0-9]{0,4})(?:\.(?:0|[1-9][0-9]{0,4})){2}", p["version"])
            and known(p["views"], WORKFLOW_VIEWS)
            and known(p["sources"], WORKFLOW_SOURCES)
            and p["layout"] in ("brief", "details")):
        raise ValueError("请选择兼容的工作流总览声明包。")
    return p


def _version(p):
    return tuple(map(int, p["version"].split(".")))


def _read(db):
    # 查看插件库不安装独立包。旧数据库没有该表时始终沿用内置版。
    row = None
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='workflow_plugin'").fetchone():
        row = db.execute("SELECT generation,active,package,previous FROM workflow_plugin WHERE id=1").fetchone()
    if not row:
        return 0, False, None, None
    gen, active, raw, previous = row
    return gen, bool(active), validate(json.loads(raw)) if raw else None, previous


def _state():
    with packages.database() as db:
        db.execute("BEGIN")
        gen, active, package, previous = _read(db)
        flags = workflow_flags(db)
    # 包可以缩小范围，不能重开被用户关闭的来源。
    views = package["views"] if active else list(WORKFLOW_VIEWS)
    sources = package["sources"] if active else list(WORKFLOW_SOURCES)
    for prefix, names, selected in (("workflows-", WORKFLOW_VIEWS, views),
                                    ("workflows-source-", WORKFLOW_SOURCES, sources)):
        for k in names:
            flags[prefix+k] = k in selected and flags.get(prefix+k, True)
    profile = dict(generation=gen, flags=flags, views=views, sources=sources, active=active,
                   version=package["version"] if active else None,
                   layout=package["layout"] if active else "details")
    return profile, gen, package, previous


def profile():
    return _state()[0]


def status():
    from server import plugin_guide
    current, gen, package, previous = _state()
    flags = current["flags"]

    def options(prefix, labels, selected):
        return [dict(id=prefix+k, name=labels[k], enabled=flags[prefix+k]) for k in selected]

    return dict(id="workflows", name=META["name"], description=META["description"],
                enabled=flags["workflows"], configured=(Path(wb_config_dir())/"workflows.json").is_file() or bool(flags["workflows-source-personal"] and plugin_guide.flows()),
                views=options("workflows-", WORKFLOW_VIEWS, current["views"]),
                sources=options("workflows-source-", WORKFLOW_SOURCES, current["sources"]),
                generation=gen, independent=current["active"], installed=bool(package),
                version=package["version"] if package else AVAILABLE, available=AVAILABLE,
                previous=json.loads(previous)["version"] if previous else None,
                upgrade=bool(package and _version({"version":AVAILABLE}) > _version(package)))


def change(body):
    action = body.get("action")
    generation = body.get("generation")
    if type(generation) is not int:
        raise ValueError("请刷新工作流设置后重试。")
    if action == "install":
        with packages.database() as db:
            if _read(db)[0] != generation:
                raise Conflict("工作流设置已变化，请刷新。")
        # 只接受声明数据。官方文件按目录固定的版本校验，获取期间不持有写锁。
        target = validate(body["package"] if "package" in body else json.loads(catalog.github_blob(BLOB, 65536)))
    with packages.database() as db:
        db.execute("BEGIN IMMEDIATE")
        gen, active, package, previous = _read(db)
        if generation != gen:
            raise Conflict("工作流设置已变化，请刷新。")
        if action == "toggle":
            key, enabled = body.get("key"), body.get("enabled")
            if not isinstance(key, str) or key not in WORKFLOW_KEYS or type(enabled) is not bool:
                raise ValueError("未知工作流开关。")
            db.execute("CREATE TABLE IF NOT EXISTS workflow_options (option TEXT PRIMARY KEY, value INTEGER NOT NULL)")
            db.execute("INSERT OR REPLACE INTO workflow_options VALUES(?,?)", (key, enabled))
        elif action == "switch" and type(body.get("independent")) is bool:
            active = body["independent"]
            if active and not package:
                raise ValueError("请先安装工作流总览独立包。")
        elif action == "install":
            if package and _version(target) <= _version(package):
                raise ValueError("已安装相同或更高版本。")
            previous, package = json.dumps(package) if package else None, target
        elif action == "restore" and previous:
            previous, package = json.dumps(package) if package else None, validate(json.loads(previous))
        elif action == "uninstall" and package and not active:
            package, previous = None, json.dumps(package)
        else:
            raise ValueError("请核对工作流插件操作。卸载前请先切回内置版。")
        db.execute("CREATE TABLE IF NOT EXISTS workflow_plugin (id INTEGER PRIMARY KEY,"
                   "generation INTEGER NOT NULL, active INTEGER NOT NULL, package TEXT, previous TEXT)")
        db.execute("INSERT OR REPLACE INTO workflow_plugin VALUES(1,?,?,?,?)",
                   (gen+1, active, json.dumps(package) if package else None, previous))
    return status()
