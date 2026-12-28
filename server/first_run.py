"""
[INPUT]: 本机会话、插件数据库、已配置的采集工具及用户选择。
[OUTPUT]: /api/setup 返回检查结果及可导入的 X 用户名，区分首次教程待完成与已完成，逐项核验连接结果后保存插件与订阅。
[POS]: 首次使用向导和偏好设置单项保存。仅按所选来源检测。按需补装和授权，以主页读取结果验收，不返回凭据。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
import hashlib
import json
import secrets
import time
import xml.etree.ElementTree as ET
from urllib.request import Request, build_opener
import os
import platform
import re
import sqlite3
import ssl
import subprocess
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from scripts.sync.social.common import MCPORTER_CONFIG, XREACH_SESSION, tool_binary, run_json
from server import setup_install as installer
from server.standard_collectors import ROOT, database

IDS = {"x", "xhs"}
ACCOUNT = re.compile(r"[A-Za-z0-9_]{1,15}")


def has_ca():
    try:
        return bool(ssl.create_default_context().cert_store_stats()["x509_ca"])
    except (OSError, ValueError):
        return False


def read_object(path):
    try:
        value = json.loads(path.read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def node_version(binary):
    sibling = Path(binary).parent / "node" if binary else None
    node = str(sibling) if sibling and sibling.is_file() else tool_binary("node")
    if node:
        try:
            out = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=3, check=True)
            return int(out.stdout.strip().lstrip("v").split(".")[0])
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return 0


def inspect_source(key, saved):
    binary = tool_binary("xreach" if key == "x" else "mcporter")
    info = {"owned": bool(binary and installer.tools_root() in Path(binary).parents), "installed": bool(binary), "node": node_version(binary),
            "localBin": bool(binary and Path(binary).parent == Path.home() / ".local" / "bin")}
    if key == "x":
        session = read_object(XREACH_SESSION)
        info["session"] = all(isinstance(session.get(k), str) and bool(session[k]) for k in ("ct0","authToken"))
        # 工作台读取的公开账号可与登录账号不同。已有选择优先。
        override = os.environ.get("WB_X_ACCOUNT", "").strip()
        candidates = [("环境变量", override)] if override else [
            ("上次保存", saved),
            ("xreach 登录记录", session.get("username") if info["session"] else None),
        ]
        info["usernames"] = []
        seen = set()
        for source, value in candidates:
            name = value.strip().removeprefix("@") if isinstance(value, str) else ""
            if not ACCOUNT.fullmatch(name) or name.lower() in seen:
                continue
            if not seen:
                info.update(username=name, source=source)
            info["usernames"].append(name)
            seen.add(name.lower())
    else:
        servers = read_object(MCPORTER_CONFIG).get("mcpServers")
        entry = servers.get("xiaohongshu") if isinstance(servers, dict) else None
        service = installer.managed_service(MCPORTER_CONFIG)
        info.update(configured=bool(entry) or service, service=service, scan=service and not installer.has_login(), macArm=platform.system()=="Darwin" and platform.machine()=="arm64")
    return info


def verify_source(data):
    key = data.get("id")
    if key not in ("x", "xhs"):
        raise ValueError("请选择 X 或小红书。")
    info = status({key})["sources"].get(key)
    if not info or not info["installed"]:
        raise ValueError("请先安装对应工具，再重新检测。")
    if key == "x":
        name = os.environ.get("WB_X_ACCOUNT", "").strip().removeprefix("@") or data.get("account")
        if not isinstance(name, str) or not ACCOUNT.fullmatch(name) or not info["session"]:
            raise ValueError("请确认 X 用户名和本机登录记录。")
        from plugins.x.collector import xreach_command
        profile = run_json(xreach_command("user", "@"+name), timeout=35)
        if isinstance(profile, dict) and str(profile.get("screenName", "")).lower() == name.lower():
            return {"message": "已读取 @" + name + " 的公开主页。"}
        raise ValueError("未能读取这个主页。请检查用户名、网络和 xreach 登录状态。")
    if not info["configured"]:
        raise ValueError("请先添加小红书服务。")
    if info.get("scan"):
        raise ValueError("请先扫码登录小红书。")
    with installer.connection(MCPORTER_CONFIG) as config:
        profile = run_json([tool_binary("mcporter"), "--config", str(config), "call",
                        'xiaohongshu.get_my_profile(tab: "note")', "--timeout", "45000", "--output", "json"], timeout=50)
    basic = profile.get("userBasicInfo") if isinstance(profile, dict) else None
    if isinstance(basic, dict) and (basic.get("nickname") or basic.get("redId")):
        return {"message": "已读取已登录的小红书主页。"}
    raise ValueError("未能读取主页。请确认服务仍在运行、已扫码登录，且支持 get_my_profile，再重试。")


# 验证结果只留在当前服务内。浏览器只能提交随机编号，不能自行声明通过。
_LABEL = {"rss": "资讯订阅", "x": "X", "xhs": "小红书"}
_receipts = {}
VALID_SECONDS = 30 * 60


def binding(key, data):
    if key == "rss":
        url = data.get("url")
        if not isinstance(url, str) or not url.strip():
            raise ValueError("请先填写订阅地址。")
        return url.strip()
    name = ""
    if key == "x":
        name = os.environ.get("WB_X_ACCOUNT", "").strip().removeprefix("@") or data.get("account")
        if not isinstance(name, str) or not ACCOUNT.fullmatch(name):
            raise ValueError("请填写有效的 X 用户名或主页链接。")
    path = XREACH_SESSION if key == "x" else MCPORTER_CONFIG
    if key == "xhs" and installer.managed_service(path):
        path = installer.cookies()
    digest = hashlib.sha256(path.read_bytes()).digest() if path.is_file() else None
    return name, digest, tool_binary("xreach" if key == "x" else "mcporter")


def read_feed(url):
    from server.article import _validate_article_url, _SafeArticleRedirectHandler
    try:
        address = Request(_validate_article_url(url), headers={"User-Agent":"DailyWorkbench/1.0"})
        with build_opener(_SafeArticleRedirectHandler()).open(address, timeout=15) as response:
            xml = response.read(2_000_001)
        if len(xml)>2_000_000:
            raise ValueError("订阅内容过大")
        root = ET.fromstring(xml)
        tag = root.tag.rsplit("}", 1)[-1].lower()
        channel = root if tag == "feed" else root.find("{*}channel")
        title = channel.findtext("{*}title", "").strip() if channel is not None else ""
        if tag not in ("rss", "feed", "rdf") or not title:
            raise ValueError("缺少有效的订阅标题")
        return title[:200], xml
    except (OSError, ValueError, ET.ParseError, LookupError) as exc:
        raise ValueError("无法读取订阅。请检查网络，填写公开的 RSS 或 Atom 地址。") from exc


def verify(data):
    key = data.get("id")
    if not isinstance(key, str) or key not in _LABEL:
        raise ValueError("未知数据源。")
    _receipts.pop(key, None)
    config = binding(key, data)
    feed = None
    if key == "rss":
        feed = read_feed(config)
        message = "已读取订阅「" + feed[0] + "」。"
    else:
        message = verify_source(data)["message"]
    if binding(key, data) != config:
        raise ValueError("配置已变化，请重新验证。")
    token = secrets.token_urlsafe(24)
    _receipts[key] = (token, config, time.monotonic()+VALID_SECONDS, feed)
    return {"message": message, "receipt": token, "validSeconds": VALID_SECONDS}


def require_verified(key, data):
    receipt = _receipts.get(key)
    tokens = data.get("receipts")
    if (not receipt or not isinstance(tokens, dict) or tokens.get(key) != receipt[0]
            or time.monotonic() >= receipt[2] or binding(key, data) != receipt[1]):
        raise ValueError("请重新验证" + _LABEL[key] + "后再继续。")
    return receipt


def subscribe(receipt):
    from server import feeds
    _, url, _, (title, xml) = receipt
    store = feeds._rss_read()
    if store is None:
        store = {"subscriptions": []}
    for sub in store.get("subscriptions", []):
        if feeds._feed_url_key(sub.get("url")) == feeds._feed_url_key(url):
            if sub.get("paused"):
                raise ValueError("这个订阅已暂停，请先在资讯页恢复，或换一个地址。")
            return
    feeds._feed_add(store, url, title, "")
    sub = store["subscriptions"][0]
    sub["entries"] = feeds._rss_parse_entries(xml, sub)[:120]
    sub["updatedAt"] = int(time.time()*1000)
    feeds._rss_write(store)


def existing_data():
    return any((ROOT / name).exists() for name in
               ("data.json", "social.json", "sections.json", "rss-store.json"))


def needs_setup():
    with database() as db:
        row = db.execute("SELECT mode FROM first_run WHERE id=1").fetchone()
    # 旧版空记录只代表展示过。已在使用的旧账本没有教程记录时保持原样。
    return not row[0] if row else not existing_data()


def first_visit():
    if not needs_setup():
        return {"show": False}
    with database() as db:
        db.execute("INSERT OR IGNORE INTO first_run VALUES(1,'','')")
    info = status(set())
    return {"show": not info["mode"], **info}


def status(selected):
    with database() as db:
        mode, account = db.execute("SELECT mode,account FROM first_run WHERE id=1").fetchone() or ("", "")
        switches = {key: bool(on) for key, on in db.execute(
            "SELECT id,enabled FROM packages WHERE code IS NOT NULL") if key in IDS}
    override = os.environ.get("WB_X_ACCOUNT", "").strip().removeprefix("@")
    return {"mode": mode, "account": account, "managed": bool(override),
            "trial": bool(os.environ.get("WB_SETUP_TRIAL")), "validOverride": bool(ACCOUNT.fullmatch(override)),
            "switches": switches, "existing": existing_data(),
            "python": platform.python_version(), "ca": has_ca(), "writable": os.access(ROOT, os.W_OK),
            "sources": {key: inspect_source(key, account) for key in selected & switches.keys()}}


def save(data):
    if not isinstance(data, dict) or data.get("mode") not in ("local", "demo", "connect"):
        raise ValueError("请选择使用方式。")
    mode = data["mode"]
    single = data.get("action") == "save-source"
    if single and (mode != "connect" or data.get("first") or data.get("selected") not in (["x"], ["xhs"])):
        raise ValueError("请选择一个采集来源。")
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        if data.get("first") and db.execute("SELECT 1 FROM first_run WHERE id=1 AND mode!=''").fetchone():
            return {"ok": True, "alreadyCompleted": True}
        if single:
            row = db.execute("SELECT mode FROM first_run WHERE id=1").fetchone()
            if (row and not row[0]) or (not row and not existing_data()):
                raise ValueError("请先完成新手教程。")
            if not row:
                db.execute("INSERT INTO first_run VALUES(1,'local','')")
        else:
            db.execute("INSERT INTO first_run VALUES(1,?,'') ON CONFLICT(id) DO UPDATE SET mode=excluded.mode", (mode,))
        if mode != "connect":
            if data.get("first") and not existing_data():
                db.execute("UPDATE packages SET enabled=0 WHERE id IN ('x','xhs')")
            return
        selected = data.get("selected")
        if not isinstance(selected, list) or not selected or any(k not in ("x","xhs","rss") for k in selected):
            raise ValueError("请选择至少一个来源。")
        verified = {key: require_verified(key, data) for key in selected}
        for key in (selected if single else IDS):
            result = db.execute("UPDATE packages SET enabled=? WHERE id=? AND code IS NOT NULL",
                                (key in selected, key))
            if key in selected and not result.rowcount:
                raise ValueError("插件未安装，请先到插件设置安装。")
        if "x" in selected and not os.environ.get("WB_X_ACCOUNT", "").strip():
            db.execute("UPDATE first_run SET account=? WHERE id=1", (verified["x"][1][0],))
        if "rss" in verified:
            subscribe(verified["rss"])
    if "rss" in verified:
        from server.feeds import _regen_sections
        _regen_sections()


def prepare_source(data):
    key = data.get("id")
    if key not in ("x", "xhs"):
        raise ValueError("请选择 X 或小红书。")
    if not installer.lock.acquire(blocking=False):
        raise ValueError("另一个安装或登录正在进行，请稍后重试。")
    try:
        _receipts.pop(key, None)
        binding(key, data)
        info = status({key})["sources"].get(key)
        if not info:
            raise ValueError("请先安装采集插件。")
        if data["action"] == "prepare":
            if key == "xhs" and not info["configured"] and MCPORTER_CONFIG.exists():
                servers = read_object(MCPORTER_CONFIG).get("mcpServers")
                if not isinstance(servers, dict) or "xiaohongshu" in servers:
                    raise ValueError("已有 mcporter 配置无法识别。请在手动设置中检查，原文件未修改。")
            installer.prepare(key, info)
        elif data["action"] == "authorize":
            installer.authorize(key, info, data.get("consent"))
        else:
            raise ValueError("未知操作。")
        return status({key})["sources"][key]
    finally:
        installer.lock.release()


def handle(handler, *, write=False):
    def send(code, data):
        handler._send(code, data, headers={"Cache-Control": "no-store"})

    if not handler._authorized():
        return send(401, {"error": "请从本机入口打开工作台。"})
    try:
        if write:
            host = "http://" + handler.headers["Host"]
            if handler.headers.get_content_type() != "application/json" or handler.headers.get("Origin", host) != host:
                return send(403, {"error": "请从工作台保存设置。"})
            size = int(handler.headers.get("Content-Length", "0"))
            if not 0 < size <= 2048:
                raise ValueError("请求大小无效。")
            data = json.loads(handler.rfile.read(size))
            if isinstance(data, dict) and data.get("action") in ("prepare", "authorize"):
                if handler.client_address[0] not in ("127.0.0.1", "::1") or handler.headers.get("Origin") != host:
                    return send(403, {"error": "请从本机工作台安装。"})
                return send(200, prepare_source(data))
            if data == {"action": "first-visit"}:
                return send(200, first_visit())
            if isinstance(data, dict) and data.get("action") == "verify":
                return send(200, verify(data))
            return send(200, save(data) or {"ok": True})
        keys = parse_qs(urlsplit(handler.path).query).get("check", [])
        send(200, status(set(keys) & IDS))
    except ValueError as error:
        send(400, {"error": str(error)})
    except (OSError, sqlite3.Error):
        send(500, {"error": "无法读写本机设置，请检查文件夹权限后重试。"})
