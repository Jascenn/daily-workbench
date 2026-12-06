"""
[INPUT]: 依赖工作台会话鉴权与标准插件存储。
[OUTPUT]: 列出本机插件，处理同源的目录刷新与安装操作。
[POS]: 插件设置专用本机 HTTP 路由，区分证书与网络错误。
[PROTOCOL]: Update this header on change, then check GEMINI.md
"""
import json
import sqlite3
import ssl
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
            if not isinstance(data, dict) or not isinstance(data.get("action"), str):
                raise ValueError("插件操作无效。")
            if data["action"] == "refresh":
                packages.refresh_catalog()
            elif isinstance(data.get("id"), str):
                packages.change(data["id"], data["action"])
            else:
                raise ValueError("请指定插件。")
        handler._send(200, {"items": packages.inventory()}, headers=headers)
    except (URLError, TimeoutError, ssl.SSLError) as exc:
        if isinstance(getattr(exc, "reason", exc), ssl.SSLCertVerificationError):
            handler._send(502, {"error": "HTTPS 证书验证失败。请在「更多 → 新手教程」检查证书和本机时间。"}, headers=headers)
            return
        handler._send(502, {"error": "暂时无法连接官方插件库，请检查 GitHub 连接后再试。"}, headers=headers)
    except ValueError as exc:
        handler._send(400, {"error": str(exc)}, headers=headers)
    except (OSError, sqlite3.Error):
        handler._send(500, {"error": "无法读取或保存本机插件。"}, headers=headers)
