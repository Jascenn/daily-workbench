"""
[INPUT]: 依赖工作台公共采集函数、WB_X_ACCOUNT 和本机 xreach 登录态。
[OUTPUT]: collect() 输出账号、作品、来源状态与今日计划。
[POS]: 可独立运行的只读采集包。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re


from scripts.sync.social.common import (
    annotate_sync_status, freshness_fields, now_iso, parse_date, run_json, tool_binary, xreach_ready,
)

account_setting = os.environ.get("WB_X_ACCOUNT", "").strip().removeprefix("@")
HANDLE = account_setting if re.fullmatch(r"[A-Za-z0-9_]{1,15}", account_setting) else ""


def xreach_command(*args: str) -> list[str]:
    """仅在安装者配置代理时传入代理地址。"""
    command = [tool_binary("xreach") or "xreach"]
    proxy = os.environ.get("XREACH_PROXY", "").strip()
    if proxy:
        command.extend(["--proxy", proxy])
    command.extend(["--timeout", "30000", "--json", *args])
    return command


def xreach_live_snapshot() -> tuple[dict[str, object] | None, list[dict[str, object]], list[dict[str, object]]]:
    """使用安装者已授权的 xreach 读取指定账号的公开时间线。"""
    if not HANDLE or not xreach_ready():
        return None, [], []
    profile = run_json(xreach_command("user", f"@{HANDLE}"))
    timeline = run_json(xreach_command(
        "tweets", f"@{HANDLE}", "-n", "30", "--all", "--max-pages", "5"
    ), timeout=90)
    if not isinstance(profile, dict) or not isinstance(timeline, dict):
        return None, [], []
    tweets = timeline.get("tweets") or timeline.get("items") or []
    if not isinstance(tweets, list):
        tweets = []
    posts: list[dict[str, object]] = []
    for tweet in tweets:
        if not isinstance(tweet, dict) or tweet.get("isRetweet"):
            continue
        ident = str(tweet.get("id") or "").strip()
        text = re.sub(r"\s+", " ", str(tweet.get("text") or "")).strip()
        if not ident or not text:
            continue
        # 时间线缺少浏览数时查询单条推文。
        if not isinstance(tweet.get("viewCount"), (int, float)):
            detail = run_json(xreach_command("tweet", ident), timeout=35)
            if isinstance(detail, dict):
                for key in ("viewCount", "likeCount", "replyCount", "retweetCount", "quoteCount", "bookmarkCount"):
                    if key in detail:
                        tweet[key] = detail[key]
        posts.append({
            "id": "x-" + ident,
            "platform": "X",
            "publishedAt": tweet.get("createdAt"),
            "title": text[:96] + ("…" if len(text) > 96 else ""),
            "url": f"https://x.com/{HANDLE}/status/{ident}",
            "metrics": {
                "reads": tweet.get("viewCount"),
                "likes": tweet.get("likeCount"),
                "comments": tweet.get("replyCount"),
                "shares": (int(tweet.get("retweetCount") or 0) + int(tweet.get("quoteCount") or 0)),
            },
        })
    dated = [(parse_date(p.get("publishedAt")), p) for p in posts]
    now = dt.datetime.now(dt.timezone.utc)
    mature = [p for when, p in dated if when and (now - when.astimezone(dt.timezone.utc)).days >= 2
              and isinstance(p["metrics"].get("reads"), (int, float))]
    views = sorted(int(p["metrics"]["reads"]) for p in mature)
    median = views[len(views) // 2] if views else None
    analysis: list[dict[str, object]] = []
    if median is not None:
        best = sorted(mature, key=lambda p: (p["metrics"]["reads"], p["metrics"].get("likes") or 0), reverse=True)[:3]
        low = sorted(mature, key=lambda p: (p["metrics"]["reads"], -(p["metrics"].get("likes") or 0)))[:2]
        for p in best:
            analysis.append({"postId": p["id"], "label": "X 表现较好", "tone": "ok",
                             "reason": f"公开浏览 {p['metrics']['reads']}，高于当前成熟样本中位数 {median}；赞 {p['metrics'].get('likes') or 0}。"})
        for p in low:
            analysis.append({"postId": p["id"], "label": "X 需要复盘", "tone": "warn",
                             "reason": f"公开浏览 {p['metrics']['reads']}，低于当前成熟样本中位数 {median}；缺少点击与关注转化，暂不直接归因内容质量。"})
    recent_public_views = sum(int(p["metrics"]["reads"] or 0) for p in posts
                              if isinstance(p["metrics"].get("reads"), (int, float)))
    newest = max((parse_date(p.get("publishedAt")) for p in posts if parse_date(p.get("publishedAt"))), default=None)
    account = {
        "platform": "X", "account": f"@{HANDLE}", "profileUrl": f"https://x.com/{HANDLE}",
        "dashboardUrl": "https://analytics.x.com/", "asOf": newest.date().isoformat() if newest else None,
        "sourceKind": "公开账号与最近推文", **freshness_fields(newest.date().isoformat() if newest else None),
        "metrics": {
            "posts": profile.get("tweetCount"), "following": profile.get("followingCount"),
            "followers": profile.get("followersCount"), "recentPublicViews": recent_public_views,
            "samplePosts": len(posts),
        },
        "note": "只读公开指标；不包含 X Analytics 的点击、关注转化或私有曝光明细。",
    }
    return account, posts, analysis


def collect():
    attempted_at = now_iso()
    account, posts, analysis = xreach_live_snapshot()
    connected = account is not None
    if connected:
        status = "updated" if posts else "partial"
        reason = "已读取公开推文。" if posts else "已连接账号，时间线未返回推文。"
    else:
        status = "not_connected"
        reason = ("请设置有效的 WB_X_ACCOUNT。" if not HANDLE
                  else "请检查本机 xreach 的安装、登录状态和网络。")
        account = {
            "platform": "X", "account": f"@{HANDLE}" if HANDLE else "未配置账号",
            "profileUrl": f"https://x.com/{HANDLE}" if HANDLE else "",
            "dashboardUrl": "https://analytics.x.com/", "asOf": None,
            "sourceKind": "公开账号与最近推文", **freshness_fields(None), "metrics": {},
        }
    source_name = "X 公开账号与最近推文"
    annotate_sync_status(account, attempted_at=attempted_at, status=status,
                         reason=reason, source=source_name, updated=bool(posts))
    source = {
        "name": source_name, "kind": "public-timeline", "asOf": account["asOf"],
        "modifiedAt": attempted_at if connected else None, "records": len(posts),
        "available": connected, "syncStatus": status, "attemptedAt": attempted_at,
    }
    plan = {
        "id": "x", "platform": "X", "date": dt.date.today().isoformat(),
        "defaultStatus": "unknown", "url": account["profileUrl"],
        "actionUrl": "https://x.com/compose/post",
    }
    automation = {
        "platform": "X 数据", "state": "available" if connected else "missing",
        "label": "公开数据已接通" if connected else "公开数据未接通",
        "detail": reason, "dashboardUrl": account["dashboardUrl"],
    }
    return {"accounts": [account], "posts": posts, "analysis": analysis,
            "todayPlan": [plan], "sources": [source], "automation": [automation]}


if __name__ == "__main__":
    print(json.dumps(collect(), ensure_ascii=False))
