"""
[INPUT]: 官方 GitHub 插件库的 Git 树、清单和采集脚本。
[OUTPUT]: 列出兼容的插件，并按目录记录的 Git 对象校验下载。
[POS]: 设置刷新只读取清单。安装时才下载脚本。
[PROTOCOL]: Update this header on change, then check GEMINI.md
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


def discover(cached):
    tree = fetch(f"/repos/{REPO}/git/trees/main?recursive=1")
    if not isinstance(tree, dict) or tree.get("truncated") is not False or not isinstance(tree.get("tree"), list):
        raise ValueError("插件库目录不完整。")
    files = {entry["path"]: entry for entry in tree["tree"]
             if entry.get("type") == "blob" and entry.get("mode") in ("100644", "100755")}
    entries = []
    for path, entry in files.items():
        key, _, name = path.partition("/")
        if name != "plugin.json" or not PACKAGE_ID.fullmatch(key) or key in RESERVED:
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
    return entries
