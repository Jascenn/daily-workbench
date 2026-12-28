"""
[INPUT]: 依赖工作台会话鉴权、标准采集包、选题库与公开搜索、AI 写作、协作、返工和工作流工具。
[OUTPUT]: 分别列出可安装插件和只读配套插件，处理同源的目录刷新、安装、站点和本机起步设置。
[POS]: 插件设置专用本机 HTTP 路由，区分证书与网络错误。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
import json
import sqlite3
import ssl
from urllib.error import URLError
from urllib.parse import urlparse
from server import topic_plugin, topic_store, workflow_plugin, collab_plugin, rework, rework_plugin
from server import standard_collectors as packages, writing_plugin, writing_drafts


FLOW = "/api/plugins/workflows"
COLLAB = "/api/plugins/collab"
REWORK = "/api/plugins/rework"
WRITING = "/api/plugins/writing"
DRAFTS = WRITING + "/drafts"
LOCAL = "/api/plugins/local"
WEB = "/api/plugins/web-monitor"
TOOLS = {WEB, LOCAL, FLOW, COLLAB, REWORK, WRITING, DRAFTS}
TOPIC = "/api/plugins/topics"
LIBRARY = TOPIC + "/library"
SEARCH = TOPIC + "/search"
DISCOVERY = TOPIC + "/discovery"
RUN = TOPIC + "/page"


def handle_topic(handler, path, body, headers):
    if path == TOPIC:
        return topic_plugin.change(body) if body is not None else topic_plugin.status()
    if path == LIBRARY:
        return topic_store.library(body)
    if path == RUN and body is None:
        with packages.database() as db:
            blob = topic_plugin.active(db)
        # 页面只作为文本读取。浏览器校验摘要后在独立源沙箱内渲染。
        headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
        handler._send(200, blob, "text/plain; charset=utf-8", headers=headers)
        return None
    if path == SEARCH:
        from server import topic_search
        return topic_search.execute(body) if body is not None else topic_search.status()
    if path == DISCOVERY:
        from server import topic_discovery
        if body is not None and body != {"action":"read-x-replies"}:
            raise ValueError("未知推荐操作。")
        return topic_discovery.discover(fetch=body is not None)
    raise ValueError("未知选题入口。")


def handle(handler, *, write=False):
    headers = {"Cache-Control": "no-store"}
    if not handler._authorized():
        handler._send(401, {"error": "请先登录本地工作台。"}, headers=headers)
        return
    path = urlparse(handler.path).path
    topic = path.startswith(TOPIC)
    data = None
    try:
        if write:
            host = "http://" + handler.headers["Host"]
            if handler.headers.get_content_type() != "application/json" or handler.headers.get("Origin", "" if topic or path in TOOLS else host) != host:
                handler._send(403, {"error": "请从本机插件设置操作。"})
                return
            size = int(handler.headers.get("Content-Length", "0"))
            limit = {WEB: 32768, LOCAL: 32768, WRITING: 65536, DRAFTS: 3_000_000, REWORK: 65536, COLLAB: 65536, FLOW: 65536, LIBRARY: topic_store.LIMIT + 65536, TOPIC: 2*1024*1024}.get(path, 2048)
            if not 0 < size <= limit:
                raise ValueError("请求大小无效。")
            data = json.loads(handler.rfile.read(size))
            if not isinstance(data, dict) or not isinstance(data.get("action"), str):
                raise ValueError("插件操作无效。")
        if path in TOOLS:
            if path == WEB:
                from server import web_sources
                result = web_sources.handle(data)
            elif path == LOCAL:
                from server import plugin_guide
                result = plugin_guide.handle(data)
            elif path == WRITING:
                result = writing_plugin.change(data) if write else writing_plugin.status()
            elif path == DRAFTS:
                result = writing_drafts.handle(data)
            elif path == REWORK:
                result = rework.change_plugin(data) if write else rework.plugin_info()
            elif path == COLLAB:
                result = rework.change_collab(data) if write else collab_plugin.status()
                result["rework"] = rework.plugin_info()
            else:
                result = workflow_plugin.change(data) if write else workflow_plugin.status()
            handler._send(200, result, headers=headers)
            return
        if topic:
            result = handle_topic(handler, path, data, headers)
            if result is not None:
                handler._send(200, result, headers=headers)
            return
        if write:
            if data["action"] == "refresh":
                packages.refresh_catalog()
            elif isinstance(data.get("id"), str):
                packages.change(data["id"], data["action"])
            else:
                raise ValueError("请指定插件。")
        items = packages.inventory() + [topic_plugin.status(), workflow_plugin.status(), collab_plugin.status(), rework.plugin_info(), writing_plugin.status()]
        companions = [m for m in packages.companions() if m["id"] not in {"topics", "workflows", "ai-collab", "ai-rework", "ai-writing"}]
        handler._send(200, {"items": items, "companions": companions}, headers=headers)
    except (writing_plugin.Conflict, topic_store.Conflict, workflow_plugin.Conflict, collab_plugin.Conflict, rework.Conflict, rework_plugin.Conflict) as exc:
        handler._send(409, {"error":str(exc)}, headers=headers)
    except rework_plugin.Inactive:
        handler._send(403, {"error": "请先启用返工记录并选择独立记录或 AI 协作。"}, headers=headers)
    except (topic_store.Disabled, writing_plugin.Inactive) as exc:
        handler._send(403, {"error":str(exc)}, headers=headers)
    except (UnicodeError, RecursionError, json.JSONDecodeError, TypeError):
        handler._send(400, {"error":"插件文件或请求格式不正确。"}, headers=headers)
    except (URLError, TimeoutError, ssl.SSLError) as exc:
        if isinstance(getattr(exc, "reason", exc), ssl.SSLCertVerificationError):
            handler._send(502, {"error": "HTTPS 证书验证失败。请在「更多 → 新手教程」检查证书和本机时间。"}, headers=headers)
            return
        handler._send(502, {"error": "暂时无法连接官方插件库，请检查 GitHub 连接后再试。"}, headers=headers)
    except ValueError as exc:
        handler._send(400, {"error": str(exc)}, headers=headers)
    except (OSError, sqlite3.Error):
        handler._send(500, {"error": "无法读取或保存本机插件。"}, headers=headers)
