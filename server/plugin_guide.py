"""
[INPUT]: 同源用户选择的兴趣、域名、手动任务与流程，公开版独立 SQLite。
[OUTPUT]: 保存本机设置和清单，按已启用的权限返回结果。环境检测只反馈状态。
[POS]: 插件设置的起步向导。不导入其它工作台的清单，不执行流程，不保存登录凭据。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
import json
import platform
import re
import shutil
import uuid
from pathlib import Path
from server import standard_collectors as packages, topic_store

ROLES = ("自媒体创作者", "独立开发者", "自由职业者", "团队管理者", "个人学习", "自定义")


def _get(db):
    db.execute("CREATE TABLE IF NOT EXISTS local_tools (id INTEGER PRIMARY KEY, revision INTEGER, data TEXT)")
    row = db.execute("SELECT revision,data FROM local_tools WHERE id=1").fetchone()
    if row:
        return row[0], json.loads(row[1])
    return 0, dict(profile=dict(role="", terms=[], domains=[]), tasks=[], flows=[])


def profile():
    with packages.database() as db:
        return _get(db)[1]["profile"]


def flows():
    with packages.database() as db:
        records = _get(db)[1]["flows"]
    return [dict(id=r["id"], name=r["title"], desc="\n".join(r["steps"]),
                 steps=[[step, ""] for step in r["steps"]], source="个人流程") for r in records]


def _text(s, n):
    if not isinstance(s, str) or not 0 < len(s.strip()) <= n or re.search(r"[\x00-\x1f\x7f]", s):
        raise ValueError(f"请输入 1 到 {n} 个字符。")
    return s.strip()


def _list(values, count, length, unique=True):
    if not isinstance(values, list) or len(values) > count:
        raise ValueError(f"最多填写 {count} 项。")
    result = [_text(s, length) for s in values]
    return list(dict.fromkeys(result)) if unique else result


def _profile(body):
    role = body.get("role")
    if role not in ROLES:
        raise ValueError("请选择使用场景。")
    names = []
    for value in _list(body.get("domains"), 10, 150):
        host = value.lower().removeprefix("www.").rstrip(".")
        if not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", host):
            raise ValueError("只填域名，如 example.com，不含协议和路径。")
        names.append(host)
    return dict(role=role, terms=_list(body.get("terms"), 30, 48), domains=names)


def _check():
    from server import first_run, topic_youtube
    summary = first_run.status({"x", "xhs"})
    x, xhs = (summary["sources"].get(k, {}) for k in ("x", "xhs"))
    try:
        video = bool(topic_youtube.executable())
    except FileNotFoundError:
        video = False
    return dict(x="需安装工具" if not x.get("installed") else "需登录" if not x.get("session") else
                "需选账号" if not packages.x_account() else "待验证连接",
                xhs="需手动配置" if not xhs.get("macArm") and not xhs.get("configured") else
                "需安装工具" if not xhs.get("installed") or not xhs.get("configured") else
                "需扫码" if xhs.get("scan") else "待验证连接",
                reddit=bool(shutil.which("ego-browser") or (Path.home()/".local/bin/ego-browser").is_file()),
                youtube=video, mac=platform.system()=="Darwin", apple=bool(xhs.get("macArm")))


def handle(body=None):
    from server import collab_plugin, workflow_plugin
    action = body["action"] if body else "read"
    checks = _check() if action == "check" else None
    write = action not in ("read", "check")
    with packages.database() as db:
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        rev, data = _get(db)
        _, enabled, prefs, pkg, _ = collab_plugin._read(db)
        tasks = bool(enabled and pkg and "receipts" in pkg["modules"] and prefs.get("receipts", True))
        flags = workflow_plugin.workflow_flags(db)
        _, independent, package, _ = workflow_plugin._read(db)
        manual = bool(flags["workflows"] and flags.get("workflows-source-personal", True)
                      and (not independent or "personal" in package["sources"]))
        if write:
            if type(body.get("revision")) is not int or body["revision"] != rev:
                raise topic_store.Conflict("设置已在其他窗口更改，请重新打开。")
            if action == "profile":
                data["profile"] = _profile(body)
            elif action in ("task", "flow", "finish"):
                is_flow = action == "flow"
                if not (manual if is_flow else tasks):
                    raise topic_store.Disabled("请先开启对应插件及个人流程或任务回执。")
                items = data["flows" if is_flow else "tasks"]
                key = body.get("id")
                item = next((r for r in items if r["id"] == key), None)
                if action == "finish":
                    if not item or type(body.get("done")) is not bool:
                        raise ValueError("请重新选择任务。")
                    item["done"] = body["done"]
                else:
                    if key and not item:
                        raise ValueError("记录已变更，请刷新。")
                    if not item:
                        if len(items) >= 500:
                            raise ValueError("本机清单已满。")
                        item = dict(id="local-"+uuid.uuid4().hex)
                        items.append(item)
                    item["title"] = _text(body.get("title"), 80)
                    if is_flow:
                        item["steps"] = _list(body.get("steps"), 20, 140, unique=False)
                        if not item["steps"]:
                            raise ValueError("至少填写一个步骤。")
                    else:
                        item.setdefault("done", False)
                        item["owner"] = _text(body.get("owner") or "自己", 32)
            else:
                raise ValueError("不支持该操作。")
            rev += 1
            db.execute("INSERT OR REPLACE INTO local_tools VALUES(1,?,?)", (rev, json.dumps(data, ensure_ascii=False)))
        return dict(revision=rev, profile=data["profile"], canTask=tasks, canFlow=manual, checks=checks,
                    tasks=data["tasks"] if tasks else [], flows=data["flows"] if manual else [])
