"""
[INPUT]: 依赖 Obsidian-Tech 本地知识库目录与已抓取的自媒体帖子列表
[OUTPUT]: 导出 automation、knowledge_snapshot、weekly_recap
[POS]: scripts/sync/social/ 自动化状态汇总、Obsidian 知识库只读索引与周复盘聚合
[PROTOCOL]: Update this header on change, then check GEMINI.md
"""
from __future__ import annotations

import datetime as dt
import re
from pathlib import Path
from urllib.parse import quote

from .common import (
    KNOWLEDGE_VAULT, OPENCLAW_ENV, WECHAT_PUSH, ZSXQ_TOKEN,
    env_flags, now_iso, parse_date,
)

def automation(x_live: bool = False, xhs_live: bool = False) -> list[dict[str, object]]:
    env = env_flags(OPENCLAW_ENV, {"WECHAT_APPID", "WECHAT_SECRET"})
    wechat_ready = WECHAT_PUSH.exists() and all(env.values())
    return [
        {
            "platform": "公众号",
            "state": "available" if wechat_ready else "missing",
            "label": "草稿凭据已就绪" if wechat_ready else "草稿凭据未完成",
            "detail": "APPID 与 Secret 已改为从本机环境读取；本轮未取 token、未推草稿。仍需后台确认原创、赞赏、合集与最终发布。" if wechat_ready else "需要配置 WECHAT_APPID / WECHAT_SECRET，并保留人工发布确认。",
            "dashboardUrl": "https://mp.weixin.qq.com/",
        },
        {
            "platform": "知识星球",
            "state": "available" if ZSXQ_TOKEN.exists() else "partial",
            "label": "登录态实时只读已接通" if ZSXQ_TOKEN.exists() else "历史快照 + 可选实时通道",
            "detail": ("同步时按星球聚合最近话题（阅读/赞/评论实时），发布核验仍以星球后台为准；token 过期时自动退回历史导出并在卡片标注。"
                       if ZSXQ_TOKEN.exists() else
                       "把 wx.zsxq.com 的 zsxq_access_token Cookie 存入 ~/.config/daily-workbench/zsxq-token 即可实时拉取；当前用历史导出。"),
            "dashboardUrl": "https://wx.zsxq.com/",
        },
    ]


def knowledge_snapshot() -> dict[str, object]:
    """Pick social-content candidates from the local Obsidian vault.

    This is deliberately a small, read-only index. It does not copy note bodies
    into the dashboard and never writes back to the vault. Scores only decide
    which existing notes deserve a short link on the social screen.
    """
    if not KNOWLEDGE_VAULT.is_dir():
        return {
            "available": False,
            "vault": KNOWLEDGE_VAULT.name,
            "totalNotes": 0,
            "matchedNotes": 0,
            "items": [],
            "note": "本地知识库目录不存在；没有生成任何占位素材。",
        }

    weights = {
        "小红书": 12, "自媒体": 12, "公众号": 11, "twitter": 10,
        "内容": 5, "写作": 5, "seo": 5, "热点": 7, "增长": 5,
        "发布": 4, "营销": 4, "选题": 7, "流量": 4,
    }
    excluded = {".obsidian", ".smart-env", "_Archive", "Backups", "Attachments"}
    candidates: list[dict[str, object]] = []
    total = 0
    for path in KNOWLEDGE_VAULT.rglob("*.md"):
        try:
            rel = path.relative_to(KNOWLEDGE_VAULT)
        except ValueError:
            continue
        if any(part in excluded for part in rel.parts):
            continue
        total += 1
        try:
            raw = path.read_text(encoding="utf-8", errors="ignore")[:16000]
            stat = path.stat()
        except OSError:
            continue
        path_text = str(rel).lower()
        body_text = raw.lower()
        matched: list[str] = []
        score = 0
        for keyword, weight in weights.items():
            needle = keyword.lower()
            if needle in path_text:
                score += weight
                matched.append(keyword)
            elif needle in body_text:
                score += max(1, weight // 3)
                matched.append(keyword)
        if score < 5:
            continue

        heading = next((m.group(1).strip() for line in raw.splitlines()
                        if (m := re.match(r"^#\s+(.+?)\s*$", line))), path.stem)
        snippet = ""
        in_frontmatter = False
        for index, line in enumerate(raw.splitlines()):
            text = line.strip()
            if index == 0 and text == "---":
                in_frontmatter = True
                continue
            if in_frontmatter and text == "---":
                in_frontmatter = False
                continue
            if in_frontmatter or not text or text.startswith(("#", "```", ">", "![[")):
                continue
            text = re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", text)
            text = re.sub(r"[*_`|]", "", text).strip("- ")
            if len(text) >= 18:
                snippet = text[:120] + ("…" if len(text) > 120 else "")
                break
        updated = dt.datetime.fromtimestamp(stat.st_mtime, dt.timezone(dt.timedelta(hours=8)))
        age_days = max(0, (dt.datetime.now(updated.tzinfo) - updated).days)
        score += 3 if age_days <= 30 else 2 if age_days <= 90 else 0
        file_key = rel.with_suffix("").as_posix()
        candidates.append({
            "title": heading,
            "relativePath": rel.as_posix(),
            "obsidianUrl": "obsidian://open?vault=" + quote(KNOWLEDGE_VAULT.name)
                           + "&file=" + quote(file_key, safe=""),
            "updatedAt": updated.isoformat(timespec="seconds"),
            "topics": matched[:3],
            "snippet": snippet or "现有知识库笔记，可作为选题、论据或改写素材。",
            "score": score,
        })

    candidates.sort(key=lambda x: (int(x["score"]), str(x["updatedAt"])), reverse=True)
    return {
        "available": True,
        "vault": KNOWLEDGE_VAULT.name,
        "totalNotes": total,
        "matchedNotes": len(candidates),
        "items": candidates[:8],
        "note": "只读扫描标题与短摘要；点击后在 Obsidian 打开原文，工作台不会改写知识库。",
    }


def weekly_recap(posts: list[dict[str, object]], *, week_only: bool = False,
                 today: dt.date | None = None) -> dict[str, object]:
    """Aggregate a weekly content-performance recap from real post rows.

    逐条 analysis 只回答"单条好不好"；这里回答"这一周整体怎么样"。
    只用真实 metric，缺失指标的平台如实说"未核验"，不造数。
    """
    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))
    report_day = today or now.date()
    week_start = report_day - dt.timedelta(days=report_day.weekday())
    best = None
    worst = None
    per_platform: dict[str, dict[str, object]] = {}
    for post in posts:
        # 知识星球明细包含加入的其他星球。个人周报只统计明确标记为本人发布的条目。
        if str(post.get("platform") or "") == "知识星球" and post.get("mine") is not True:
            continue
        published = str(post.get("publishedAt") or "")
        # X 用 RFC2822（英文月份），其他平台是 ISO；解析失败按"样本外"处理
        try:
            try:
                day = dt.datetime.strptime(published, "%a %b %d %H:%M:%S %z %Y").astimezone(dt.timezone(dt.timedelta(hours=8))).date()
            except ValueError:
                day = dt.date.fromisoformat(published[:10])
        except ValueError:
            continue
        if week_only and not (week_start <= day <= report_day):
            continue
        platform = str(post.get("platform") or "未知")
        bucket = per_platform.setdefault(platform, {"posts": 0, "thisWeek": 0})
        bucket["posts"] += 1
        if week_start <= day <= report_day:
            bucket["thisWeek"] += 1
        metrics = post.get("metrics") or {}
        reads = metrics.get("reads")
        likes = metrics.get("likes")
        comments = metrics.get("comments")
        if not isinstance(reads, (int, float)) or reads <= 0:
            continue  # 没有真实阅读数的条目不参与好坏排名（样本未成熟或平台不给）
        score = int(reads) + 3 * int(likes or 0) + 5 * int(comments or 0)
        entry = {"platform": platform, "title": str(post.get("title") or "未命名"), "url": post.get("url"),
                 "reads": int(reads), "likes": int(likes or 0), "comments": int(comments or 0), "date": day.isoformat(), "score": score}
        if best is None or score > best["score"]:
            best = entry
        if worst is None or score < worst["score"]:
            worst = entry
    return {
        "weekStart": week_start.isoformat(),
        "generatedAt": now_iso(),
        "perPlatform": per_platform,
        "best": best,
        "worst": worst,
        "note": "知识星球只统计 mine=true 的本人发布；排名只用真实阅读/互动数据，阅读数未核验的条目不参与；互动权重：赞×3、评×5。",
    }

