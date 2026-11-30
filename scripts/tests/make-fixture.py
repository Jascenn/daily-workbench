#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CI 夹具生成器：结构合法、规模足够的伪数据，让逻辑断言有东西可测。

为什么不用真实数据：仓库开源，绝不入库个人收益。
为什么不用空数据：逻辑断言大多是「期望值从数据现算」，空数据会让一半断言失去意义。

生成规则：
  · data.json：earnings 300 条 + 6 条本地草稿 + 3 条重复 + 1 条零额；
    4 笔大额支出让月度图有负柱；来源名「示例来源A~J」循环。
  · sections.json：news / writing / review 三区，与线上派生快照同形
    （freshness / feeds / groups / stats / books / clients 一应俱全），
    三个区的过期阈值各不相同（3 / 45 / 30），覆盖新鲜度三分支。
  · social.json：四平台账号 + 内容明细 + 今日矩阵 + 逐条分析，
    知识星球全量口径与明细条数严格相等（页面有一条守恒断言）。
  · 所有记录 note / title 带 [CI fixture] 标记，真实环境误导入也一眼可辨。

用法：python3 scripts/tests/make-fixture.py   # 在仓库根生成三份夹具
"""
import json
import random
import sys
from datetime import date, timedelta
from pathlib import Path

random.seed(42)  # 可复现
ROOT = Path(__file__).resolve().parent.parent.parent
TODAY = date.today()
FIXED_TODAY = date(2026, 9, 30)  # 与 test-workbench-logic 的 TEST_TODAY 钟对齐

# ── data.json ────────────────────────────────────────────────────────────
earnings = []
for i in range(300):
    d = FIXED_TODAY - timedelta(days=i * 400 // 300 + (i % 3))
    src = f"示例来源{chr(65 + i % 10)}"
    amount = round(random.uniform(10, 900), 2)
    if i in (60, 120, 180, 240):
        # 造净额为负的月份：加大这几个月的支出，让月度图有负柱
        amount = -round(random.uniform(9000, 14000), 2)
        exp_kind = ["投资", "AI 技能", "其他支出"][(i // 25) % 3]
        earnings.append({
            "id": f"ci-{i:04d}", "date": d.isoformat(), "amount": amount,
            "type": exp_kind, "note": f"[CI fixture] 大额支出 {i}",
            "source": "notion", "readOnly": True,
            "updatedAt": FIXED_TODAY.isoformat(),
        })
        continue
    if i % 25 == 0:
        # 支出：3 个分类轮转，备注不用来源名（来源归并只算收入）
        amount = -round(random.uniform(50, 800), 2)
        exp_kind = ["投资", "AI 技能", "其他支出"][(i // 25) % 3]
        earnings.append({
            "id": f"ci-{i:04d}", "date": d.isoformat(), "amount": amount,
            "type": exp_kind, "note": f"[CI fixture] 支出样例 {i}",
            "source": "notion", "readOnly": True,
            "updatedAt": FIXED_TODAY.isoformat(),
        })
        continue
    earnings.append({
        "id": f"ci-{i:04d}", "date": d.isoformat(), "amount": amount,
        "type": "项目收入",
        "note": f"{src} | [CI fixture] 样例记录 {i}",
        "source": "notion", "readOnly": True,
        "updatedAt": FIXED_TODAY.isoformat(),
    })
# 少量本地草稿（source=local, readOnly=False）覆盖「草稿行可点/可编辑」分支
for i in range(6):
    d = FIXED_TODAY - timedelta(days=i)
    earnings.append({
        "id": f"ci-draft-{i:02d}", "date": d.isoformat(),
        "amount": round(random.uniform(10, 300), 2), "type": "项目收入",
        "note": f"示例来源{chr(75 + i)} | [CI fixture] 本地草稿 {i}",
        "source": "local", "readOnly": False, "updatedAt": FIXED_TODAY.isoformat(),
    })

# 造 3 条完全重复（体检项需要）
for k in range(3):
    e = dict(earnings[10]); e["id"] = f"ci-dup-{k}"
    earnings.append(e)
# 造 1 条零额
z = dict(earnings[20]); z["id"] = "ci-zero"; z["amount"] = 0
earnings.append(z)

projects = []
for i in range(12):
    projects.append({
        "id": f"cip-{i:02d}", "name": f"示例项目{i} [CI fixture]",
        "status": ["进行中", "已完成", "风险", "待启动"][i % 4],
        "progress": (i * 9) % 101, "category": f"分类{i % 3}",
        "note": "", "source": "notion", "readOnly": True,
        "updatedAt": TODAY.isoformat(),
    })

# 客户与跟进：客户页的断言（资料完整度、健康度筛选、下次跟进排序）需要真实规模的样本。
# 故意留空一部分字段，让「缺字段」分支真的被覆盖；name 全带 [CI fixture] 便于识别。
clients = []
for i in range(24):
    income = round(random.uniform(0, 5000), 2) if i % 4 else 0.0
    expense = round(random.uniform(0, 1200), 2) if i % 5 == 0 else 0.0
    clients.append({
        "notionId": f"ci-client-{i:02d}",
        "notionUrl": f"https://example.com/notion/ci-client-{i:02d}",
        "name": f"示例客户{i:02d} [CI fixture]",
        "role": ["贵人", "合作方", "渠道", ""][i % 4],
        "status": ["", "线索", "沟通中", "成交"][i % 4],          # 每 4 个留一个空状态
        "customerType": ["", "个人", "团队"][i % 3],
        "relationSource": ["", "公众号", "知识星球", "朋友推荐"][i % 4],
        "owner": "" if i % 6 == 0 else "CI Fixture",
        "nextFollowUp": (FIXED_TODAY + timedelta(days=(i % 7) - 3)).isoformat() if i % 3 else "",
        "income": income, "expense": expense, "profit": round(income - expense, 2),
        "note": "[CI fixture] 示例客户", "memo": "",
        "followupCount": i % 3, "source": "notion", "readOnly": True,
    })

followups = []
for i in range(9):
    d = FIXED_TODAY + timedelta(days=(i % 5) - 2)
    followups.append({
        "id": f"ci-follow-{i:02d}",
        "notionId": f"ci-follow-{i:02d}",
        "title": f"示例跟进{i} [CI fixture]",
        "status": ["", "进行中", "已完成"][i % 3],
        "type": ["电话", "微信", "面谈"][i % 3],
        "date": d.isoformat(),
        "nextFollowUp": (d + timedelta(days=7)).isoformat() if i % 2 else "",
        "clientNames": [f"示例客户{i:02d} [CI fixture]"],
        "source": "notion", "readOnly": True,
    })

data = {
    "owner": "CI Fixture",
    "monthlyGoal": 30000,
    "notionStatus": "connected",
    "earningsReadonly": True,
    "earningsSource": {"name": "副业收入 / 产品支出", "detail": "Notion 只读（CI fixture）"},
    "projectsSource": {"name": "项目管理", "detail": "Notion 只读（CI fixture）"},
    "notionMeta": {"connected": True, "fixture": True},
    "lastNotionSync": None,
    "projects": projects,
    "earnings": earnings,
    "clients": clients,
    "followups": followups,
    "notes": {FIXED_TODAY.isoformat(): "[CI fixture] 示例备注"},
    "predictions": [],
    # 规则必须多于一条，且彼此有重叠：
    #   规则 1 锚定「示例来源A」，规则 2 用字符组「示例来源[AB]」。
    #   于是 A 类记录同时命中两条 —— 这正是「数组顺序即优先级，首个命中生效」的样本。
    #   只放一条规则时，优先级断言会退化成「无多重命中样本」，CI 等于没测这条逻辑。
    "sourceMap": {
        "rules": [
            {"name": "示例来源A", "kind": "A", "scope": "note",
             "note": "CI fixture: 归并规则示例（优先级更高，排在前面）",
             "patterns": [r"^示例来源A"]},
            {"name": "示例来源AB", "kind": "A",
             "note": "CI fixture: 与规则 1 重叠；A 类记录同时命中两条，用于验证首个命中生效",
             "patterns": [r"示例来源[AB]"]},
            # 必须有一条 kind=B1：CSV 的「归并层级」分 层A / 层B1 / 长尾 三类，
            # 没有 B1 规则时那一类恒为 0，分层断言就只测到两类。
            {"name": "示例来源CD", "kind": "B1",
             "note": "CI fixture: 层 B1 示例（C/D 类记录）",
             "patterns": [r"^示例来源[CD]"]},
        ],
        # notMerged 里这条必须「有记录但不成组」才测得准：
        # B 类记录确实存在，但已被规则 2 收进「示例来源AB」，
        # 所以输出里不该再有名为「示例来源B」的组。名字不存在于数据时断言会空转。
        "notMerged": [
            {"name": "示例来源B", "reason": "CI fixture: 已并入「示例来源AB」，验证撤销的组不再单独成组"},
            {"name": "示例来源Z", "reason": "CI fixture: 数据里没有该组的记录，验证空组不留痕"},
        ],
        "decisions": {"confirmedBy": "CI", "layerB2": "fixture"},
    },
}

# ── sections.json ────────────────────────────────────────────────────────
FEED_GROUPS = ["产品与工具", "AI 与技术", "设计与审美"]
feeds = []
for i in range(8):
    # 5 个活跃（1~15 天）、3 个停更（200 天+，dead=true）
    days = (1 + i * 3) if i < 5 else (200 + i * 30)
    feeds.append({
        "name": f"示例订阅源{i} [CI fixture]", "group": FEED_GROUPS[i % 3],
        "url": f"https://example.com/feed/{i}.xml",
        "count": 12 + i,
        "latest": (FIXED_TODAY - timedelta(days=days)).isoformat() + "T09:00:00",
        "days": days, "dead": days > 100,
    })

news_items = []
for i in range(120):
    # 前 40 条落在 21 天窗口内（分页与窗口口径都需要窗口里有足够条目），其余是历史
    days = (i * 21 // 40) if i < 40 else 21 + (i - 40) * 4
    feed = feeds[i % 8]
    news_items.append({
        "id": f"ci-news-{i:04d}",
        "title": f"[CI fixture] 示例资讯标题 {i}：一个足够长的假标题",
        "link": f"https://example.com/post/{i}",
        "source": feed["name"],
        "published": (FIXED_TODAY - timedelta(days=days)).isoformat() + "T09:00:00",
        "days": days, "read": i % 3 == 0,
        "summary": f"[CI fixture] 示例摘要 {i}。",
    })

# 章节形状必须与线上快照逐键同形：页面用 bookId/chapterId 拼编辑器入口，
# 用 obsidianUrl 决定能不能出深链。缺一个键，写作区一半断言就测不到真实分支。
VAULT = "Obsidian-Tech"
BOOK_ID = "book_" + "c1f1" + "0" * 16  # 必须匹配页面的 ^book_[0-9a-f]{20}$
book_chapters = []
for c in range(10):
    written = c < 3
    name = f"第{c + 1}章"
    book_chapters.append({
        "bookId": BOOK_ID,
        "chapterId": "chapter_" + f"{c:04x}" + "0" * 16,  # 同上：^chapter_[0-9a-f]{20}$
        "title": f"{name} [CI fixture] 示例章节",
        "name": name,
        "written": written,
        "chars": 2000 if written else 0,
        "summary": f"[CI fixture] 示例章节摘要 {c}",
        "obsidianUrl": (f"obsidian://open?vault={VAULT}&file=projects%2Fci-fixture%2F{name}"
                        if written else ""),
        "modifiedAt": (FIXED_TODAY - timedelta(days=c)).isoformat() + "T10:00:00" if written else None,
    })

book_docs = [{
    "title": f"[CI fixture] 设定文档 {i}", "chars": 1200 + i * 90,
    "type": "项目笔记", "productType": "创作项目",
    "obsidianUrl": f"obsidian://open?vault={VAULT}&file=projects%2Fci-fixture%2Fdoc{i}",
} for i in range(2)]
book_drafts = [{
    "title": f"[CI fixture] 稿件节选 {i}", "chars": 2400 + i * 110,
    "obsidianUrl": f"obsidian://open?vault={VAULT}&file=projects%2Fci-fixture%2Fdraft{i}",
} for i in range(2)]

review_items = []
for i in range(12):
    days = 1 + i * 2
    # 复盘条目同样要与线上同形：noteId 用于站内预览，products 用于 chip 筛选，
    # obsidianUrl 决定深链。缺这些键，页面会整体退化到「无链接、无筛选」分支。
    it = {
        "title": f"[CI fixture] 示例复盘 {i}",
        "noteId": f"note_ci_fixture_{i:04d}",
        "summary": f"[CI fixture] 示例复盘摘要 {i}。",
        "date": (FIXED_TODAY - timedelta(days=days)).isoformat() + "T00:00:00",
        "days": days, "chars": 800 + i * 17,
        "status": "已处理" if i % 2 == 0 else "跟进中",
        "modified": (FIXED_TODAY - timedelta(days=days)).isoformat() + "T21:00:00",
        "products": [f"示例产品{chr(65 + i % 4)}"],
        "obsidianUrl": f"obsidian://open?vault={VAULT}&file=%E8%B0%83%E8%AF%95%E7%BB%8F%E9%AA%8C%2Fci-fixture-{i}",
    }
    if i < 9:  # 后 3 条缺 frontmatter → 页面应归入「未标注」
        it["type"] = ["调试复盘", "运营复盘"][i % 2]
        it["productType"] = f"示例品类{i % 4}"
    review_items.append(it)
review_groups = [
    {"name": "调试复盘", "count": sum(1 for x in review_items if x.get("type") == "调试复盘")},
    {"name": "运营复盘", "count": sum(1 for x in review_items if x.get("type") == "运营复盘")},
    {"name": "未标注", "count": 3},
]

sections = {
    "version": 1,
    "generatedAt": FIXED_TODAY.isoformat() + "T12:00:00",
    "meta": {"guest": True, "fixture": True,
             "staleThresholds": {"news": 3, "writing": 45, "review": 30},
             "newsWindowDays": 21,
             "note": "[CI fixture] 派生快照，结构与线上同形。"},
    "sections": [
        {
            "id": "news", "name": "资讯", "icon": "📰",
            "source": "Obsidian 插件 qiaomu-ai-rss（CI fixture）",
            "sourcePath": "/tmp/ci-fixture-vault", "empty": False,
            "note": "[CI fixture] 新鲜度按最新内容日期算，不是插件 updatedAt（历史踩坑：updatedAt 可能早于最新文章）。",
            "upstreamUpdatedAt": FIXED_TODAY.isoformat() + "T08:00:00",
            "freshness": {"latest": "2026-09-29T09:00:00", "days": 1, "threshold": 3,
                          "stale": False, "basis": "最新内容的发布时间（不是 plugin 的 updatedAt）",
                          "empty": False},
            "stats": [
                {"k": "条目总数", "v": "120", "hint": "[CI fixture]"},
                {"k": "近 21 天", "v": "40 条", "hint": "[CI fixture]"},
                {"k": "未读（近期）", "v": "27 / 40", "hint": "[CI fixture]"},
                {"k": "订阅源", "v": "8 个", "hint": "[CI fixture]"},
                {"k": "疑似停更源", "v": "3 个", "hint": "[CI fixture]"},
            ],
            "windowDays": 21, "feedStaleDays": 100,
            "feeds": feeds, "groups": [
                {"name": g, "count": sum(1 for f in feeds if f["group"] == g)}
                for g in FEED_GROUPS
            ],
            "items": news_items,
        },
        {
            "id": "writing", "name": "写作", "icon": "✍️",
            "source": "Obsidian projects/（CI fixture）",
            "sourcePath": "/tmp/ci-fixture-vault/projects", "empty": False,
            "note": "[CI fixture] 书稿进度来自章节文件扫描。",
            "upstreamUpdatedAt": "2026-08-20T00:00:00",
            "freshness": {"latest": "2026-08-16T00:00:00", "days": 45, "threshold": 45,
                          "stale": False, "basis": "最新内容的发布时间（不是 plugin 的 updatedAt）",
                          "empty": False},
            "stats": [
                {"k": "原创作品", "v": "1 部", "hint": "[CI fixture]"},
                {"k": "章节进度", "v": "3 / 10", "hint": "[CI fixture]"},
                {"k": "正文字数", "v": "6,000", "hint": "[CI fixture]"},
            ],
            "books": [{
                "bookId": BOOK_ID,
                "title": "示例书稿 [CI fixture]", "path": "/tmp/ci-fixture-vault/projects/示例书稿",
                "outlineUrl": f"obsidian://open?vault={VAULT}&file=projects%2Fci-fixture%2F%E7%AB%A0%E8%8A%82%E7%9B%AE%E5%BD%95",
                "genre": "示例 / 悬疑", "acts": 3,
                "target": {"min": 20000, "max": 50000},
                "chars": 6000, "writtenCount": 3, "chapterCount": 10,
                "chapters": book_chapters,
                "docs": book_docs,
                "drafts": book_drafts,
            }],
            "clients": [
                {"title": "[CI fixture] 示例交付 A", "status": "进行中", "progress": 60, "due": "2026-10-15", "readOnly": True},
                {"title": "[CI fixture] 示例交付 B", "status": "已完成", "progress": 100, "due": "2026-09-01", "readOnly": True},
                {"title": "[CI fixture] 示例交付 C", "status": "待交付", "progress": 20, "due": "2026-11-01", "readOnly": True},
                {"title": "[CI fixture] 示例交付 D", "status": "进行中", "progress": None, "due": None, "readOnly": True},
            ],
            "items": [],
        },
        {
            "id": "review", "name": "复盘", "icon": "🧭",
            "source": "Obsidian 调试经验/（CI fixture）",
            "sourcePath": "/tmp/ci-fixture-vault/调试经验", "empty": False,
            "note": "[CI fixture] 分布来自 frontmatter 的 product-type。",
            "upstreamUpdatedAt": FIXED_TODAY.isoformat() + "T06:00:00",
            "freshness": {"latest": "2026-09-25T00:00:00", "days": 5, "threshold": 30,
                          "stale": False, "basis": "最新内容的发布时间（不是 plugin 的 updatedAt）",
                          "empty": False},
            "stats": [
                {"k": "篇数", "v": "12 篇", "hint": "[CI fixture]"},
                {"k": "涉及类型", "v": "3 类", "hint": "[CI fixture]"},
            ],
            "groups": review_groups,
            "items": review_items,
        },
    ],
}

# ── social.json ──────────────────────────────────────────────────────────
def post(i, platform, reads, likes=0, comments=0, shares=0):
    tag = {"X": "x", "公众号": "wx", "小红书": "xhs", "知识星球": "zs"}[platform]
    return {
        "id": f"ci-{tag}-{i:04d}",
        "platform": platform,
        "publishedAt": (FIXED_TODAY - timedelta(days=i % 30)).isoformat() + "T10:00:00",
        "title": f"[CI fixture] {platform} 示例内容 {i}",
        "url": f"https://example.com/{platform}/{i}",
        "metrics": {"reads": reads, "likes": likes, "comments": comments, "shares": shares},
    }

posts = ([post(i, "X", random.randint(20, 800), random.randint(0, 9)) for i in range(20)]
         + [post(i, "知识星球", random.randint(30, 500), random.randint(0, 5)) for i in range(15)]
         + [post(i, "小红书", random.randint(50, 2000), random.randint(2, 40)) for i in range(10)]
         + [post(i, "公众号", random.randint(5, 300), random.randint(0, 8)) for i in range(6)])

zs_count = sum(1 for p in posts if p["platform"] == "知识星球")
social = {
    "version": 1,
    "generatedAt": FIXED_TODAY.isoformat() + "T12:00:00+08:00",
    "dataPolicy": "[CI fixture] 未知不计为 0；历史快照不冒充实时数据。",
    "accounts": [
        {"platform": "X", "account": "@ci_fixture", "profileUrl": "https://x.com/ci_fixture",
         "dashboardUrl": "https://analytics.x.com/", "asOf": "2026-09-29",
         "sourceKind": "公开账号与最近推文（CI fixture）", "freshness": "fresh",
         "metrics": {"posts": 743, "following": 80, "followers": 67,
                     "recentPublicViews": 12345, "samplePosts": 20}},
        {"platform": "公众号", "account": "示例公众号（CI fixture）", "profileUrl": "",
         "dashboardUrl": "https://mp.weixin.qq.com/", "asOf": "2026-09-01",
         "sourceKind": "素材库快照（CI fixture）", "freshness": "snapshot",
         "connectionState": "limited", "verified": False,
         "permissionReason": "[CI fixture] 示例：未认证订阅号没有文章统计接口权限。",
         "metrics": {"samplePosts": 6, "avgReads": 42, "detailPosts": 0, "avgCompletion": None}},
        {"platform": "小红书", "account": "示例小红书（CI fixture）", "profileUrl": "",
         "dashboardUrl": "https://creator.xiaohongshu.com/", "asOf": "2026-09-29",
         "sourceKind": "本人主页与公开笔记（CI fixture）", "freshness": "fresh",
         "metrics": {"posts": 62, "following": 53, "followers": 234,
                     "interactions": 2170, "samplePosts": 10}},
        {"platform": "知识星球", "account": "示例星球（CI fixture）", "profileUrl": "",
         "dashboardUrl": "https://wx.zsxq.com/", "asOf": "2026-09-01",
         "sourceKind": "导出明细（CI fixture）", "freshness": "snapshot",
         "metrics": {"posts": zs_count, "groups": 2, "detailedPosts": zs_count,
                     "perGroup": {"示例星球A": zs_count - 3, "示例星球B": 3}}},
    ],
    # todayPlan 的 id 必须是稳定小写 slug（wechat/zsxq/x/xiaohongshu）：
    # 页面按 id 决定优先级与「其他平台」折叠分组，用中文平台名当 id 会让这两条逻辑全部失效。
    "todayPlan": [
        {"id": pid, "platform": name, "date": FIXED_TODAY.isoformat(),
         "defaultStatus": "unknown", "url": "#", "actionUrl": "#"}
        for pid, name in (("wechat", "公众号"), ("zsxq", "知识星球"),
                          ("x", "X"), ("xiaohongshu", "小红书"))
    ],
    "posts": posts,
    "analysis": [
        {"postId": posts[0]["id"], "label": "X 表现较好", "tone": "ok",
         "reason": "[CI fixture] 公开浏览高于样本中位数；赞 3。"},
        {"postId": posts[20]["id"], "label": "知识星球需要复盘", "tone": "warn",
         "reason": "[CI fixture] 阅读低于同类中位数。"},
        {"postId": posts[35]["id"], "label": "公众号样本未成熟", "tone": "info",
         "reason": "[CI fixture] 发布不足 7 天，暂不评分。"},
    ],
    "weeklyRecap": {
        "weekStart": "2026-09-21", "generatedAt": FIXED_TODAY.isoformat() + "T12:00:00+08:00",
        "perPlatform": {p: {"posts": n, "thisWeek": 1}
                        for p, n in (("X", 20), ("小红书", 10), ("公众号", 6), ("知识星球", 15))},
        "best": {"platform": "X", "title": "[CI fixture] 本周最佳示例",
                 "url": posts[0]["url"], "reads": 800, "likes": 9,
                 "comments": 1, "date": "2026-09-22", "score": 828},
        "worst": {"platform": "公众号", "title": "[CI fixture] 本周最弱示例",
                  "url": "", "reads": 5, "likes": 0, "comments": 0,
                  "date": "2026-09-25", "score": 5},
        "note": "[CI fixture] 排名只用真实阅读/互动数据。",
    },
    "automation": [
        {"platform": "公众号", "state": "available", "label": "[CI fixture] 草稿凭据已就绪",
         "detail": "示例：APPID 与 Secret 从本机环境读取，未自动发布。", "dashboardUrl": "https://mp.weixin.qq.com/"},
        {"platform": "小红书", "state": "available", "label": "[CI fixture] 账号数据已接通",
         "detail": "示例：只读公开数据，不自动互动。", "dashboardUrl": "https://creator.xiaohongshu.com/"},
    ],
    # 知识库候选必须落在页面放行的那个 vault 里：页面只认固定 vault 的 obsidian:// 深链，
    # vault 名对不上时链接会被安全校验整条丢掉，候选区就只剩标题 —— 那是另一个分支，不是本夹具要测的。
    "knowledgeBase": {
        "available": True, "vault": VAULT, "totalNotes": 20, "matchedNotes": 3,
        "items": [
            {"title": "[CI fixture] 与内容相关的示例笔记", "relativePath": "notes/demo.md",
             "obsidianUrl": f"obsidian://open?vault={VAULT}&file=notes%2Fdemo.md",
             "snippet": "[CI fixture] 示例摘要：本地知识库候选。",
             "topics": ["示例"],
             "updatedAt": "2026-09-28T10:00:00"},
        ],
    },
    "sources": [
        {"name": "X 公开账号与最近推文（CI fixture）", "kind": "public-timeline",
         "asOf": "2026-09-29", "modifiedAt": FIXED_TODAY.isoformat() + "T12:00:00+08:00",
         "records": 20, "available": True},
        {"name": "知识星球导出明细（CI fixture）", "kind": "export",
         "asOf": "2026-09-01", "modifiedAt": FIXED_TODAY.isoformat() + "T12:00:00+08:00",
         "records": 15, "available": True},
    ],
}

# ── 写盘：默认拒绝覆盖真实数据 ─────────────────────────────────────────
# 这台机器上的 data.json 是用户真实的收益账本。夹具生成器一旦无条件写盘，
# 一次误跑就会把它冲成伪数据（已发生过一次）。所以默认只在目标不存在时写；
# 目标存在且不含夹具标记时直接退出，要覆盖必须显式 --force。
TARGETS = [
    ("data.json", data),
    ("sections.json", sections),
    ("social.json", social),
]


def is_fixture(path):
    """夹具文件必须自证身份：正文里带 [CI fixture] 标记。"""
    try:
        return "[CI fixture]" in path.read_text(encoding="utf-8")
    except OSError:
        return False


def main():
    force = "--force" in sys.argv[1:]
    out_dir = ROOT
    for i, arg in enumerate(sys.argv[1:]):
        if arg == "--out" and i + 2 <= len(sys.argv[1:]):
            out_dir = Path(sys.argv[1:][i + 1]).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    blocked = []
    for name, _ in TARGETS:
        target = out_dir / name
        if target.exists() and not is_fixture(target) and not force:
            blocked.append(name)
    if blocked:
        print("拒绝写入：以下文件存在且不是夹具，可能是真实数据：", file=sys.stderr)
        for name in blocked:
            print(f"  · {out_dir / name}", file=sys.stderr)
        print("确认要覆盖请加 --force；只想生成到别处请用 --out <目录>。", file=sys.stderr)
        return 1

    for name, payload in TARGETS:
        (out_dir / name).write_text(json.dumps(payload, ensure_ascii=False, indent=1))
    n = len(data["earnings"])
    print(f"CI fixture 已生成于 {out_dir}：data.json({n} 条) / "
          f"sections.json(3 区 {len(news_items)}+10+12 条) / social.json({len(posts)} 条)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
