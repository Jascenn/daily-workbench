"""
[INPUT]: 独立记录或协作开关、工作台鉴权、rework_plugin 安装副本、私有记录与本机纠正候选。
[OUTPUT]: handle_rework 提供 GET/POST /api/rework。change_plugin 串行切换插件，start_scanner 启动增量扫描。
[POS]: 串行写入返工记录、审核结果和扫描进度。候选不参与统计。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import sqlite3
import threading
import time
from pathlib import Path

from server import collab_plugin, rework_plugin as plugin
from server.rework_scan import already_logged, collect, quote_index

_LOCK = threading.RLock()
_CANCEL = threading.Event()
_SCAN = threading.Lock()
INTERVAL = 6 * 3600


class Conflict(Exception):
    pass


def _path():
    return Path.home() / ".config" / "daily-workbench" / "public" / "rework" / "records.json"


def _load():
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"rows": [], "revision": 0, "candidates": [], "enabled": False,
                "scan": {}, "cursors": {}, "decisions": {}}
    if not isinstance(data, dict) or not {"rows", "revision", "candidates", "enabled", "scan",
                                          "cursors", "decisions"} <= data.keys():
        raise OSError("返工库结构异常")
    return data


def _atomic(path, content):
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(content)
        f.flush()
        os.fsync(fd)
    os.replace(tmp, path)


def _persist(data, backup=True):
    path = _path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
    if backup and path.exists():
        _atomic(path.with_name("previous.json"), path.read_bytes())
    _atomic(path, payload)


def _view(data):
    return {key: data[key] for key in ("rows", "revision", "candidates", "enabled", "scan")}


def _validate(rows):
    def valid(s, limit):
        return isinstance(s, str) and 0 < len(s) <= limit and s.strip()

    seen = set()
    if not isinstance(rows, list) or len(rows) > 2500:
        raise ValueError("问题列表格式错误。")
    for row in rows:
        if (not isinstance(row, dict) or set(row) - {"title", "id", "desc", "project", "rule", "events", "archived"}
                or not valid(row.get("id"), 64) or not re.fullmatch(r"[\w-]+", row["id"], re.ASCII)
                or row["id"] in seen or type(row.get("archived", False)) is not bool
                or not all(valid(row.get(k), n) for k, n in
                           (("title", 60), ("project", 28), ("rule", 600), ("desc", 1000)))
                or not isinstance(row.get("events"), list) or not row["events"]):
            raise ValueError("请核对编号、项目、说明和检查项。")
        seen.add(row["id"])
        prev, ruled = "", False
        for ev in row["events"]:
            if not isinstance(ev, list) or len(ev) not in (3, 4):
                raise ValueError("时间线格式错误。")
            kind, day, note = ev[:3]
            if (kind not in ("fail", "pass", "rule", "edit") or not prev and kind != "fail"
                    or kind == "pass" and not ruled or not valid(note, 1500)
                    or len(ev) == 4 and ev[3] != "" and not valid(ev[3], 400)
                    or not valid(day, 10) or day < prev or day > dt.date.today().isoformat()
                    or dt.date.fromisoformat(day).isoformat() != day):
                raise ValueError("请核对事件内容、顺序、日期与规则落实情况。")
            if kind in ("edit", "rule"):
                ruled = kind == "rule"
            prev = day


def change_collab(body):
    # 与切换返工包共用锁。扫描中的写入必须先通过取消检查。
    with _LOCK:
        collab_plugin.change(body)
        _CANCEL.set()
        return collab_plugin.status()


def _weekly_view(data):
    # 单开周报只提供作图所需字段，隐藏候选、原话、检查项和事件备注。
    rows = [dict(id=r["id"], title=r["title"], project=r["project"],
                 events=[event[:2] for event in r["events"]]) for r in data["rows"]]
    return {"rows": rows, "revision": data["revision"], "scan": {}, "candidates": [], "enabled": False}


def _can_record():
    return plugin.standalone() or collab_plugin.allowed("rework")


def plugin_info():
    with _LOCK:
        info = plugin.status()
        if info["enabled"] and _can_record():
            try:
                data = _load()
                info.update(auto=data["enabled"], revision=data["revision"])
            except (OSError, ValueError):
                pass  # 记录异常时仍允许停用插件。
        return info


def change_plugin(body):
    body = plugin.prepare(body)
    with _LOCK:
        if body.get("action") == "auto":
            gen, _ = plugin.active()
            if type(body.get("generation")) is not int or body["generation"] != gen:
                raise Conflict("插件已变化，请刷新。")
            update(body)
        else:
            if body.get("action") == "toggle":
                body = dict(body, standalone=not collab_plugin.status()["installed"])
            plugin.change(body)
            _CANCEL.set()
        return plugin_info()


def scan(auto=False, expected=None):
    if not _SCAN.acquire(blocking=False):
        raise Conflict("正在扫描，请稍后刷新。")
    try:
        with _LOCK:
            try:
                if not _can_record():
                    raise plugin.Inactive
                generation, package = plugin.active()
            except plugin.Inactive:
                if auto:
                    return
                raise
            if expected is not None and expected != generation:
                raise Conflict("返工插件已切换，请刷新后重试。")
            _CANCEL.clear()
            data = _load()
            if auto and (not data["enabled"] or
                         time.time() - data.get("lastRun", 0) < INTERVAL):
                return
        result = collect(data["cursors"], package=package, cancel=_CANCEL)
        with _LOCK:
            if result is None or _CANCEL.is_set() or not _can_record() or generation != plugin.active()[0]:
                if auto:
                    return
                raise Conflict("插件或采集设置已变化，已取消本次扫描。")
            found, cursors, stats = result
            current = _load()
            if auto and not current["enabled"]:
                return
            quotes = quote_index(current["rows"])
            pending = {item["id"]: item for item in current["candidates"]}
            for item in found:
                if item["id"] not in current["decisions"] and not already_logged(item, quotes):
                    pending.setdefault(item["id"], item)
            stats["added"] = len(pending) - len(current["candidates"])
            current.update(scan=stats, lastRun=time.time(), cursors=cursors,
                           candidates=sorted(pending.values(), key=lambda x: x["date"], reverse=True))
            _persist(current, backup=False)
            return dict(_view(current), generation=generation)
    finally:
        _SCAN.release()


def update(body):
    action = body.get("action")
    if action == "scan":
        return scan(expected=body.get("generation"))
    with _LOCK:
        if not _can_record():
            raise plugin.Inactive
        gen, _ = plugin.active()
        if body.get("generation", gen) != gen:
            raise Conflict("返工插件已切换，请刷新后重试。")
        data = _load()
        if type(body.get("revision")) is not int or body["revision"] != data["revision"]:
            raise Conflict("其他窗口已更新。刷新后再试，当前修改未覆盖原记录。")
        if action == "auto" and type(body.get("enabled")) is bool:
            data["enabled"] = body["enabled"]
            if not data["enabled"]:
                _CANCEL.set()
        elif action in ("save", "ignore", "undo"):
            if action != "ignore":
                _validate(body.get("rows"))
                data["rows"] = body["rows"]
            key = body.get("candidateId")
            if key or action == "ignore":
                if action == "undo":
                    item = data.get("lastCandidate")
                    if not item or item["id"] != key:
                        raise Conflict("不能撤销这条候选，请刷新。")
                    data["decisions"].pop(key, None)
                    data["candidates"].insert(0, item)
                    data.pop("lastCandidate")
                else:
                    item = next((i for i in data["candidates"] if i["id"] == key), None)
                    if not item:
                        raise Conflict("这条候选已处理，请刷新。")
                    data["candidates"].remove(item)
                    data["decisions"][key] = action
                    data["lastCandidate"] = item
            else:
                data.pop("lastCandidate", None)
        else:
            raise ValueError("无法识别操作。")
        data["revision"] += 1
        _persist(data)
        return dict(_view(_load()), generation=gen)


def handle_rework(handler, write):
    if not handler._authorized():
        return handler._send(401, {"error": "请先登录本机工作台。"}, headers={"Cache-Control": "no-store"})
    try:
        if write:
            origin = handler.headers.get("Origin")
            if origin != "http://" + handler.headers.get("Host", ""):
                return handler._send(403, {"error": "请从本机工作台提交。"})
            if handler.headers.get_content_type() != "application/json":
                return handler._send(415, {"error": "仅支持 JSON。"})
            size = int(handler.headers.get("Content-Length", "0"))
            if not 0 < size <= 12_100_000:
                raise ValueError("请求大小无效。")
            body = json.loads(handler.rfile.read(size))
            if not isinstance(body, dict):
                raise ValueError("请求格式错误。")
            answer = update(body)
        else:
            with _LOCK:
                generation, package = plugin.active()
                if _can_record():
                    answer = _view(_load())
                    answer.update(example=package["example"], generation=generation, weeklyOnly=False)
                elif collab_plugin.allowed("weekly"):
                    answer = dict(_weekly_view(_load()), generation=generation, weeklyOnly=True)
                else:
                    raise plugin.Inactive
        handler._send(200, answer, headers={"Cache-Control": "no-store"})
    except plugin.Inactive:
        handler._send(403, {"error": "AI 返工记录未启用。", "disabled": True}, headers={"Cache-Control": "no-store"})
    except Conflict as exc:
        handler._send(409, {"error": str(exc)})
    except (OSError, sqlite3.Error):
        handler._send(500, {"error": "本机返工库读写异常，请核对私有目录和备份。"})
    except (ValueError, TypeError, RecursionError):
        handler._send(400, {"error": "请检查记录格式、事件顺序与日期。"})


def start_scanner():
    def run():
        while True:
            try:
                scan(auto=True)
            except (OSError, sqlite3.Error, plugin.Inactive, Conflict, ValueError):
                print("返工候选扫描未完成，稍后重试。", flush=True)
            time.sleep(300)
    threading.Thread(target=run, name="rework-scan", daemon=True).start()
