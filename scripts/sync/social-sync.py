#!/usr/bin/env python3
# [INPUT]: 采集包与其他运营数据源
# [OUTPUT]: 构建和更新自媒体快照
# [POS]: 同步入口
# [PROTOCOL]: Update this header on change, then check GEMINI.md
"""生成自媒体与知识库只读快照 social.json（编排入口）。

具体平台抓手已拆分至 scripts/sync/social/ 插件包：
  * common.py    —— 路径常量、时间/表格/PDF/命令行基础工具
  * zsxq.py      —— 知识星球（zsxq-cli → Web API → 历史导出）
  * wechat_mp.py —— 微信公众号（官方 API + mpdt 本地库）
  * plugins/     —— 从本机安装副本读取 X 与小红书数据
  * knowledge.py —— Obsidian 知识库只读索引、自动化状态与周汇总

用法：
  python3 scripts/sync/social-sync.py                     # 全量刷新
  python3 scripts/sync/social-sync.py --only zsxq         # 单平台增量快刷（zsxq/x/xhs/wechat_mp/kb）
  python3 scripts/sync/social-sync.py --check             # 校验现有 social.json
"""
from __future__ import annotations

import datetime as dt
import fcntl
import subprocess
from concurrent.futures import ThreadPoolExecutor
import json
import os
import sys
from pathlib import Path

_SYNC_DIR = str(Path(__file__).resolve().parent)
if _SYNC_DIR not in sys.path:
    sys.path.insert(0, _SYNC_DIR)

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from server import standard_collectors
from server.collector_views import FIELDS, LABELS, ROWS, belongs

from social.common import (  # noqa: E402,F401
    ROOT, OUT, KNOWLEDGE_VAULT, XREACH_SESSION, OPENCLAW_ENV, WECHAT_PUSH,
    XHS_PIPELINE, MCPORTER_CONFIG, X_PDF, ZSXQ_XLSX, ZSXQ_CSV, ZSXQ_TOKEN,
    ZSXQ_GROUPS, MPDT_BIN, MPDT_PROFILE, XML_NS,
    bind_entry_globals, now_iso, annotate_sync_status, safe_http_url,
    column_index, read_simple_xlsx, parse_date, freshness_fields, file_time,
    env_flags, env_values, tool_binary, xreach_ready, run_json, metric_int, pdf_text,
)
from social.zsxq import (  # noqa: E402,F401
    ZSXQ_CLI, ZSXQ_DASHBOARD_FIELDS,
    _find_cli, _cli_env, _zsxq_cli_json, zsxq_cli_dashboard,
    _zsxq_plain, _zsxq_hashtag_names, _zsxq_excerpt, _zsxq_topic_to_post,
    zsxq_cli_map, zsxq_cli_snapshot, zsxq_live_snapshot, zsxq_snapshot,
)
from social.wechat_mp import wechat_api_snapshot, mpdt_snapshot  # noqa: E402,F401
from social.knowledge import automation, knowledge_snapshot, weekly_recap  # noqa: E402,F401

bind_entry_globals(globals())


def build(previous=None) -> dict[str, object]:
    attempted_at = now_iso()
    # 知识星球三条通道，按可靠性排序：zsxq-cli（登录态，最稳）→ Web API Cookie → 历史导出。
    zsxq_live, zsxq_live_posts = zsxq_cli_snapshot()
    if not zsxq_live_posts:
        zsxq_live, zsxq_live_posts = zsxq_live_snapshot()
    zsxq, zsxq_posts, zsxq_analysis = zsxq_snapshot()
    wechat, wechat_posts, wechat_analysis, wechat_status = wechat_api_snapshot()
    mpdt, mpdt_posts, mpdt_status = mpdt_snapshot()
    # The output timestamp is the snapshot build time, not a claim that every
    # platform returned fresh data.  Record the distinction on each account.
    official_connection = str(wechat.get("connectionState") or "")
    official_has_data = bool(wechat_posts) or bool(wechat.get("metrics"))
    official_sync_status = (
        "blocked" if official_connection == "blocked" else
        "updated" if official_connection == "connected" and official_has_data else
        "partial" if official_connection in {"connected", "limited"} else
        "not_connected"
    )
    official_reason = (
        "本轮官方 API 返回了可用数据。" if official_sync_status == "updated" else
        "本轮官方 API 返回了部分数据，仍有统计权限缺口。" if official_sync_status == "partial" else
        str(wechat.get("note") or "官方 API 本轮没有返回可用数据。")
    )
    mpdt_sync_status = (
        "updated" if mpdt_posts and mpdt_status.get("state") == "available" else
        "partial" if mpdt_posts else
        "not_connected"
    )
    mpdt_reason = (
        "本轮 mpdt 抓取并导出了文章数据。" if mpdt_sync_status == "updated" else
        str(mpdt_status.get("detail") or "沿用本地历史库，未获得本轮新数据。")
    )
    if mpdt and mpdt_posts:
        annotate_sync_status(mpdt, attempted_at=attempted_at, status=mpdt_sync_status,
                             reason=mpdt_reason, source="mpdt", updated=mpdt_sync_status == "updated")
    annotate_sync_status(wechat, attempted_at=attempted_at, status=official_sync_status,
                         reason=official_reason, source="公众号官方 API",
                         updated=official_sync_status == "updated")

    zsxq_sync_status = (
        "updated" if zsxq_live_posts else
        "partial" if zsxq_live is not None else
        "history" if zsxq_posts else
        "not_connected"
    )
    # 数据实际来自哪条通道，就写哪条：CLI 与 Web API 都叫"登录态"，
    # 但排障时差别很大（CLI 挂了通常是没登录/没装，API 挂了通常是 Cookie 过期）。
    zsxq_source = (
        str((zsxq_live or {}).get("sourceKind") or "").strip()
        or ("知识星球 Web API" if zsxq_live is not None else "知识星球历史导出")
    )
    annotate_sync_status(
        zsxq_live or zsxq, attempted_at=attempted_at, status=zsxq_sync_status,
        reason=("本轮通过 %s 返回话题数据。" % zsxq_source if zsxq_live_posts else
                "本轮已尝试登录态通道但没有返回话题，字段保持为空。" if zsxq_live is not None else
                "本轮未取到登录态数据，沿用历史导出。" if zsxq_posts else
                "没有可用的知识星球登录态或历史导出。"),
        source=zsxq_source,
        updated=bool(zsxq_live_posts),
    )
    # 实时登录态优先；拉不到时退回历史导出，不合并去重冒充双份样本。
    zsxq_merged = zsxq_live or zsxq
    zsxq_posts_merged = zsxq_live_posts or zsxq_posts
    posts = wechat_posts + mpdt_posts + zsxq_posts_merged
    # analysis 里可能引用上一轮数据源的旧文章 ID（如官方 API 换成 mpdt 后），渲染前过滤到真实存在的 posts。
    post_ids = {str(p.get("id")) for p in posts}
    analysis = [a for a in (wechat_analysis + zsxq_analysis) if a.get("postId") in post_ids]
    knowledge = knowledge_snapshot()
    accounts = [
        # mpdt 有真实统计时用它替换官方 API 快照（未认证订阅号拿不到 datacube）。
        (mpdt if mpdt and (mpdt.get("metrics") or {}) else wechat),
        zsxq_merged,
    ]
    today = dt.date.today().isoformat()
    snapshot = {
        "version": 2,
        "generatedAt": now_iso(),
        "syncRun": {
            "attemptedAt": attempted_at,
            "completedAt": now_iso(),
            "status": "completed",
            "updatedAccounts": sum(1 for a in accounts if (a.get("sync") or {}).get("updatedThisRun")),
            "historyAccounts": sum(1 for a in accounts if (a.get("sync") or {}).get("status") == "history"),
            "partialAccounts": sum(1 for a in accounts if (a.get("sync") or {}).get("status") == "partial"),
            "blockedAccounts": sum(1 for a in accounts if (a.get("sync") or {}).get("status") == "blocked"),
            "notConnectedAccounts": sum(1 for a in accounts if (a.get("sync") or {}).get("status") == "not_connected"),
        },
        "dataPolicy": "未知不计为 0；历史快照不冒充实时数据；原创与转发分开分析。generatedAt 只表示快照生成时间。",
        "accounts": accounts,
        "todayPlan": [
            {"id": "wechat", "platform": "公众号", "date": today, "defaultStatus": "unknown", "url": "https://mp.weixin.qq.com/", "actionUrl": "https://mp.weixin.qq.com/"},
            {"id": "zsxq", "platform": "知识星球", "date": today, "defaultStatus": "unknown", "url": "https://wx.zsxq.com/", "actionUrl": "https://wx.zsxq.com/"},
        ],
        "posts": posts,
        "analysis": analysis,
        "weeklyRecap": weekly_recap(posts),
        "automation": automation() + [
            {"platform": "公众号数据", "dashboardUrl": "https://mp.weixin.qq.com/", **(mpdt_status if mpdt_posts else wechat_status)},
            {"platform": "知识星球数据", "dashboardUrl": "https://wx.zsxq.com/",
             **({"state": "available", "label": "登录态已接通", "detail": "网页登录态只读拉取最近话题。"}
                if zsxq_live else {"state": "partial", "label": "历史快照 + 可选实时通道",
                                   "detail": f"把 wx.zsxq.com 的 zsxq_access_token Cookie 存到 {ZSXQ_TOKEN} 即可实时拉取；当前仍用历史导出。"})},
        ],
        "knowledgeBase": knowledge,
        "sources": [
            {"name": "公众号官方 API", "kind": "official-readonly", "asOf": wechat.get("asOf"), "modifiedAt": now_iso() if wechat.get("sync", {}).get("updatedThisRun") else None, "records": len(wechat_posts), "available": bool(wechat_posts) or wechat.get("connectionState") in {"blocked", "connected", "limited"}, "state": wechat_status.get("state"), "note": wechat_status.get("detail"), "syncStatus": (wechat.get("sync") or {}).get("status"), "attemptedAt": (wechat.get("sync") or {}).get("attemptedAt")},
            {"name": "公众号 mpdt 本地库", "kind": "login-state-readonly", "asOf": (mpdt or {}).get("asOf"), "modifiedAt": now_iso() if mpdt and mpdt.get("sync", {}).get("updatedThisRun") else None, "records": len(mpdt_posts), "available": bool(mpdt_posts), "note": "复用本机 Chrome 登录态（mpdt fetch），只读抓取发表列表与文章统计。", "syncStatus": (mpdt.get("sync") or {}).get("status") if mpdt else "not_connected", "attemptedAt": (mpdt.get("sync") or {}).get("attemptedAt") if mpdt else attempted_at},
            {"name": "知识星球 Web API", "kind": "login-state-readonly", "asOf": (zsxq_live or {}).get("asOf"), "modifiedAt": now_iso() if zsxq_live_posts else None, "records": len(zsxq_live_posts), "available": zsxq_live is not None, "note": "zsxq_access_token Cookie 只读拉取；无 token 时用历史导出。", "syncStatus": "updated" if zsxq_live_posts else "partial" if zsxq_live is not None else "not_connected", "attemptedAt": attempted_at},
            {"name": "知识星球历史全量导出", "kind": "post-export", "asOf": zsxq.get("asOf"), "modifiedAt": file_time(ZSXQ_CSV), "records": int((zsxq.get("metrics") or {}).get("posts") or 0), "available": ZSXQ_CSV.exists(), "syncStatus": "history", "updatedThisRun": False, "attemptedAt": attempted_at, "reason": "仅作历史回退，不代表本轮平台数据已更新。"},
            {"name": "知识星球近 41 条明细导出", "kind": "post-export", "asOf": zsxq.get("asOf"), "modifiedAt": file_time(ZSXQ_XLSX), "records": len(zsxq_posts), "available": ZSXQ_XLSX.exists(), "syncStatus": "history", "updatedThisRun": False, "attemptedAt": attempted_at, "reason": "本地导出只提供历史内容，不能当作实时平台数据。"},
            {"name": "Obsidian-Tech 本地知识库", "kind": "local-knowledge", "asOf": dt.date.today().isoformat(), "modifiedAt": file_time(KNOWLEDGE_VAULT), "records": knowledge["matchedNotes"], "available": KNOWLEDGE_VAULT.is_dir(), "syncStatus": "updated" if KNOWLEDGE_VAULT.is_dir() else "not_connected", "updatedThisRun": KNOWLEDGE_VAULT.is_dir(), "attemptedAt": attempted_at, "reason": "本轮重新读取本地知识库索引。" if KNOWLEDGE_VAULT.is_dir() else "本地知识库目录不存在。"},
        ],
    }

    previous = previous or {}
    # 完整刷新保留关闭来源的历史。各视图按当前开关过滤。
    for field in FIELDS:
        if field == "analysis":
            old_ids = {row["id"] for row in previous.get("posts", []) if any(belongs(row, k) for k in LABELS)}
            snapshot[field].extend(row for row in previous.get(field, []) if row.get("postId") in old_ids)
        else:
            snapshot[field].extend(row for row in previous.get(field, []) if any(belongs(row, k) for k in LABELS))
    merge_packages(snapshot, previous, set(LABELS))
    return snapshot


def validate_snapshot(obj: dict[str, object]) -> list[str]:
    errors: list[str] = []
    if not isinstance(obj.get("generatedAt"), str):
        errors.append("generatedAt missing")
    run = obj.get("syncRun")
    if not isinstance(run, dict) or not isinstance(run.get("attemptedAt"), str):
        errors.append("syncRun.attemptedAt missing")
    accounts = obj.get("accounts")
    if not isinstance(accounts, list) or not accounts:
        errors.append("accounts missing")
    else:
        for account in accounts:
            if not isinstance(account, dict):
                errors.append("account is not an object")
                continue
            sync = account.get("sync")
            if not isinstance(sync, dict) or sync.get("status") not in {"updated", "partial", "history", "not_connected", "blocked"}:
                errors.append(f"{account.get('platform', 'unknown')}: invalid sync status")
    sources = obj.get("sources")
    if not isinstance(sources, list) or not sources:
        errors.append("sources missing")
    else:
        for source in sources:
            if not isinstance(source, dict):
                errors.append("source is not an object")
                continue
            if not isinstance(source.get("attemptedAt"), str):
                errors.append(f"{source.get('name', 'unknown')}: attemptedAt missing")
            if source.get("syncStatus") not in {"updated", "partial", "history", "not_connected", "blocked"}:
                errors.append(f"{source.get('name', 'unknown')}: invalid sync status")
    return errors


ONLY_PLATFORMS = {
    "zsxq": "知识星球",
    "wechat_mp": "公众号",
    "x": "X",
    "xhs": "小红书",
    "kb": "知识库",
}


def build_partial(existing: dict[str, object], targets: set[str]) -> dict[str, object]:
    """按平台增量刷新，只抓取指定目标并合并进现有 social.json，避免每次全量跑 100 秒。"""
    attempted_at = now_iso()
    merged = json.loads(json.dumps(existing, ensure_ascii=False))
    accounts = list(merged.get("accounts") or [])
    posts = list(merged.get("posts") or [])
    analysis = list(merged.get("analysis") or [])

    def _replace_platform(platform_name: str, new_account: dict | None, new_posts: list[dict], new_analysis: list[dict]):
        nonlocal accounts, posts, analysis
        if new_account is not None:
            replaced = False
            for idx, acc in enumerate(accounts):
                if isinstance(acc, dict) and acc.get("platform") == platform_name:
                    accounts[idx] = new_account
                    replaced = True
                    break
            if not replaced:
                accounts.append(new_account)
        old_ids = {str(p.get("id")) for p in posts if isinstance(p, dict) and p.get("platform") == platform_name}
        posts = [p for p in posts if not (isinstance(p, dict) and p.get("platform") == platform_name)] + new_posts
        analysis = [a for a in analysis if a.get("postId") not in old_ids] + new_analysis

    if "zsxq" in targets:
        zsxq_live, zsxq_live_posts = zsxq_cli_snapshot()
        if not zsxq_live_posts:
            zsxq_live, zsxq_live_posts = zsxq_live_snapshot()
        zsxq, zsxq_posts, zsxq_analysis = zsxq_snapshot()
        zsxq_sync_status = (
            "updated" if zsxq_live_posts else
            "partial" if zsxq_live is not None else
            "history" if zsxq_posts else
            "not_connected"
        )
        zsxq_source = (
            str((zsxq_live or {}).get("sourceKind") or "").strip()
            or ("知识星球 Web API" if zsxq_live is not None else "知识星球历史导出")
        )
        acc = zsxq_live or zsxq
        annotate_sync_status(
            acc, attempted_at=attempted_at, status=zsxq_sync_status,
            reason=("本轮通过 %s 返回话题数据。" % zsxq_source if zsxq_live_posts else
                    "本轮已尝试登录态通道但没有返回话题，字段保持为空。" if zsxq_live is not None else
                    "本轮未取到登录态数据，沿用历史导出。" if zsxq_posts else
                    "没有可用的知识星球登录态或历史导出。"),
            source=zsxq_source, updated=bool(zsxq_live_posts),
        )
        _replace_platform("知识星球", acc, zsxq_live_posts or zsxq_posts, zsxq_analysis)

    if "wechat_mp" in targets:
        wechat, wechat_posts, wechat_analysis, _ = wechat_api_snapshot()
        mpdt, mpdt_posts, mpdt_status = mpdt_snapshot()
        official_connection = str(wechat.get("connectionState") or "")
        official_has_data = bool(wechat_posts) or bool(wechat.get("metrics"))
        official_sync_status = (
            "blocked" if official_connection == "blocked" else
            "updated" if official_connection == "connected" and official_has_data else
            "partial" if official_connection in {"connected", "limited"} else
            "not_connected"
        )
        annotate_sync_status(
            wechat, attempted_at=attempted_at, status=official_sync_status,
            reason=str(wechat.get("note") or "公众号官方 API 已刷新。"),
            source="公众号官方 API", updated=official_sync_status == "updated",
        )
        if mpdt and mpdt_posts:
            mpdt_sync_status = "updated" if mpdt_status.get("state") == "available" else "partial"
            annotate_sync_status(
                mpdt, attempted_at=attempted_at, status=mpdt_sync_status,
                reason=str(mpdt_status.get("detail") or "mpdt 已刷新。"),
                source="mpdt", updated=mpdt_sync_status == "updated",
            )
        chosen = mpdt if mpdt and (mpdt.get("metrics") or {}) else wechat
        _replace_platform("公众号", chosen, wechat_posts + mpdt_posts, wechat_analysis)

    if "kb" in targets:
        merged["knowledgeBase"] = knowledge_snapshot()

    post_ids = {str(p.get("id")) for p in posts if isinstance(p, dict)}
    merged["generatedAt"] = now_iso()
    merged["accounts"] = accounts
    merged["posts"] = posts
    merged["analysis"] = [a for a in analysis if a.get("postId") in post_ids]
    merged["weeklyRecap"] = weekly_recap(posts)
    merged["syncRun"] = {
        "attemptedAt": attempted_at,
        "completedAt": now_iso(),
        "status": "completed",
        "only": sorted(targets),
        "updatedAccounts": sum(1 for a in accounts if (a.get("sync") or {}).get("updatedThisRun")),
        "historyAccounts": sum(1 for a in accounts if (a.get("sync") or {}).get("status") == "history"),
        "partialAccounts": sum(1 for a in accounts if (a.get("sync") or {}).get("status") == "partial"),
        "blockedAccounts": sum(1 for a in accounts if (a.get("sync") or {}).get("status") == "blocked"),
        "notConnectedAccounts": sum(1 for a in accounts if (a.get("sync") or {}).get("status") == "not_connected"),
    }
    merge_packages(merged, existing, targets)
    return merged


def merge_packages(snapshot, previous, targets):
    """采集包独立执行。失败保留旧记录，并将本次状态带入周报。"""
    selected = [(key, meta, code) for key, meta, code in standard_collectors.active_packages()
                if key in targets]
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [(key, meta, pool.submit(standard_collectors.run, code)) for key, meta, code in selected]
        for key, meta, future in jobs:
            merge_package_result(snapshot, previous, key, meta, future)
    snapshot["weeklyRecap"] = weekly_recap(snapshot.get("posts", []))
    syncs = [r.get("sync") or {} for r in snapshot.get("accounts", [])]
    run = snapshot["syncRun"]
    run["updatedAccounts"] = sum(bool(s.get("updatedThisRun")) for s in syncs)
    for field, status in (("historyAccounts", "history"), ("partialAccounts", "partial"),
                          ("blockedAccounts", "blocked"), ("notConnectedAccounts", "not_connected")):
        run[field] = sum(s.get("status") == status for s in syncs)


def merge_package_result(snapshot, previous, key, meta, future):
    label = meta["name"]
    def belongs(row):
        return row.get("collector") == key or (not row.get("collector") and
                str(row.get("platform") or row.get("name") or "").startswith(label))
    history = {field: [r for r in previous.get(field, []) if belongs(r)] for field in ROWS}
    old_ids = {r.get("id") for r in history["posts"]}
    old_analysis = [r for r in previous.get("analysis", []) if r.get("postId") in old_ids]
    try:
        result = future.result()
        account = result["accounts"][0]
        status = account["sync"]["status"]
        if status not in ("updated", "partial", "history", "not_connected", "blocked"):
            raise ValueError("未知采集状态")
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as exc:
        result = {field: list(history[field]) for field in ROWS}
        account = dict(next(iter(history["accounts"]), {"platform": label, "metrics": {}}))
        annotate_sync_status(account, attempted_at=now_iso(), status="blocked", source=label,
                             reason=f"本轮采集失败（{type(exc).__name__}）。")
        result["accounts"] = [account]
        result["sources"] = [{"name": label, "available": False, "syncStatus": "blocked", "attemptedAt": now_iso()}]
        result["analysis"] = old_analysis
        status = "blocked"
    if not result["posts"] and status != "updated":
        if history["accounts"] and not account.get("asOf"):
            account = {**history["accounts"][0], "sync": account["sync"]}
            result["accounts"] = [account]
        result["posts"] = history["posts"]
        result["analysis"] = old_analysis
    if key == "x" and not any(row.get("platform") == "X 草稿" for row in result["automation"]):
        import importlib.util
        draft_ready = importlib.util.find_spec("patchright") is not None
        result["automation"].append({
            "platform": "X 草稿", "state": "review" if draft_ready else "missing",
            "label": "草稿入口待验证" if draft_ready else "缺少草稿运行依赖",
            "detail": "草稿需在 X 中确认。", "dashboardUrl": "https://x.com/compose/post",
        })
    account["card"] = meta["card"]
    for field in ROWS:
        rows = [r for r in snapshot.get(field, []) if not belongs(r)]
        rows.extend({**r, "collector": key} for r in result[field])
        snapshot[field] = rows
    snapshot["analysis"] = [r for r in snapshot.get("analysis", [])
                            if r.get("collector") != key and r.get("postId") not in old_ids]
    snapshot["analysis"].extend({**r, "collector": key} for r in result["analysis"])


def main() -> int:
    with (OUT.parent / ".social-sync.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return sync()


def sync() -> int:
    args = sys.argv[1:]
    if "--check" in args:
        try:
            obj = json.loads(OUT.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            print(f"snapshot validation failed: {error}", file=sys.stderr)
            return 8
        errors = validate_snapshot(obj)
        if errors:
            print("snapshot validation failed: " + "; ".join(errors), file=sys.stderr)
            return 8
        print(f"valid {OUT.name}: {len(obj.get('posts') or [])} post rows, {len(obj.get('accounts') or [])} accounts")
        return 0

    only_targets: set[str] = set()
    for i, a in enumerate(args):
        if a == "--only" and i + 1 < len(args):
            only_targets.update(t.strip() for t in args[i + 1].split(",") if t.strip())
        elif a.startswith("--only="):
            only_targets.update(t.strip() for t in a.split("=", 1)[1].split(",") if t.strip())

    if only_targets:
        unknown = only_targets - set(ONLY_PLATFORMS)
        if unknown:
            print(f"unknown --only target(s): {', '.join(sorted(unknown))} (valid: {', '.join(sorted(ONLY_PLATFORMS))})",
                  file=sys.stderr)
            return 2
        enabled = {entry["id"] for entry in standard_collectors.inventory() if entry["enabled"]}
        only_targets -= set(LABELS) - enabled
        if not only_targets:
            return 0
        if not OUT.exists() and only_targets <= set(LABELS):
            obj = build_partial({"version": 2}, only_targets)
        elif OUT.exists():
            existing = json.loads(OUT.read_text(encoding="utf-8"))
            obj = build_partial(existing, only_targets)
        else:
            obj = build()
    else:
        obj = build(json.loads(OUT.read_text()) if OUT.exists() else {})
    errors = validate_snapshot(obj)
    if errors:
        print("snapshot validation failed: " + "; ".join(errors), file=sys.stderr)
        return 8
    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, OUT)
    print(f"wrote {OUT.name}: {len(obj['posts'])} post rows, {len(obj['accounts'])} accounts; updated {obj['syncRun']['updatedAccounts']}, partial {obj['syncRun']['partialAccounts']}, history {obj['syncRun']['historyAccounts']}, blocked {obj['syncRun']['blockedAccounts']}, not_connected {obj['syncRun']['notConnectedAccounts']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
