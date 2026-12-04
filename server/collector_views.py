"""
[INPUT]: 旧版或新版的自媒体快照与已启用插件。
[OUTPUT]: 返回仅包含启用来源的快照，重新计算周汇总。
[POS]: 供在线页面、离线导出与周报共用。
[PROTOCOL]: Update this header on change, then check GEMINI.md
"""
import datetime as dt
import re

from server.standard_collectors import inventory

ROWS = ("accounts", "posts", "sources", "todayPlan", "automation")
FIELDS = (*ROWS, "analysis")
LABELS = {"x": "X", "xhs": "小红书"}


def belongs(row, key):
    if row.get("collector"):
        return row["collector"] == key
    label = LABELS.get(key)
    return bool(label and str(row.get("platform") or row.get("name") or "").startswith(label))


def legacy_note_time(row):
    """只识别上一版按编号生成、且未经平台核实的时间。"""
    if row.get("publishedAtSource") or not belongs(row, "xhs"):
        return False
    note_id = re.fullmatch(r"xhs-([a-fA-F0-9]{24})", str(row.get("id") or ""))
    if not note_id:
        return False
    try:
        stamp = dt.datetime.fromisoformat(str(row.get("publishedAt")))
        return stamp.tzinfo is not None and stamp.timestamp() == int(note_id[1][:8], 16)
    except (ValueError, OSError, OverflowError):
        return False


def social_view(snapshot):
    if not snapshot:
        return snapshot
    enabled = {m["id"] for m in inventory() if m["enabled"]}
    tagged = {r["collector"] for field in FIELDS for r in snapshot.get(field, []) if r.get("collector")}
    hidden = (tagged | LABELS.keys()) - enabled
    if not hidden and not any(legacy_note_time(p) for p in snapshot.get("posts", [])):
        return snapshot
    from scripts.sync.social.knowledge import weekly_recap
    view = dict(snapshot)
    for field in FIELDS:
        view[field] = [row for row in snapshot.get(field, []) if not any(belongs(row, key) for key in hidden)]
    view["posts"] = [{**p, "publishedAt": None} if legacy_note_time(p) else p for p in view["posts"]]
    ids = {row.get("id") for row in view["posts"]}
    view["analysis"] = [row for row in view["analysis"] if row.get("postId") in ids]
    from datetime import date
    stamp = snapshot.get("generatedAt") or ""
    try:
        day = date.fromisoformat(stamp[:10])
    except ValueError:
        day = None
    view["weeklyRecap"] = weekly_recap(view["posts"], today=day)
    view["weeklyRecap"]["generatedAt"] = stamp
    run = dict(snapshot.get("syncRun") or {})
    syncs = [row.get("sync") or {} for row in view["accounts"]]
    run["updatedAccounts"] = sum(bool(row.get("updatedThisRun")) for row in syncs)
    for field, status in (("partialAccounts","partial"),("historyAccounts","history"),("notConnectedAccounts","not_connected"),("blockedAccounts","blocked")):
        run[field] = sum(row.get("status")==status for row in syncs)
    view["syncRun"] = run
    return view
