#!/usr/bin/env python3
"""
[INPUT]: 公开版网站设置、选填的扩展来源和本机旧快照。
[OUTPUT]: 构建 web-presence.json，只复用来源一致的站点、RSS 和搜索数据。
[POS]: 由同步脚本调用。--sites-only 跳过所有附加来源。各来源默认关闭，空配置不执行采集。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
from __future__ import annotations

import datetime as dt
import json
import http.client
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit
from email.utils import parsedate_to_datetime
from pathlib import Path
from xml.etree import ElementTree as ET


def _gsc_section(props) -> dict | None:
    """Google Search Console 每日快照（服务账号，只读）。

    数据由 scripts/tools/gsc.py 拉取并缓存（最多 20 小时刷新一次）；密钥配好之前
    返回 notConfigured 提示，页面据此显示接入指引。永不抛异常。"""
    try:
        from gsc import gsc_snapshot
        return gsc_snapshot(props)
    except Exception as exc:  # noqa: BLE001 - 监控主循环不能死
        return {"error": "GSC 模块加载失败：%s" % str(exc)[:160], "sites": []}


def _words_section() -> dict | None:
    """新词雷达每周新词快照。

    数据由 scripts/sync/words.py 拉取雷达站 words.json 并缓存（最多 6 小时刷新
    一次）；用 words-seen.json 记录已提醒的周，有新周才报一次。永不抛异常。"""
    try:
        from words import words_snapshot
        return words_snapshot()
    except Exception as exc:  # noqa: BLE001 - 监控主循环不能死
        return {"error": "新词模块加载失败：%s" % str(exc)[:160], "isNew": False}


def _ai_usage_section() -> dict | None:
    """AI 用量快照：本机 Codex 日志统计 + Jev 模型连通性探测。

    数据由 scripts/tools/ai_usage.py 拉取并缓存（Jev 6 小时一次，启用本机统计后每轮扫描）。
    永不抛异常。"""
    try:
        from ai_usage import snapshot
        return snapshot()
    except Exception as exc:  # noqa: BLE001 - 监控主循环不能死
        return {"error": "AI 用量模块加载失败：%s" % str(exc)[:160]}


ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
from server import web_sources
from server.article import _SafeArticleRedirectHandler, _validate_article_url
TOOLS_DIR = ROOT / "scripts" / "tools"
# launchd 直接执行 scripts/sync/web-monitor.py 时，sys.path 只有脚本目录；
# GSC 与 AI 用量模块在 scripts/tools，显式加入后才能按模块名导入。
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))
OUT = ROOT / "web-presence.json"
USER_AGENT = "DailyWorkbenchMonitor/1.0"


def now_iso() -> str:
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds")


def web_get(url, timeout=20, body_limit=2_000_000, proxy=None):
    # 复用站内阅读的公网校验，跳转也逐次检查。只有显式配置的代理才用来复检。
    result = dict(url=url, finalUrl=url, status=None, latencyMs=None, contentType="", state="down", error="")
    try:
        req = urllib.request.Request(_validate_article_url(url), headers={"User-Agent": USER_AGENT})
        handlers = [_SafeArticleRedirectHandler()]
        if proxy:
            handlers.append(urllib.request.ProxyHandler({"http":proxy, "https":proxy}))
        start = time.monotonic()
        with urllib.request.build_opener(*handlers).open(req, timeout=timeout) as response:
            body = response.read(body_limit)
            ms = round((time.monotonic()-start)*1000)
            result.update(status=response.status, latencyMs=ms, contentType=response.headers.get("Content-Type", ""),
                          finalUrl=response.geturl().split("?",1)[0].split("#",1)[0], state="slow" if ms>=5000 else "ok")
            return result, body
    except urllib.error.HTTPError as exc:
        result.update(status=exc.code, error="站点返回错误")
    except (OSError, ValueError, http.client.HTTPException):
        result.update(error="无法连接或地址不符合公网要求")
    return result, b""


def parse_rss(body: bytes) -> tuple[dict[str, object] | None, int]:
    if not body:
        return None, 0
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        return None, 0
    items = root.findall("./channel/item")
    if not items:
        return None, 0
    item = items[0]
    published_raw = (item.findtext("pubDate") or "").strip()
    try:
        published = parsedate_to_datetime(published_raw).astimezone(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds")
    except (TypeError, ValueError):
        published = published_raw or None
    return ({
        "title": (item.findtext("title") or "未命名文章").strip(),
        "url": (item.findtext("link") or "").strip(),
        "publishedAt": published,
    }, len(items))


def analytics_config():
    folder = os.getenv("WB_BLOG_REPO", "").strip()
    if not folder:
        return {}
    try:
        config = json.loads((Path(folder).expanduser()/"vercel.json").read_text(encoding="utf-8"))
        cron = next((x for x in config.get("crons", []) if x.get("path") == "/api/cron/analytics"), None)
        schedule = cron.get("schedule") if cron else None
    except (OSError, ValueError, TypeError, AttributeError):
        schedule = None
    return {"schedule": schedule, "valuesAvailable": False,
            "cadenceLabel": "已找到定时计划" if schedule else "未找到定时计划",
            "note": "当前只检查了计划配置。访问量以实际回读为准。"}


def notion_daily_visitors(days: int = 7):
    source = os.getenv("WB_VISITORS_DS", "").strip()
    cli = shutil.which("ntn") if source and re.fullmatch(r"[a-fA-F0-9]{32}|[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}", source) else None
    if not cli:
        return None
    try:
        proc = subprocess.run(
            [cli, "api", f"/v1/data_sources/{source}/query", "-X", "POST", "-d", json.dumps({
                "page_size": days,
                "sorts": [{"property": "日期", "direction": "descending"}],
            })],
            capture_output=True, text=True, timeout=30, check=True,
        )
        payload = json.loads((proc.stdout or "").strip() or "{}")
        rows = [r for r in payload.get("results", []) if isinstance(r, dict)]
    except (OSError, ValueError, TypeError, AttributeError, subprocess.SubprocessError):
        return None
    daily = []
    for row in rows:
        props = row.get("properties", {})

        def num(key: str) -> int | None:
            value = props.get(key, {}).get("number")
            return int(value) if isinstance(value, (int, float)) else None

        date = (props.get("日期", {}).get("date") or {}).get("start")
        if not date:
            continue
        daily.append({
            "date": date,
            "pageviews": num("浏览量"),
            "visitors": num("访客"),
            "visits": num("会话"),
            "topPage": (props.get("热门页面", {}).get("rich_text") or [{}])[0].get("plain_text"),
        })
    if not daily:
        return None
    last7 = daily[:7]
    total = sum(int(r["pageviews"] or 0) for r in last7)
    return {
        "latest": daily[0],
        "last7Pageviews": total,
        "days": last7,
        "asOf": daily[0]["date"],
        "source": "Notion 每日访问数据",
    }

def build(sites_only=False, expected=None) -> dict[str, object]:
    cfg = web_sources.load()
    scope = web_sources.scope(cfg)
    if expected and scope != expected:
        raise ValueError("来源已切换")
    old = web_sources.current(OUT)
    old_sites = {site.get("url"): site for site in old.get("sites", []) if isinstance(site, dict)}
    sites = []
    proxy = os.getenv("WB_WEB_FALLBACK_PROXY", "").strip()
    for url in cfg["sites"]:
        ident = web_sources.digest(url)[:16]
        name = urlsplit(url).netloc+urlsplit(url).path.rstrip("/")
        check, _ = web_get(url, timeout=20, body_limit=65536)
        prior = old_sites.get(url, {})
        transport_failure = check["state"] == "down" and not check.get("status")
        failures = int(prior.get("consecutiveFailures") or 0) + 1 if transport_failure else 0
        if transport_failure and failures < 2:
            check["state"] = "checking"
        if proxy and transport_failure and failures >= 2:
            proxy_check, _ = web_get(url, timeout=15, body_limit=65536, proxy=proxy)
            if proxy_check["state"] in {"ok", "slow"}:
                check = {**proxy_check, "id": ident, "name": name, "checkedAt": now_iso(),
                         "consecutiveFailures": 0, "viaProxy": True}
                failures = 0
        check["consecutiveFailures"] = failures
        check.update({"id": ident, "name": name, "checkedAt": now_iso()})
        sites.append(check)

    rss = cfg["rss"]
    blog, latest = {}, None
    if rss:
        rss_check, rss_body = web_get(rss, timeout=25)
        if proxy and rss_check["state"] == "down" and not rss_check.get("status"):
            proxy_rss, proxy_body = web_get(rss, timeout=20, proxy=proxy)
            if proxy_rss["state"] in {"ok", "slow"} and proxy_body:
                rss_check, rss_body = proxy_rss, proxy_body
        latest, item_count = parse_rss(rss_body)
        previous_blog = old.get("blog") if isinstance(old.get("blog"), dict) else {}
        if previous_blog.get("feedUrl") != rss:
            previous_blog = {}
        previous_latest = previous_blog.get("latest") if isinstance(previous_blog.get("latest"), dict) else None
        used_previous = latest is None and previous_latest is not None
        if used_previous:
            latest = previous_latest
        previous_url = str((previous_latest or {}).get("url") or "")
        latest_url = str((latest or {}).get("url") or "")
        blog = {
            "feedUrl": rss,
            "state": "ok" if rss_check["state"] == "ok" and latest else "slow" if latest else "down",
            "checkedAt": now_iso(),
            "latest": latest,
            "itemCount": item_count or int(previous_blog.get("itemCount") or 0),
            "newSinceLastCheck": bool(previous_url and latest_url and previous_url != latest_url),
            "usingPrevious": used_previous,
            "error": rss_check.get("error") or ("RSS 内容无法解析" if not latest else ""),
        }

    alerts: list[dict[str, str]] = []
    for site in sites:
        # 连续两次偏慢再提示，避免短时波动造成误报。
        was_slow = str((old_sites.get(site.get("url")) or {}).get("state")) == "slow"
        if site["state"] == "slow" and was_slow:
            alerts.append({"tone": "warn", "title": f"{site['name']}：持续偏慢",
                           "detail": f"连续两轮检测超过 5s（本轮 {site.get('latencyMs')}ms）"})
        elif site["state"] not in {"ok", "checking", "slow"}:
            status = f"HTTP {site['status']}" if site.get("status") else "无响应"
            alerts.append({"tone": "warn", "title": f"{site['name']}：需要检查", "detail": f"{status} · {site.get('error') or '响应偏慢'}"})
    if blog.get("newSinceLastCheck") and latest:
        alerts.insert(0, {"tone": "ok", "title": "博客检测到新文章", "detail": str(latest.get("title") or "")})
    # RSS 成功解析但单次响应超过 5s 时，只标记为「偏慢」，不能把它写成
    # 「更新检测不稳定」：已有文章列表说明检测本身是成功的，否则会制造
    # 与真实快照矛盾的常驻告警。
    if blog and blog["state"] != "ok" and (not latest or blog.get("error")):
        alerts.append({"tone": "warn", "title": "博客更新检测不稳定", "detail": str(blog.get("error") or "RSS 暂时不可用")})

    search = _gsc_section(cfg["gsc"]) if cfg["gsc"] else None
    if isinstance(search, dict):
        for gsite in search.get("sites", []):
            if not isinstance(gsite, dict):
                continue
            dclicks = gsite.get("deltaClicks")
            if isinstance(dclicks, (int, float)) and dclicks <= -0.3:
                alerts.append({
                    "tone": "warn",
                    "title": "搜索流量下跌：%s" % gsite.get("name"),
                    "detail": "近 28 天点击 %s，较上期 %s" % (
                        gsite.get("clicks"), format(dclicks, ".0%")),
                })

    words = _words_section() if not sites_only and os.getenv("WORDS_URL") else None
    if isinstance(words, dict):
        latest = words.get("latestWeek") or {}
        if words.get("isNew") and latest.get("words"):
            names = "、".join(w.get("term", "") for w in latest["words"][:6])
            if len(latest["words"]) > 6:
                names += "等"
            alerts.insert(0, {
                "tone": "ok",
                "title": "新词雷达：本周捕获 %d 个新词" % len(latest["words"]),
                "detail": names,
            })
            try:
                from words import mark_seen
                mark_seen(str(latest.get("id") or ""))
            except Exception:
                pass

    return {
        "scope": scope, "monitorState": "ready" if any(cfg.values()) else "off",
        "version": 2,
        "generatedAt": now_iso(),
        "pollEverySeconds": 300,
        "sites": sites,
        "blog": blog,
        "analytics": old.get("analytics") if sites_only else analytics_config(),
        "alerts": alerts,
        "visitors": old.get("visitors") if sites_only else notion_daily_visitors(),
        "search": search,
        "words": old.get("words") if sites_only else words,
        "aiUsage": old.get("aiUsage") if sites_only else _ai_usage_section() if any(os.getenv(k)=="1" for k in ("WB_JEV_PROBE","WB_CODEX_USAGE","WB_RELAY_USAGE")) else None,
        "dataPolicy": "仅展示已连接的来源。站点响应与访问量分开统计。",
    }


def main() -> int:
    try:
        only = "--sites-only" in sys.argv[1:]
        expected = sys.argv[2] if only and len(sys.argv)==3 else None
        value = build(only, expected)
        if value["scope"] != web_sources.scope(web_sources.load()):
            raise ValueError("配置已变更")
    except (ValueError, OSError):
        print("网站设置无法读取，请检查公开版 web-monitor.json。", file=sys.stderr)
        return 1
    temp = OUT.with_suffix(f".{os.getpid()}.tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, OUT)
    print(f"wrote {OUT.name}: {len(value['sites'])} sites, {len(value['alerts'])} alerts")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
