"""
[INPUT]: 读取本人主页、笔记详情和上次已核实的发布时间。
[OUTPUT]: collect() 输出账号、作品、来源状态与今日计划。
[POS]: 可独立运行的只读采集包。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
from __future__ import annotations

import datetime as dt
import json
import re
import time

from scripts.sync.social.common import (
    OUT, XHS_PIPELINE, MCPORTER_CONFIG, annotate_sync_status, freshness_fields, metric_int, now_iso, run_json, tool_binary,
)


BEIJING = dt.timezone(dt.timedelta(hours=8))


def platform_time(value):
    """保留平台给出的精度。只有日期或缺少时区时，只显示日期。"""
    try:
        text = str(value).strip()
        if re.fullmatch(r"\d{10}|\d{13}", text):
            stamp = int(text) / (1000 if len(text) == 13 else 1)
            return dt.datetime.fromtimestamp(stamp, BEIJING).isoformat(timespec="seconds")
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            return dt.date.fromisoformat(text).isoformat()
        parsed = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return parsed.date().isoformat()
        return parsed.astimezone(BEIJING).isoformat(timespec="seconds")
    except (OSError, ValueError, OverflowError):
        return None


def publication_fields(note):
    for key in ("time", "publishTime", "publishDate"):
        value = platform_time(note.get(key))
        if value:
            return value
    return None


def fill_publication_times(posts, tokens, mcporter, deadline):
    # 旧插件按编号推算的时间没有来源标记，不能当作缓存读取。
    try:
        previous = json.loads(OUT.read_text(encoding="utf-8")).get("posts", [])
    except (OSError, ValueError):
        previous = []
    history = {row.get("id"): row for row in previous if isinstance(row, dict)}
    pending = []
    for post in posts:
        key = post["id"]
        old = history.get(key, {})
        if old.get("publishedAtSource") == "platform":
            cached = platform_time(old.get("publishedAt"))
            if cached and len(cached) > len(post["publishedAt"] or ""):
                post["publishedAt"] = cached
        if old.get("timeCheckedAt"):
            post["timeCheckedAt"] = old["timeCheckedAt"]
        if tokens.get(key) and len(post["publishedAt"] or "") <= 10:
            pending.append(post)

    # 先查尚未尝试的笔记；每轮限定耗时，未查完的留到后续同步。
    pending.sort(key=lambda post: post.get("timeCheckedAt", ""))
    for post in pending[:6]:
        timeout = min(30, int(deadline - time.monotonic()))
        if timeout < 3:
            break
        ident = post["id"].removeprefix("xhs-")
        args = {"feed_id": ident, "xsec_token": tokens[post["id"]],
                "load_all_comments": False, "limit": 1}
        detail = run_json([mcporter, "--config", str(MCPORTER_CONFIG), "call",
                           "xiaohongshu.get_feed_detail", "--args", json.dumps(args),
                           "--timeout", str((timeout - 1) * 1000), "--output", "json"], timeout=timeout)
        post["timeCheckedAt"] = now_iso()
        data = detail.get("data") if isinstance(detail, dict) else None
        note = data.get("note") if isinstance(data, dict) else None
        if isinstance(note, dict) and note.get("noteId") == ident:
            post["publishedAt"] = publication_fields(note) or post["publishedAt"]
    for post in posts:
        if post["publishedAt"]:
            post["publishedAtSource"] = "platform"


def xhs_live_snapshot() -> tuple[dict[str, object] | None, list[dict[str, object]], list[dict[str, object]]]:
    """读取当前登录账号的公开主页。"""
    mcporter = tool_binary("mcporter")
    if not mcporter or not MCPORTER_CONFIG.is_file():
        return None, [], []
    deadline = time.monotonic() + 138
    profile = run_json([
        mcporter, "--config", str(MCPORTER_CONFIG), "call", 'xiaohongshu.get_my_profile(tab: "note")',
        "--timeout", "120000", "--output", "json",
    ], timeout=135)
    if not isinstance(profile, dict) or not isinstance(profile.get("userBasicInfo"), dict):
        return None, [], []
    basic = profile.get("userBasicInfo") or {}
    feeds = profile.get("feeds") or []
    interactions = profile.get("interactions") or []
    if not isinstance(basic, dict) or not isinstance(feeds, list):
        return None, [], []

    counts = {}
    if isinstance(interactions, list):
        for row in interactions:
            if isinstance(row, dict):
                counts[str(row.get("type") or "")] = metric_int(row.get("count"))

    posts: list[dict[str, object]] = []
    tokens = {}
    user_id = ""
    for feed in feeds:
        if not isinstance(feed, dict):
            continue
        ident = str(feed.get("id") or "").strip()
        card = feed.get("noteCard") or {}
        if not ident or not isinstance(card, dict):
            continue
        info = card.get("interactInfo") or {}
        if not isinstance(info, dict):
            info = {}
        user = card.get("user") or {}
        if not user_id and isinstance(user, dict):
            user_id = str(user.get("userId") or "").strip()
        tokens["xhs-" + ident] = feed.get("xsecToken")
        posts.append({
            "id": "xhs-" + ident,
            "platform": "小红书",
            "publishedAt": publication_fields(card) or publication_fields(feed),
            "title": re.sub(r"\s+", " ", str(card.get("displayTitle") or "未命名笔记")).strip(),
            "url": f"https://www.xiaohongshu.com/explore/{ident}",
            "metrics": {
                "reads": None,
                "likes": metric_int(info.get("likedCount")),
                "comments": metric_int(info.get("commentCount")),
                "shares": metric_int(info.get("sharedCount")),
                "collects": metric_int(info.get("collectedCount")),
            },
        })

    fill_publication_times(posts, tokens, mcporter, deadline)

    scored = []
    for post in posts:
        metrics = post["metrics"]
        score = sum(int(metrics.get(k) or 0) for k in ("likes", "comments", "shares", "collects"))
        scored.append((score, post))
    values = sorted(score for score, _ in scored)
    median = values[len(values) // 2] if values else None
    analysis: list[dict[str, object]] = []
    if median is not None and scored:
        best = sorted(scored, key=lambda item: item[0], reverse=True)[:3]
        low = sorted(scored, key=lambda item: item[0])[:2]
        for score, post in best:
            metrics = post["metrics"]
            analysis.append({
                "postId": post["id"], "label": "小红书互动较好", "tone": "ok",
                "reason": f"主页公开互动 {score}（赞 {metrics['likes']} / 藏 {metrics['collects']} / 评 {metrics['comments']} / 分享 {metrics['shares']}），高于当前 {len(scored)} 篇样本中位数 {median}。",
            })
        for score, post in low:
            metrics = post["metrics"]
            analysis.append({
                "postId": post["id"], "label": "小红书需要复盘", "tone": "warn",
                "reason": f"主页公开互动 {score}，低于当前样本中位数 {median}；未接曝光与关注转化，暂不直接归因内容质量。",
            })

    newest = max((p["publishedAt"][:10] for p in posts if p["publishedAt"]), default=None)
    account = {
        "platform": "小红书", "account": str(basic.get("nickname") or "已登录账号"),
        "profileUrl": f"https://www.xiaohongshu.com/user/profile/{user_id}" if user_id else "https://www.xiaohongshu.com/",
        "dashboardUrl": "https://creator.xiaohongshu.com/",
        "asOf": newest,
        "sourceKind": "本人主页与公开笔记列表", **freshness_fields(newest),
        "metrics": {
            "posts": len(posts), "following": counts.get("follows"), "followers": counts.get("fans"),
            "interactions": counts.get("interaction"), "samplePosts": len(posts),
        },
        "note": "只读本人主页与公开互动；当前接口不提供曝光、点击或关注转化，缺失值不会写成 0。",
    }
    return account, posts, analysis


def collect():
    attempted_at = now_iso()
    today = dt.date.today().isoformat()
    xhs_live, xhs_posts, xhs_analysis = xhs_live_snapshot()
    xhs_live_available = xhs_live is not None
    if xhs_live:
        xhs_status = "updated" if xhs_posts else "partial"
        annotate_sync_status(
            xhs_live, attempted_at=attempted_at, status=xhs_status,
            reason=("本轮本人主页接口返回公开笔记。" if xhs_posts else "本轮账号接口可用，但没有返回公开笔记明细。"),
            source="小红书本人主页", updated=bool(xhs_posts),
        )
    else:
        xhs_fallback = {
            "platform": "小红书", "account": "未配置账号数据", "profileUrl": "",
            "dashboardUrl": "https://creator.xiaohongshu.com/", "asOf": None,
            "sourceKind": "无指标源", "freshness": "missing", "metrics": {},
            "note": "等待连接本人主页。",
        }
        annotate_sync_status(xhs_fallback, attempted_at=attempted_at, status="not_connected",
                             reason="未取得小红书主页，请检查本机服务和小红书登录状态。",
                             source="小红书公开数据", updated=False)
        xhs_live = xhs_fallback

    try:
        mcporter = json.loads(MCPORTER_CONFIG.read_text(encoding="utf-8")) if MCPORTER_CONFIG.exists() else {}
    except (OSError, ValueError):
        mcporter = {}
    xhs_data_ready = isinstance(mcporter, dict) and "xiaohongshu" in (mcporter.get("mcpServers") or {})
    pipeline = XHS_PIPELINE.exists()
    automation = [
        {
            "platform": "小红书",
            "state": "available" if xhs_live_available else "partial" if pipeline or xhs_data_ready else "missing",
            "label": "账号数据已接通" if xhs_live_available else "数据通道已配置，本次读取失败" if xhs_data_ready else "草稿管线在，数据通道待登录" if pipeline else "未找到草稿入口",
            "detail": "同步时只读本人主页与公开笔记互动；不会自动点赞、评论或发布。草稿发布仍需人工确认。" if xhs_live_available else "小红书 MCP 已配置，但本次未取回主页数据；请检查服务与登录态。" if xhs_data_ready else "请在 mcporter 配置小红书服务，并登录需要采集的账号。",
            "dashboardUrl": "https://creator.xiaohongshu.com/",
        },
    ]
    plan = {"id": "xiaohongshu", "platform": "小红书", "date": today, "defaultStatus": "published" if any(str(p.get("publishedAt") or "")[:10] == today for p in xhs_posts) else "unknown", "url": xhs_live.get("profileUrl") if xhs_live else "https://creator.xiaohongshu.com/", "actionUrl": "https://creator.xiaohongshu.com/"}
    source = {"name": "小红书本人主页与公开笔记", "kind": "authenticated-readonly", "asOf": xhs_live.get("asOf") if xhs_live else None, "modifiedAt": now_iso() if xhs_live_available and xhs_live.get("sync", {}).get("updatedThisRun") else None, "records": len(xhs_posts), "available": xhs_live_available, "syncStatus": (xhs_live.get("sync") or {}).get("status"), "attemptedAt": (xhs_live.get("sync") or {}).get("attemptedAt")}
    return {"accounts": [xhs_live], "posts": xhs_posts, "analysis": xhs_analysis,
            "todayPlan": [plan], "sources": [source], "automation": automation}


if __name__ == "__main__":
    print(json.dumps(collect(), ensure_ascii=False))
