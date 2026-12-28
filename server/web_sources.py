"""
[INPUT]: 本机网站设置、明确启用的附加来源和公开版独立配置目录。
[OUTPUT]: 校验并备份站点配置。只向工作台与离线导出返回当前配置的监控快照。
[POS]: 偏好设置、网站监控和搜索流量共用的来源边界。仅按明确请求执行网站同步，保存时不探测、不接收凭据。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from server import topic_store

LOCK = threading.Lock()
SYNC = threading.Lock()
DOMAIN = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
EXTRA = ("WORDS_URL", "WB_BLOG_REPO", "WB_VISITORS_DS", "WB_CODEX_USAGE", "WB_JEV_PROBE", "WB_RELAY_USAGE")


def directory():
    return Path.home() / ".config" / "daily-workbench" / "public"


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _domain(name):
    name = name.lower()
    if len(name) > 253 or not DOMAIN.fullmatch(name) or name.endswith((".localhost", ".local", ".internal")):
        raise ValueError("请填写公网域名。")
    return name


def address(value, prop=False):
    if not isinstance(value, str) or not 0 < len(value.strip()) <= 512:
        raise ValueError("请检查站点地址长度。")
    raw = value.strip()
    if prop and "://" not in raw:
        return "sc-domain:" + _domain(raw.removeprefix("sc-domain:"))
    if re.search(r"[\s\x00-\x1f\\?#@{}\[\]]", raw):
        raise ValueError("请使用公开地址，不含账号、查询参数、空格或片段。")
    parts = urlsplit(raw if "://" in raw else "https://"+raw)
    if parts.scheme not in ("http", "https") or parts.netloc.lower() != parts.hostname:
        raise ValueError("仅支持 HTTP 或 HTTPS，使用默认端口。")
    return parts.scheme + "://" + _domain(parts.hostname) + (parts.path or "/")


def normalize(data):
    if not isinstance(data, dict) or set(data) != {"sites", "rss", "gsc"}:
        raise ValueError("网站配置应包含 sites、rss 和 gsc。")
    def rows(key):
        items = data[key]
        if not isinstance(items, list) or len(items) > 10:
            raise ValueError("每项最多填写 10 个地址。")
        return list(dict.fromkeys(address(v, key == "gsc") for v in items))
    return dict(sites=rows("sites"), rss=address(data["rss"]) if data["rss"] != "" else "", gsc=rows("gsc"))


def load():
    try:
        raw = (directory()/"web-monitor.json").read_text(encoding="utf-8")
    except FileNotFoundError:
        return dict(sites=[], rss="", gsc=[])
    return normalize(json.loads(raw))


def _write_new(path, data):
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _refresh(scope_key):
    script = Path(__file__).resolve().parents[1]/"scripts"/"sync"/"web-monitor.py"
    try:
        subprocess.run([sys.executable, str(script), "--sites-only", scope_key], check=True,
                       timeout=180, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        raise ValueError("本次网站同步未完成。请检查网络或重新打开设置。") from None
    if current(script.parents[2]/"web-presence.json").get("monitorState") != "ready":
        raise ValueError("网站设置已变化，请重新同步。")


def handle(body=None):
    refresh = body is not None and body.get("action") == "refresh"
    with LOCK:
        cfg = load()
        if body is not None:
            if body.get("revision") != digest(cfg):
                raise topic_store.Conflict("其他窗口已更改设置，请重新打开。")
            if refresh:
                if not any(cfg.values()):
                    raise ValueError("请先保存要同步的来源。")
                if not cfg["sites"] and not cfg["rss"] and not key_stamp():
                    raise ValueError("请先按搜索流量接入说明放置服务账号文件。")
                scope_key = scope(cfg)
            elif body.get("action") == "save":
                new = normalize(body.get("config"))
                if new != cfg:
                    folder = directory()
                    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
                    target = folder/"web-monitor.json"
                    if target.exists():
                        _write_new(folder/f"web-monitor.{time.time_ns()}.bak", cfg)
                    tmp = folder/f"web-monitor.{time.time_ns()}.tmp"
                    _write_new(tmp, new)
                    os.replace(tmp, target)
                    cfg = new
            else:
                raise ValueError("未知的网站设置操作。")
    if refresh:
        if not SYNC.acquire(blocking=False):
            raise ValueError("正在同步网站，请稍后再试。")
        try:
            _refresh(scope_key)
        finally:
            SYNC.release()
    return dict(config=cfg, revision=digest(cfg),
                keyReady=bool(cfg["gsc"]) and (directory()/"gsc-service-account.json").is_file())


def key_stamp(filename="gsc-service-account.json"):
    try:
        s = (directory()/filename).stat()
        return [s.st_ino, s.st_size, s.st_mtime_ns]
    except OSError:
        return None


def scope(cfg):
    extras = [os.getenv(k, "") for k in EXTRA]
    for key, filename in (("WB_JEV_PROBE", "jev.env"), ("WB_RELAY_USAGE", "relay-usage.json")):
        if os.getenv(key) == "1":
            extras.append(key_stamp(filename))
    return digest([cfg, key_stamp() if cfg["gsc"] else None, extras, str(directory())])


def current(path):
    """扫描前、取消配置后、换账号或换站后，隐藏与新来源无关的旧快照。"""
    blank = dict(sites=[], alerts=[], blog=None, search=None, generatedAt="")
    try:
        cfg = load()
    except (OSError, ValueError):
        return dict(blank, monitorState="invalid")
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(value, dict) and value.get("scope") == scope(cfg):
            return {k:v for k,v in value.items() if k != "scope"}
    except (OSError, ValueError):
        pass
    return dict(blank, monitorState="pending" if any(cfg.values()) else "off")
