"""
[INPUT]: 受信选题包、已启用的关键词组及两个只读公开采集器。
[OUTPUT]: 返回即时搜索结果，在独立表保存定时计划和按来源去重的近期快照。
[POS]: 宿主负责时钟与网络。不改选题版本、收录状态或创作中心稿件。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
import json
import logging
import re
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from server import standard_collectors as plugins, topic_plugin, topic_store, topic_reddit, topic_youtube

SOURCES = {"reddit": topic_reddit, "youtube": topic_youtube}
_lock = threading.Lock()
_last = {}
_MAX = 60


def _library(db):
    generation, version, _ = topic_plugin.active_release(db)
    if tuple(map(int, version.split("."))) < (1, 3, 0):
        raise topic_store.Disabled("请先升级选题库到 1.3.0。")
    topic_store.initialize(db)
    db.execute("CREATE TABLE IF NOT EXISTS topic_search(id INTEGER PRIMARY KEY,revision INTEGER,jobs TEXT)")
    rules = json.loads(db.execute("SELECT book FROM topic_library WHERE id=1").fetchone()[0])["rules"]
    rev, jobs = db.execute("SELECT revision,jobs FROM topic_search WHERE id=1").fetchone() or (0, "{}")
    return rev, json.loads(jobs), rules, generation


def _allowed(key, job, rules):
    return any(r["enabled"] and job["group"] == r["id"] and key in r["sources"] and
               job["query"] in r["terms"] for r in rules)


def _view(rev, jobs, rules, generation):
    state = {}
    for key, job in jobs.items():
        active = _allowed(key, job, rules)
        state[key] = {**job, "paused": not active, "rows": job["rows"] if active else []}
    return {"generation": generation, "revision": rev, "jobs": state, "versions": {k: m.VERSION for k, m in SOURCES.items()}}


def status():
    with plugins.database() as db:
        return _view(*_library(db))


def _save(db, rev, jobs):
    db.execute("INSERT OR REPLACE INTO topic_search VALUES(1,?,?)", (rev+1, topic_store.encode(jobs)))


def _fetch(key, query):
    try:
        entries = SOURCES[key].fetch(query)
        rows = [{**e, "query": query, "fetched": int(time.time())} for e in entries]
        return {"rows": rows, "error": ""}
    except FileNotFoundError:
        message = "未找到 Ego Lite" if key == "reddit" else "未找到 yt-dlp"
    except subprocess.TimeoutExpired:
        message = "读取超时"
    except Exception:
        message = "公开页面暂不可读，请检查 Ego Lite" if key == "reddit" else "暂时无法获取视频列表"
    return {"rows": [], "error": message}


def _collect(queries):
    # 远程等待期间不持有 SQLite 事务，一个来源报错不影响另一个来源。
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = {k:pool.submit(_fetch, k, q) for k, q in queries.items()}
        return {k:f.result() for k, f in futures.items()}


def _scheduled(rev, jobs, rules, generation, now):
    queries = {k:j["query"] for k,j in jobs.items() if j["next"] <= now and _allowed(k, j, rules)}
    if not queries:
        return _view(rev, jobs, rules, generation)
    results = _collect(queries)
    with plugins.database() as db:
        db.execute("BEGIN IMMEDIATE")
        version, saved, current, active = _library(db)
        if version != rev or active != generation:
            return _view(version, saved, current, active)
        for key, result in results.items():
            job = saved[key]
            if not _allowed(key, job, current):
                continue
            job.update(last=now, error=result["error"], added=0, next=now+job["hours"]*3600)
            if result["error"]:
                continue
            old = {e["key"]:e for e in job["rows"]}
            new = {e["key"]:e for e in result["rows"]}
            job.update(success=now, added=len(new.keys()-old.keys()))
            job["rows"] = list(new.values())+[v for k,v in old.items() if k not in new]
            job["rows"] = job["rows"][:_MAX]
        _save(db, rev, saved)
        return _view(rev+1, saved, current, active)


def _sources(body):
    keys = body.get("sources")
    if (not isinstance(keys, list) or not 1 <= len(keys) <= 2 or
            not all(isinstance(k, str) and k in SOURCES for k in keys) or len(keys) != len(set(keys))):
        raise ValueError("请选择 Reddit 或 YouTube。")
    return keys


def _query(q):
    if not isinstance(q, str) or not 1 <= len(q.strip()) <= 100 or re.search(r"[\x00-\x1f\x7f]", q):
        raise ValueError("请输入 1 到 100 字的公开搜索词。")
    return q.strip()


def _configure(body, keys):
    hours = body.get("hours")
    if type(hours) is not int or hours not in (0, 6, 12, 24):
        raise ValueError("请选择采集间隔。")
    with plugins.database() as db:
        db.execute("BEGIN IMMEDIATE")
        rev, jobs, rules, generation = _library(db)
        if type(body.get("revision")) is not int or body["revision"] != rev:
            raise topic_store.Conflict("采集计划已更新，请刷新后重试。")
        for key in keys:
            if not hours:
                jobs.pop(key, None)
                continue
            query = _query(body.get("query"))
            job = dict(group=body.get("group"), query=query, hours=hours, next=0, last=0,
                       success=0, added=0, error="", rows=[])
            if not _allowed(key, job, rules):
                raise ValueError("请选用已启用分组中的词，并检查该组的匹配来源。")
            prior = jobs.get(key)
            if prior and (prior["query"], prior["group"]) == (query, job["group"]):
                job = {**prior, "hours": hours, "next": prior["last"]+hours*3600 if prior["last"] else 0}
            jobs[key] = job
        _save(db, rev, jobs)
        return rev+1, jobs, rules, generation


def execute(body):
    if not isinstance(body, dict) or body.get("action") not in ("search", "schedule"):
        raise ValueError("不支持的搜索操作。")
    keys = _sources(body)
    if not _lock.acquire(False):
        raise topic_store.Conflict("已有搜索在运行，请稍后再试。")
    try:
        if body["action"] == "schedule":
            state = _configure(body, keys)
            return _scheduled(*state, int(time.time())) if body.get("hours") else _view(*state)
        query = _query(body.get("query"))
        initial = status()
        if any(time.monotonic()-_last.get(k, -100) < 8 for k in keys):
            raise topic_store.Conflict("请稍等几秒再搜索。")
        _last.update(dict.fromkeys(keys, time.monotonic()))
        result = _collect(dict.fromkeys(keys, query))
        current = status()
        if initial["generation"] != current["generation"]:
            raise topic_store.Conflict("插件状态已变化，请重试。")
        return {**current, "manual": result, "query": query}
    finally:
        _lock.release()


def tick():
    if not _lock.acquire(False):
        return
    try:
        now = int(time.time())
        with plugins.database() as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='topic_search'").fetchone():
                return
            # 未到期时不读取可能含图片的整份选题库。
            row = db.execute("SELECT jobs FROM topic_search WHERE id=1").fetchone()
            if not row or not any(j["next"] <= now for j in json.loads(row[0]).values()):
                return
            state = _library(db)
        return _scheduled(*state, now)
    except topic_store.Disabled:
        return
    finally:
        _lock.release()


def start():
    # 常驻服务重启后按上次到期时间补一次，不追补睡眠期间的每个周期。
    def loop():
        while True:
            time.sleep(60)
            try:
                tick()
            except Exception as exc:
                logging.warning("定时选题采集延后：%s", type(exc).__name__)
    threading.Thread(target=loop, name="topic-search", daemon=True).start()
