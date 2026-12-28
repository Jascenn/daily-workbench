"""
[INPUT]: 官方 GitHub 插件库的 Git 树与固定版本、清单和采集脚本。
[OUTPUT]: 分开列出可安装采集包和配套插件，校验下载对象。
[POS]: 配套包只提取版本，不向浏览器传递其内容。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
import base64
import hashlib
import json
import re
from urllib.request import Request, urlopen

REPO = "Jascenn/daily-workbench-plugins"
RESERVED = {"zsxq", "wechat_mp", "kb"}
PACKAGE_ID = re.compile(r"[a-z][a-z0-9_-]{0,63}")
DIGEST = re.compile(r"[a-f0-9]{40}")
MAX_CODE = 512 * 1024

# 已发布的配套格式和离线目录。只信任本地文案，更新时按 Git 对象核对版本。
COMPANIONS = {
    "ai-collab": dict(package_id="ai-collab", format="daily-workbench.collab/1",
        name="AI 协作", description="查看任务回执与协作分析",
        requirement="需要支持 AI 协作的工作台，能在总览中显示任务回执、交接记录和协作分析。"),
    "ai-rework": dict(package_id="ai-rework", format="daily-workbench.rework/1",
        name="AI 返工记录", description="记录纠正事项，按周复查",
        requirement="需要同时开启 AI 协作和返工记录，并配置本机 Codex 或 Claude Code 会话来源，才能按周复盘。"),
    "ai-writing": dict(package_id="ai-writing", format="daily-workbench.writing/1",
        name="AI 写作", description="在创作中心使用九步写作提示词",
        requirement="需要配套工作台的创作中心和九步写作流程。手动复制提示词、粘贴结果，由你决定是否采纳。"),
    "topics": dict(package_id="lingyi/topics", format="daily-workbench.topics/1",
        name="选题库", description="从本地素材筛选选题，按需搜索 Reddit 和 YouTube",
        requirement="需要支持选题库沙箱和本地数据库的工作台，并信任此版本。使用配套工作台从文件安装。"),
    "workflows": dict(package_id="workflows", format="daily-workbench.workflows/1",
        name="工作流总览", description="查看任务关系、运行记录、时间轴和关联工具",
        requirement="需要配套工作台的工作流视图和本机 workflows.json。只能查看已配置的任务，不会执行工作流。"),
}
BUNDLED_COMPANIONS = {
    "ai-collab": ["edc15cdb734e02ea03d4443e4977b77adae508aa", "1.0.0"],
    "ai-rework": ["eb128725af9f6834664fd10825abb0419e75bcb2", "1.0.0"],
    "ai-writing": ["7c2e20268509f6863e337ed7530e3e095f9b1b3e", "1.0.0"],
    "topics": ["6f2163733fe1f8d3657d56d6ad52cdfd9fb420df", "1.3.0"],
    "workflows": ["edda01684e40f689b13966bb9118f4fb3bfba761", "1.0.0"],
}


def check_manifest(meta, key):
    try:
        card = meta["card"]
        if not (isinstance(meta["name"], str) and meta["name"].strip()
                and isinstance(meta["version"], str) and meta["id"] == key and PACKAGE_ID.fullmatch(key)
                and meta["provides"] == "social.posts.v1" and meta["slot"] == "media.accounts"
                and isinstance(card, dict) and all(isinstance(card.get(k), str) for k in ("label", "key"))
                and isinstance(card.get("metrics"), list) and all(isinstance(pair, list) and len(pair) == 2
                and all(isinstance(s, str) for s in pair) for pair in card["metrics"])):
            raise ValueError
        for field in ("description", "setup"):
            if field in meta and not isinstance(meta[field], str):
                raise ValueError
        words = meta.get("keywords", [])
        if not isinstance(words, list) or not all(isinstance(w, str) for w in words):
            raise ValueError
    except (KeyError, TypeError, ValueError, AttributeError):
        raise ValueError(f"采集包 {key} 的清单格式不正确。") from None
    fields = ("id", "name", "version", "description", "keywords", "provides", "slot", "setup", "card")
    return {field: meta[field] for field in fields if field in meta}


def fetch(path):
    request = Request("https://api.github.com" + path, headers={"User-Agent": "daily-workbench"})
    with urlopen(request, timeout=10) as response:
        raw = response.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ValueError("插件库响应过大。")
    return json.loads(raw)


def github_blob(sha, limit):
    if not isinstance(sha, str) or not DIGEST.fullmatch(sha):
        raise ValueError("插件库文件版本无效。")
    file = fetch(f"/repos/{REPO}/git/blobs/{sha}") or {}
    if (not isinstance(file, dict) or file.get("encoding") != "base64"
            or not isinstance(file.get("content"), str) or type(file.get("size")) is not int
            or not 0 < file["size"] <= limit):
        raise ValueError("插件库文件缺失或超过大小限制。")
    raw = base64.b64decode("".join(file["content"].split()), validate=True)
    digest = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    if len(raw) != file["size"] or digest != sha:
        raise ValueError("插件库文件校验失败。")
    return raw


def companion_rows(snapshot):
    return [dict(id=key, version=snapshot[key][1], name=spec["name"],
                 description=spec["description"], requirement=spec["requirement"])
            for key, spec in COMPANIONS.items() if key in snapshot]


def discover_companions(files, previous):
    found = {}
    for key, spec in COMPANIONS.items():
        entry = files.get(key + ".wbplugin.json")
        if not entry:
            continue
        sha = entry.get("sha")
        if not isinstance(sha, str) or not DIGEST.fullmatch(sha):
            raise ValueError("配套插件版本无效。")
        cached = previous.get(key)
        if cached and cached[0] == sha:
            found[key] = cached
            continue
        package = json.loads(github_blob(sha, MAX_CODE))
        if (not isinstance(package, dict) or package.get("format") != spec["format"]
                or package.get("id") != spec["package_id"] or not isinstance(package.get("version"), str)
                or not re.fullmatch(r"[0-9]{1,8}\.[0-9]{1,8}\.[0-9]{1,8}", package["version"])):
            raise ValueError(f"{spec['name']} 的配套包格式或版本无效。")
        found[key] = [sha, package["version"]]
    return found


def discover(cached, previous):
    tree = fetch(f"/repos/{REPO}/git/trees/main?recursive=1")
    if not isinstance(tree, dict) or tree.get("truncated") is not False or not isinstance(tree.get("tree"), list):
        raise ValueError("插件库目录不完整。")
    files = {entry["path"]: entry for entry in tree["tree"]
             if entry.get("type") == "blob" and entry.get("mode") in ("100644", "100755")}
    entries = []
    for path, entry in files.items():
        key, _, name = path.partition("/")
        if name != "plugin.json" or not PACKAGE_ID.fullmatch(key) or key in RESERVED or key in COMPANIONS:
            continue
        sha = entry["sha"]
        manifest = cached.get(sha)
        if manifest is None:
            manifest = json.loads(github_blob(sha, 32768))
        if not isinstance(manifest, dict):
            raise ValueError("插件清单格式无效。")
        if (manifest.get("provides"), manifest.get("slot")) != ("social.posts.v1", "media.accounts"):
            continue
        manifest = check_manifest(manifest, key)
        code = files.get(f"{key}/collector.py", {})
        if not DIGEST.fullmatch(code.get("sha", "")) or not 0 < code.get("size", 0) <= MAX_CODE:
            raise ValueError(f"采集包 {key} 的脚本缺失或过大。")
        entries.append((key, sha, json.dumps(manifest, ensure_ascii=False), code["sha"]))
    return entries, discover_companions(files, previous)
