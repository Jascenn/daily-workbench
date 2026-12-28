"""
[INPUT]: 工作台会话、协作分项和用户显式配置的中枢地址与凭据。
[OUTPUT]: 只读任务与交接。单开分析时去掉任务、说明和回执原文。
[POS]: /api/memory-hub 只调用 list_tasks 和 get_handoffs，不探测其他应用配置。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
from __future__ import annotations

import datetime
import http.client
import json
import os
import re
import sqlite3
from typing import Any
from urllib.parse import urlsplit

from server import collab_plugin

_STATUS_ORDER = {"claimed": 0, "open": 1, "done": 2}
_TASK_PHASES = {"open", "claimed", "running", "verifying", "blocked", "failed",
                "awaiting_approval", "verified", "completed", "duplicate", "done"}

def _call(endpoint, token, method, arguments):
    # 只向显式配置的地址发请求。不跟随重定向，不把凭据带到其他主机。
    cls = http.client.HTTPSConnection if endpoint.scheme == "https" else http.client.HTTPConnection
    conn = cls(endpoint.hostname, endpoint.port, timeout=10)
    payload = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
               "params": {"name": method, "arguments": arguments}}
    headers = {"Content-Type": "application/json", "Accept": "application/json",
               "Authorization": "Bearer " + token}
    try:
        conn.request("POST", endpoint.path or "/", json.dumps(payload), headers)
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError("中枢请求失败")
        raw = response.read(2_097_153)
        if len(raw) > 2_097_152:
            raise ValueError("中枢响应超过限制")
        result = json.loads(raw)["result"]
        if result.get("isError"):
            raise ValueError("中枢读取失败")
        items = json.loads(result["content"][0]["text"])
        if not isinstance(items, list):
            raise ValueError("任务清单格式无效")
        return items
    finally:
        conn.close()


def read_board():
    url = os.environ.get("AGENT_MEMORY_HUB_URL", "").strip()
    token = os.environ.get("AGENT_MEMORY_HUB_TOKEN", "").strip()
    if not url or not token:
        return None
    endpoint = urlsplit(url)
    local = endpoint.scheme == "http" and endpoint.hostname in ("127.0.0.1", "localhost", "::1")
    if (not endpoint.hostname or endpoint.username is not None or endpoint.query or endpoint.fragment
            or (endpoint.scheme != "https" and not local)):
        raise ValueError("中枢地址无效")
    token = re.sub(r"(?i)^bearer\s+", "", token)
    tasks = _call(endpoint, token, "list_tasks", {})
    handoffs = _call(endpoint, token, "get_handoffs", {"limit": 10})
    return tasks, handoffs


def _normalize_task(item: Any) -> dict[str, Any] | None:
    if not isinstance(item, dict):
        return None
    # 保留中枢原始状态。未识别的阶段禁止当成新派单。
    raw = str(item.get("status") or "").strip().lower()
    status = raw if raw in _TASK_PHASES else "unknown"
    phase = str(item.get("phase") or status).strip().lower()
    task = {
        "phase": phase if phase in _TASK_PHASES else "unknown",
        "id": str(item.get("id") or ""),
        "title": str(item.get("title") or "(未命名任务)"),
        "detail": str(item.get("detail") or ""),
        "assignee": str(item.get("assignee") or ""),
        "status": status,
        "createdBy": str(item.get("created_by") or ""),
        "result": str(item.get("result") or ""),
        "createdAt": str(item.get("created_at") or ""),
        "updatedAt": str(item.get("updated_at") or ""),
    }

    # 只转发约定的字段。缺测与明确上报的 0 分开，验收轮次不等于重试次数。
    for key, alias in (("retry_count", "retryCount"), ("human_interventions", "humanInterventions")):
        value = item.get(key, item.get(alias))
        if type(value) is int and 0 <= value <= 1_000_000:
            task[alias] = value
    for key, alias in (("failure_reason", "failureReason"), ("evidence", "evidence"),
                       ("verified_at", "verifiedAt"), ("acceptance", "acceptance")):
        value = item.get(key, item.get(alias))
        if isinstance(value, str) and value.strip():
            task[alias] = value.strip()[:1500]
    history = item.get("retry_history", item.get("retryHistory"))
    if isinstance(history, list):
        task["retryHistory"] = [
            {k: row[k][:400] for k in ("at", "reason", "result") if isinstance(row.get(k), str)}
            for row in history[-30:] if isinstance(row, dict) and any(
                isinstance(row.get(k), str) and row[k].strip() for k in ("at", "reason", "result"))
        ]
    return task


def _normalize_handoff(item: Any) -> dict[str, Any] | None:
    if not isinstance(item, dict):
        return None
    return {
        "id": str(item.get("id") or ""),
        "fromAgent": str(item.get("from_agent") or ""),
        "toAgent": str(item.get("to_agent") or ""),
        "summary": str(item.get("summary") or ""),
        "refs": str(item.get("refs") or ""),
        "createdAt": str(item.get("created_at") or ""),
    }


def _sort_tasks(tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    # 三态排序保留旧接口顺序。验收结论由前端按回执单独判定。
    by_time = sorted(tasks, key=lambda t: t.get("updatedAt") or t.get("createdAt") or "", reverse=True)
    return sorted(by_time, key=lambda t: _STATUS_ORDER.get(t.get("status", "open"), 9))


def _metrics(t):
    # 保留旧回执的分类信号，不把标题、结果正文或证据送进分析页。
    row = {k: t[k] for k in ("phase", "updatedAt", "verifiedAt", "retryCount", "humanInterventions") if k in t}
    if t["phase"] in ("done", "verified", "completed"):
        result = t["result"].strip()
        if re.match(r"^hub-watcher\s+自动执行失败(?:[（(:：\s]|$)", result):
            row["phase"] = "failed"
        elif re.match(r"^(?:重复单作废[：:]|为\s*task_[\w-]+\s*的重复派单)", result):
            row["phase"] = "duplicate"
        elif t.get("evidence"):
            row["hasEvidence"] = True
    return row


def board(source, receipts):
    if source is None:
        return dict(ok=True, configured=False, tasks=[], handoffs=[])
    tasks = _sort_tasks([t for t in map(_normalize_task, source[0]) if t])
    handoffs = [h for h in map(_normalize_handoff, source[1]) if h]
    handoffs.sort(key=lambda h: h["createdAt"], reverse=True)
    if not receipts:
        tasks = [_metrics(t) for t in tasks]
        handoffs = [{k: h[k] for k in ("fromAgent", "toAgent")} for h in handoffs]
    return dict(ok=True, configured=True, tasks=tasks, handoffs=handoffs,
                fetchedAt=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"))


def handle(handler):
    def reply(code, data):
        return handler._send(code, data, headers={"Cache-Control": "private, no-store"})

    if not handler._authorized():
        return reply(401, {"error": "请先登录工作台。"})
    try:
        state = collab_plugin.status()
        flags = state["flags"]
        receipts = flags["ai-collab-receipts"]
        if not state["enabled"] or not (receipts or flags["ai-collab-analysis"]):
            return reply(403, {"error": "协作读取已停用。"})
        result = board(read_board(), receipts)
        if collab_plugin.status()["generation"] != state["generation"]:
            return reply(409, {"error": "协作设置已更新，请重新读取。"})
        result["generation"] = state["generation"]
        return reply(200, result)
    except (ValueError, KeyError, IndexError, AttributeError, TypeError, RecursionError,
            sqlite3.Error, OSError, http.client.HTTPException):
        return reply(503, {"error": "未能读取协作记录，请检查中枢连接和权限。"})
