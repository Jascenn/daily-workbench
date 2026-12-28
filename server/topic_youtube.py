"""
[INPUT]: 主机校验的搜索词、yt-dlp 和系统网络环境。
[OUTPUT]: 返回公开视频的编号、标题、频道、描述及可用的发布日期。
[POS]: 独立采集器。仅查询列表元数据，不取视频、字幕或浏览器凭据。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
import datetime as dt
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

VERSION = "1.0.0"


def executable():
    if os.getenv("WB_YT_DLP"):
        return os.environ["WB_YT_DLP"]
    for candidate in ("/opt/homebrew/bin/yt-dlp", "/usr/local/bin/yt-dlp", shutil.which("yt-dlp"),
                      str(Path.home()/".local/bin/yt-dlp")):
        if candidate and os.access(candidate, os.X_OK):
            return candidate
    raise FileNotFoundError("yt-dlp")


def parse(entries):
    rows = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        key = entry.get("id") or ""
        title = " ".join((entry.get("title") or "").split())[:300]
        if not re.fullmatch(r"[\w-]{11}", key, re.ASCII) or not title:
            continue
        stamp = entry.get("timestamp")
        pub = dt.datetime.fromtimestamp(stamp, dt.timezone.utc).isoformat() if stamp else ""
        rows[key] = dict(source="youtube", key="youtube:"+key, title=title,
                         body=" ".join((entry.get("description") or "").split())[:650],
                         sourceName=(entry.get("channel") or "")[:100], published=pub,
                         link="https://www.youtube.com/watch?v="+key)
    return list(rows.values())


def fetch(query):
    command = [executable(), "--ignore-config", "--no-cache-dir", "--flat-playlist", "--skip-download",
               "--socket-timeout", "12", "--retries", "0", "--extractor-retries", "0",
               "-J", "--", "ytsearch12:"+query]
    p = subprocess.run(command, capture_output=True, timeout=32, check=True)
    return parse(json.loads(p.stdout)["entries"])
