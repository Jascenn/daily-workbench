"""
[INPUT]: 随包清单和采集器、官方目录固定提交与本机数据库。
[OUTPUT]: 管理标准采集包，配套插件版本单独缓存。
[POS]: 供插件设置与初始化共用。按来源传入 X 用户名或临时小红书连接。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
from contextlib import closing, contextmanager, nullcontext
import os
import hashlib
import re
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from urllib.request import urlopen

from server import official_catalog

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "plugins"
REVISION = "3623a2900e0fa0cd205256dfae24dccc594b3495"
DIGESTS = {'x': '4bc4061a524bf6fb036a93b08a241ab7d535706cb0d7763d1051b60801598833', 'xhs': '610681c9ea28bd5d21ea07ab7a8ad4f9f821223e5e06104bdcb4a3d81d8ef101'}


def manifest(key):
    return json.loads((CATALOG / key / "plugin.json").read_text(encoding="utf-8"))


def verify(key, code):
    if hashlib.sha256(code).hexdigest() != DIGESTS[key]:
        raise ValueError("插件内容与指定版本不一致。")
    return code


@contextmanager
def database():
    folder = Path.home() / ".config" / "daily-workbench"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(folder / "standard-collectors.sqlite3", timeout=10)) as db, db:
        if db.execute("PRAGMA user_version").fetchone()[0] < 2:
            db.execute("BEGIN IMMEDIATE")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                db.execute("CREATE TABLE packages(id TEXT PRIMARY KEY, enabled INTEGER NOT NULL, code BLOB)")
                for key in DIGESTS:
                    code = verify(key, (CATALOG / key / "collector.py").read_bytes())
                    db.execute("INSERT INTO packages VALUES(?,1,?)", (key, code))
            elif version == 1:
                code = verify("xhs", (CATALOG / "xhs/collector.py").read_bytes())
                db.execute("UPDATE packages SET code=? WHERE id='xhs' AND code IS NOT NULL", (code,))
            db.execute("PRAGMA user_version=2")
            db.commit()
        db.execute("CREATE TABLE IF NOT EXISTS catalog(id TEXT PRIMARY KEY, manifest_sha TEXT, manifest TEXT, code_sha TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS installed_specs(id TEXT PRIMARY KEY, manifest TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS first_run(id INTEGER PRIMARY KEY, mode TEXT, account TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS companion_snapshot(slot INTEGER PRIMARY KEY, versions TEXT NOT NULL)")
        yield db


def _companion_snapshot(db):
    cached = db.execute("SELECT versions FROM companion_snapshot WHERE slot=1").fetchone()
    return json.loads(cached[0]) if cached else official_catalog.BUNDLED_COMPANIONS


def companions():
    with database() as db:
        return official_catalog.companion_rows(_companion_snapshot(db))


def refresh_catalog():
    with database() as db:
        cached = {sha: json.loads(raw) for sha, raw in db.execute("SELECT manifest_sha,manifest FROM catalog")}
        previous = _companion_snapshot(db)
    entries, snapshot = official_catalog.discover(cached, previous)
    with database() as db:
        db.execute("DELETE FROM catalog")
        db.executemany("INSERT INTO catalog VALUES(?,?,?,?)", entries)
        db.execute("INSERT OR REPLACE INTO companion_snapshot VALUES(1,?)", (json.dumps(snapshot),))


def inventory():
    available = {key: manifest(key) for key in DIGESTS}
    with database() as db:
        for key, raw in db.execute("SELECT id,manifest FROM catalog"):
            available[key] = json.loads(raw)
        state = {}
        for key, enabled, installed, raw in db.execute(
                "SELECT p.id,p.enabled,p.code IS NOT NULL,s.manifest FROM packages p LEFT JOIN installed_specs s USING(id)"):
            if installed:
                available[key] = json.loads(raw) if raw else manifest(key)
            state[key] = {"installed": bool(installed), "enabled": bool(enabled and installed)}
    return [{**available[key], **state.get(key, {"installed": False, "enabled": False})} for key in sorted(available)]


def active_packages():
    with database() as db:
        rows = db.execute("SELECT p.id,s.manifest,p.code FROM packages p LEFT JOIN installed_specs s USING(id) "
                          "WHERE p.enabled=1 AND p.code IS NOT NULL ORDER BY p.id")
        return [(key, json.loads(raw) if raw else manifest(key), code) for key, raw, code in rows]


def _check_target(key):
    if not official_catalog.PACKAGE_ID.fullmatch(key) or key in official_catalog.COMPANIONS:
        raise ValueError("此插件不支持通过标准采集器安装或管理。")


def install(key):
    _check_target(key)
    with database() as db:
        if db.execute("SELECT 1 FROM packages WHERE id=? AND code IS NOT NULL", (key,)).fetchone():
            return
        entry = db.execute("SELECT manifest,code_sha FROM catalog WHERE id=?", (key,)).fetchone()
    if entry:
        raw, sha = entry
        code = official_catalog.github_blob(sha, official_catalog.MAX_CODE)
    elif key in DIGESTS:
        revision = "xhs-v1.0.2" if key == "xhs" else REVISION
        url = f"https://raw.githubusercontent.com/Jascenn/daily-workbench-plugins/{revision}/{key}/collector.py"
        with urlopen(url, timeout=15) as response:
            code = verify(key, response.read(official_catalog.MAX_CODE + 1))
        raw = json.dumps(manifest(key), ensure_ascii=False)
    else:
        raise ValueError("当前目录中没有这个插件。")
    try:
        compile(code, key, "exec")
    except (ValueError, SyntaxError) as exc:
        raise ValueError("采集脚本无法载入。") from exc
    with database() as db:
        # 从本地起步的用户重装采集包时，连接向导确认前保持停用。
        off = key in DIGESTS and db.execute("SELECT 1 FROM first_run WHERE id=1").fetchone()
        updated = db.execute("INSERT INTO packages VALUES(?,?,?) ON CONFLICT(id) DO UPDATE "
                             "SET code=excluded.code, enabled=excluded.enabled WHERE packages.code IS NULL",
                             (key, int(not off), code)).rowcount
        if updated:
            db.execute("INSERT OR REPLACE INTO installed_specs VALUES(?,?)", (key, raw))


def change(key, action):
    if action == "install":
        install(key)
        return
    _check_target(key)
    if action not in ("enable", "disable", "uninstall"):
        raise ValueError("插件操作无效。")
    with database() as db:
        if action == "uninstall":
            db.execute("UPDATE packages SET code=NULL,enabled=0 WHERE id=?", (key,))
            db.execute("DELETE FROM installed_specs WHERE id=?", (key,))
        elif not db.execute("UPDATE packages SET enabled=? WHERE id=? AND code IS NOT NULL",
                            (int(action == "enable"), key)).rowcount:
            raise ValueError("请先安装这个插件。")


def x_account():
    # 采集和评论读取共用安装者确认过的账号，显式环境配置优先。
    raw = os.environ.get("WB_X_ACCOUNT", "").strip()
    if not raw:
        with database() as db:
            row = db.execute("SELECT account FROM first_run WHERE id=1").fetchone()
        raw = row[0] if row else ""
    name = (raw or "").removeprefix("@")
    return name if re.fullmatch(r"[A-Za-z0-9_]{1,15}", name) else ""


def run(code):
    # 只执行经过固定版本校验的本机安装副本。
    env = os.environ.copy()
    if hashlib.sha256(code).hexdigest() == DIGESTS["x"]:
        env["WB_X_ACCOUNT"] = x_account()
    from server.setup_install import connection
    from scripts.sync.social.common import MCPORTER_CONFIG
    xhs = hashlib.sha256(code).hexdigest() == DIGESTS["xhs"]
    with connection(MCPORTER_CONFIG) if xhs else nullcontext() as config:
        if config:
            env["WB_MCPORTER_CONFIG"] = str(config)
        proc = subprocess.run([sys.executable, "-"], input=code, env=env, capture_output=True, cwd=ROOT, timeout=150)
    if proc.returncode:
        raise ValueError("采集进程退出")
    data = json.loads(proc.stdout)
    if not isinstance(data, dict) or not all(isinstance(data.get(k), list)
            and all(isinstance(row, dict) for row in data[k]) for k in
            ("accounts", "posts", "analysis", "sources", "todayPlan", "automation")):
        raise ValueError("快照结构无效")
    valid_status = {"updated", "partial", "history", "not_connected", "blocked"}
    if not all(isinstance(row.get("attemptedAt"), str) and row.get("syncStatus") in valid_status
               for row in data["sources"]):
        raise ValueError("来源状态无效")
    if len(data["accounts"]) != 1 or not data["sources"]:
        raise ValueError("缺少账号或采集状态")
    return data
