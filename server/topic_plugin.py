"""
[INPUT]: 公开选题包、当前发布版本、标准工作台数据库。
[OUTPUT]: 校验安装、升级、启停、回退与受信任页面读取。安装仅保存已核对的 HTML。
[POS]: 选题工具专用，版本和内容分表，未启用时拒绝运行。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
import base64
import hashlib
import json
from server import standard_collectors as packages, official_catalog as catalog, topic_store

ID = "lingyi/topics"
FORMAT = "daily-workbench.topics/1"
TRUSTED = {"1.3.0": "06a1e6d9bb3eed6c3d8882e21c4b772ed03f6578b120ad133fd3ba200a836fad",
           "1.2.0": "1b96a254ef1deb26c1c7fe8448c9e97e740a662e09f51113ea779ebe32bb0b5f"}
BLOB, AVAILABLE = catalog.BUNDLED_COMPANIONS["topics"]


def identify(blob):
    if not blob:
        return None, None
    digest = hashlib.sha256(blob).hexdigest()
    for version, expected in TRUSTED.items():
        if digest == expected:
            return version, digest
    raise ValueError("选题包未通过校验，请核对文件和工作台版本。")


def validate(package):
    if not (isinstance(package, dict) and package.get("id") == ID
            and package.get("format") == FORMAT and isinstance(package.get("html"), str)):
        raise ValueError("请选择选题库的 .wbplugin.json 安装文件。")
    blob = package["html"].encode()
    version, digest = identify(blob)
    if not version or package.get("version") != version or digest != package.get("sha256"):
        raise ValueError("版本或摘要与已审核的选题包不一致。")
    return version, blob


def _read(db):
    db.execute("CREATE TABLE IF NOT EXISTS topics_release (id INTEGER PRIMARY KEY, "
               "generation INTEGER NOT NULL, enabled INTEGER NOT NULL, current_html BLOB, previous_html BLOB)")
    return db.execute("SELECT generation,enabled,current_html,previous_html "
                      "FROM topics_release WHERE id=1").fetchone() or (0, 0, None, None)


def status():
    with packages.database() as db:
        gen, enabled, current, previous = _read(db)
    version, digest = identify(current)
    previous_version = identify(previous)[0] if previous else None
    info = catalog.COMPANIONS["topics"]
    return dict(id="topics", kind="writing", name=info["name"], description=info["description"],
                installed=bool(current), version=version or AVAILABLE, available=AVAILABLE,
                upgrade=bool(version and tuple(map(int, version.split("."))) < tuple(map(int, AVAILABLE.split(".")))),
                previous=previous_version, enabled=bool(enabled and current), generation=gen,
                integrity="sha256-"+base64.b64encode(bytes.fromhex(digest)).decode() if digest else None)


def active_release(db):
    generation, enabled, current, _ = _read(db)
    if not enabled or not current:
        raise topic_store.Disabled("请先启用选题库。")
    return generation, identify(current)[0], current


def active(db):
    return active_release(db)[2]


def change(body):
    action = body.get("action")
    generation = body.get("generation")
    if type(generation) is not int:
        raise ValueError("请刷新后重试。")
    if action == "install":
        with packages.database() as db:
            if _read(db)[0] != generation:
                raise topic_store.Conflict("选题插件已更新，请刷新后再操作。")
        # 在持有写锁之前获取固定发布包。上传文件不能扩大信任范围。
        package = body["package"] if "package" in body else json.loads(catalog.github_blob(BLOB, catalog.MAX_CODE))
        version, blob = validate(package)
    with packages.database() as db:
        db.execute("BEGIN IMMEDIATE")
        gen, enabled, current, previous = _read(db)
        if gen != generation:
            raise topic_store.Conflict("选题插件已更新，请刷新后再操作。")
        old = identify(current)[0]
        if action == "install":
            if old and tuple(map(int, version.split("."))) <= tuple(map(int, old.split("."))):
                raise ValueError("已安装相同或更高版本。")
            previous, current = current, blob
            enabled = enabled if old else 1
        elif action == "restore" and previous:
            identify(previous)
            previous, current = current, previous
            enabled = enabled if old else 1
        elif action == "uninstall" and current:
            previous, current, enabled = current, None, 0
        elif action in ("enable", "disable") and current:
            enabled = int(action == "enable")
        else:
            raise ValueError("当前状态不支持该操作。")
        db.execute("INSERT OR REPLACE INTO topics_release VALUES(1,?,?,?,?)",
                   (gen+1, enabled, current, previous))
    return status()
