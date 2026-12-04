"""
[INPUT]: 依赖工作台会话鉴权与标准插件存储。
[OUTPUT]: 列出插件，处理同源 JSON 设置操作。
[POS]: 插件设置专用本机 HTTP 路由。
[PROTOCOL]: Update this header on change, then check GEMINI.md
"""
import json
import sqlite3
from urllib.error import URLError
from server import standard_collectors as packages


def handle(handler, *, write=False):
    headers = {"Cache-Control": "no-store"}
    if not handler._authorized():
        handler._send(401, {"error": "请先登录本地工作台。"}, headers=headers)
        return
    try:
        if write:
            host = "http://" + handler.headers["Host"]
            if handler.headers.get_content_type() != "application/json" or handler.headers.get("Origin", host) != host:
                handler._send(403, {"error": "请从本机插件设置操作。"})
                return
            size = int(handler.headers.get("Content-Length", "0"))
            if not 0 < size <= 2048:
                raise ValueError("请求大小无效。")
            data = json.loads(handler.rfile.read(size))
            if not isinstance(data, dict) or not all(isinstance(data.get(k), str) for k in ("id", "action")):
                raise ValueError("插件操作无效。")
            packages.change(data["id"], data["action"])
        handler._send(200, {"items": packages.inventory()}, headers=headers)
    except (URLError, TimeoutError):
        handler._send(502, {"error": "暂时无法下载插件，请检查 GitHub 连接后再试。"}, headers=headers)
    except ValueError as exc:
        handler._send(400, {"error": str(exc)}, headers=headers)
    except (OSError, sqlite3.Error):
        handler._send(500, {"error": "无法读取或保存本机插件。"}, headers=headers)
