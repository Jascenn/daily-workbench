"""
[INPUT]: 随包清单和采集器、官方目录固定提交与本机数据库。
[OUTPUT]: 初始化标准配置，列出、启停、安装和卸载 X 与小红书。
[POS]: 供工作台插件设置和采集任务共用。
[PROTOCOL]: Update this header on change, then check GEMINI.md
"""
from contextlib import closing, contextmanager
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from urllib.request import urlopen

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
        yield db


def inventory():
    with database() as db:
        return [{**manifest(key), "installed": bool(present), "enabled": bool(enabled and present)}
                for key, enabled, present in db.execute("SELECT id,enabled,code IS NOT NULL FROM packages ORDER BY id")]


def active_packages():
    with database() as db:
        return [(key, manifest(key), code) for key, code in
                db.execute("SELECT id,code FROM packages WHERE enabled=1 AND code IS NOT NULL ORDER BY id")]


def change(key, action):
    if key not in DIGESTS or action not in ("install", "enable", "disable", "uninstall"):
        raise ValueError("插件或操作无效。")
    if action == "install":
        revision = "xhs-v1.0.2" if key == "xhs" else REVISION
        url = f"https://raw.githubusercontent.com/Jascenn/daily-workbench-plugins/{revision}/{key}/collector.py"
        with urlopen(url, timeout=15) as response:
            code = verify(key, response.read(512 * 1024 + 1))
    with database() as db:
        if action == "install":
            db.execute("UPDATE packages SET code=?,enabled=1 WHERE id=? AND code IS NULL", (code, key))
        elif action == "uninstall":
            db.execute("UPDATE packages SET code=NULL,enabled=0 WHERE id=?", (key,))
        elif not db.execute("UPDATE packages SET enabled=? WHERE id=? AND code IS NOT NULL",
                            (int(action == "enable"), key)).rowcount:
            raise ValueError("请先安装这个插件。")


def run(code):
    # 只执行经过固定版本校验的本机安装副本。
    proc = subprocess.run([sys.executable, "-"], input=code, capture_output=True, cwd=ROOT, timeout=150)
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
