#!/usr/bin/env python3
"""
[INPUT]: 显式启用的本机用量来源及公开版专用的用户配置。
[OUTPUT]: 按来源生成用户自己的统计。没有数据时不填入任何历史数值。
[POS]: 网站监控的可选扩展。面板与本机日志不相加。模型探测须单独开启。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import subprocess
import urllib.request
from urllib.parse import urlsplit
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
CACHE = ROOT / "ai-usage-cache.json"

PUBLIC = Path.home()/".config"/"daily-workbench"/"public"
PANEL_FILE = PUBLIC/"relay-usage.json"
JEV_ENV = PUBLIC/"jev.env"
TOKEN_USAGE = Path(__file__).resolve().parent / "token-usage.py"
OPENER = urllib.request.build_opener()
JEV_REFRESH_HOURS = 6
HTTP_TIMEOUT = 25


def _scope():
    # 同一个工作台目录更换系统用户或来源后，不再复用旧账号数据。
    return [str(Path.home()), *[os.getenv(k) == "1" for k in ("WB_CODEX_USAGE","WB_JEV_PROBE","WB_RELAY_USAGE")],
            *[p.stat().st_mtime_ns if os.getenv(k)=="1" and p.is_file() else None
              for p, k in ((PANEL_FILE,"WB_RELAY_USAGE"), (JEV_ENV,"WB_JEV_PROBE"))]]


JEV_PROBE_QUESTIONS = {
    "intent": {
        "type": "choice",
        "instructions": "这句话的真实意图是什么？",
        "criteria": {"任务": "需要执行动作", "提问": "需要回答", "闲聊": "寒暄"},
    }
}


def now_iso() -> str:
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds")


def _read_cache() -> dict:
    try:
        value = json.loads(CACHE.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) and value.pop("_scope",None)==_scope() else {}
    except (OSError, ValueError):
        return {}


def _section_fresh(cached: dict, key: str, hours: float) -> bool:
    sec = cached.get(key)
    if not isinstance(sec, dict) or sec.get("error"):
        return False
    try:
        gen = dt.datetime.fromisoformat(str(sec.get("checkedAt", "")))
        age = dt.datetime.now(dt.timezone.utc).astimezone(gen.tzinfo) - gen
        return age < dt.timedelta(hours=hours)
    except (ValueError, TypeError):
        return False


def _read_env(path: Path) -> dict:
    out = {}
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
    except OSError:
        pass
    return out


def _jev_probe() -> dict:
    """一次最小 Jev systemone 调用：既验证连通，也取回官方 token 用量。"""
    cfg = _read_env(JEV_ENV)
    key = cfg.get("TYPESAFE_API_KEY", "")
    base = (cfg.get("TYPESAFE_BASE_URL") or "https://api.typesafe.ai").rstrip("/")
    model = cfg.get("TYPESAFE_MODEL") or "jev-latest"
    if not key:
        return {"configured": False, "note": "未找到 TYPESAFE_API_KEY（~/.config/daily-workbench/public/jev.env）"}
    payload = {
        "model": model,
        "state": "工作台每日健康检查：请判断这句示例消息的意图。",
        "questions": JEV_PROBE_QUESTIONS,
    }
    req = urllib.request.Request(
        base + "/v1/systemone", data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + key})
    try:
        resp = OPENER.open(req, timeout=HTTP_TIMEOUT)
        data = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001 - 快照采集不向上抛
        code = getattr(exc, "code", None)
        return {"configured": True, "ok": False, "error": "探测失败，HTTP %s" % (code or "?")}
    usage = data.get("usage") or {}
    return {
        "configured": True, "ok": True,
        "model": data.get("model") or model,
        "requestModel": model,
        "state": "已连通",
        "inputTokens": usage.get("input_tokens"),
        "outputTokens": usage.get("output_tokens"),
        "checkedAt": now_iso(),
    }


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _panel_section() -> dict:
    """只使用当前用户提供的面板、账号、换算比例或手动基线。"""
    try:
        cfg = json.loads(PANEL_FILE.read_text(encoding="utf-8"))
        base = cfg.get("baseline") or {}
        section = {"mode": "baseline", "source":"本机手动记录",
                   **{k:v for k,v in base.items() if k in ("tokens","costUsd","requests","cacheHitRate")
                      and type(v) in (int, float) and v >= 0}}
        if len(section) == 2:
            section = {"mode":"off", "configured":False}
        if not cfg.get("accessToken"):
            return section
        url, user, unit = cfg["url"], str(cfg["userId"]), cfg["quotaPerUsd"]
        parsed = urlsplit(url)
        if not (parsed.scheme=="https" and parsed.hostname and not parsed.username and not parsed.password
                and user.isdigit() and type(unit) in (int,float) and unit > 0):
            return {"error":"请检查面板配置。"}
        req = urllib.request.Request(url, headers={"Authorization":"Bearer "+cfg["accessToken"],"New-Api-User":user})
        with urllib.request.build_opener(_NoRedirect()).open(req, timeout=15) as resp:
            result = json.loads(resp.read(1024*1024))
        data = result["data"] if result.get("success") else {}
        quota, used = data["quota"], data["used_quota"]
        if not all(type(v) in (int, float) for v in (quota,used)):
            raise ValueError
    except (ValueError, OSError, KeyError, TypeError, AttributeError):
        return {"error":"未读取到用户面板，请核对本机配置。"}
    section = {"source":"用户面板", "configured":True}
    section.update({
        "mode": "live", "remainingUsd": round(quota / unit, 2),
        "usedUsd": round(used / unit, 2), "totalUsd": round((quota + used) / unit, 2),
        "checkedAt": now_iso(),
    })
    return section


def _codex_drilldown(cached: dict) -> dict:
    """本机 Codex 会话日志统计（每次监控轮询都重新扫描，保证总量准实时）。"""
    prev = cached.get("codex")
    if not TOKEN_USAGE.exists():
        return {"ok": False, "error": "scripts/tools/token-usage.py 不存在"}
    try:
        proc = subprocess.run(
            [sys.executable, str(TOKEN_USAGE), "--json"], capture_output=True, timeout=120)
        data = json.loads(proc.stdout.decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        if isinstance(prev, dict) and prev.get("totals"):
            out = dict(prev)
            out["error"] = "刷新失败，显示上次统计：%s" % str(exc)[:120]
            return out
        return {"ok": False, "error": str(exc)[:160]}
    totals = data.get("totals") or {}
    return {
        "ok": True, "totals": totals,
        "totalTokens": totals.get("total_tokens"),
        "periods": data.get("periods") or {},
        "sessions": data.get("unique_sessions_counted"),
        "firstDate": data.get("first_session_date"),
        "lastDate": data.get("last_session_date"),
        "checkedAt": now_iso(),
        "scope": "仅本机 Codex 会话日志（面板口径的子集，不与面板相加）",
    }


def build(cached: dict | None = None) -> dict:
    cached = cached or {}
    jev = None
    if os.getenv("WB_JEV_PROBE")=="1":
        jev = _jev_probe() if not _section_fresh(cached, "jev", JEV_REFRESH_HOURS) else cached["jev"]
    return {
        "version": 1,
        "generatedAt": now_iso(),
        "panel": _panel_section() if os.getenv("WB_RELAY_USAGE")=="1" else None,
        "codex": _codex_drilldown(cached) if os.getenv("WB_CODEX_USAGE")=="1" else None,
        "jev": jev,
        "dataPolicy": "按启用项分别统计。本机用量与面板数值不相加。",
    }


def snapshot() -> dict:
    """给 web-monitor.py 的入口。永不抛异常，失败回退上次缓存。"""
    if not any(os.getenv(k)=="1" for k in ("WB_CODEX_USAGE","WB_JEV_PROBE","WB_RELAY_USAGE")):
        return {"notConfigured": True}
    try:
        fresh = build(_read_cache())
        tmp = CACHE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(dict(fresh,_scope=_scope()), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, CACHE)
        return fresh
    except Exception as exc:  # noqa: BLE001 - monitor 主循环不能死
        cached = _read_cache()
        if cached:
            cached = dict(cached)
            cached["error"] = "刷新失败，显示上次快照：%s" % str(exc)[:160]
            return cached
        return {"error": str(exc)[:200]}


if __name__ == "__main__":
    print(json.dumps(snapshot(), ensure_ascii=False, indent=2)[:3000])
