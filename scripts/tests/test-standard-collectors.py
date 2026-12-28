"""
[INPUT]: 临时用户目录、标准采集包与旧版快照格式。
[OUTPUT]: 验证安装、离线周汇总和配套插件兼容边界。
[POS]: 标准插件的本地回归入口。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
import base64
import hashlib
from io import BytesIO
import json
import time
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from server import official_catalog
from server import standard_collectors as packages
from server.collector_views import social_view
from plugins.xhs import collector as xhs


def catalog_fixture():
    """隔离的第三个插件用于验证宿主从未内置过的编号。"""
    key = "sample-feed"
    meta = {**packages.manifest("x"), "id": key, "name": "订阅采集", "keywords": ["feed"],
            "description": "测试订阅采集", "setup": "仅用于回归测试"}
    result = {"accounts": [{"platform": meta["name"], "metrics": {"followers": 7}, "sync": {"status": "updated"}}],
              "posts": [], "analysis": [], "todayPlan": [], "automation": [],
              "sources": [{"name": meta["name"], "syncStatus": "updated", "attemptedAt": "2026-12-04T00:00:00Z"}]}
    files = {"plugin.json": json.dumps(meta).encode(), "collector.py": ("print(" + repr(json.dumps(result)) + ")").encode()}
    tree = {"truncated": False, "tree": []}
    responses = {f"/repos/{official_catalog.REPO}/git/trees/main?recursive=1": tree}
    for name, raw in files.items():
        sha = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
        tree["tree"].append({"path": key + "/" + name, "sha": sha, "type": "blob", "mode": "100644", "size": len(raw)})
        responses[f"/repos/{official_catalog.REPO}/git/blobs/{sha}"] = {
            "encoding": "base64", "content": base64.b64encode(raw).decode(), "size": len(raw)}
    return responses


class StandardCollectorsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.dict(os.environ, {"HOME": folder.name})
        env.start()
        self.addCleanup(env.stop)

    def test_companions_are_read_only(self):
        self.assertEqual([i["id"] for i in packages.inventory()], ["x", "xhs"])
        self.assertEqual(len(packages.companions()), 5)
        for key in [*official_catalog.COMPANIONS, "lingyi/topics"]:
            for operation in ("install", "enable", "disable", "uninstall"):
                with self.assertRaises(ValueError):
                    packages.change(key, operation)
        self.assertEqual(len(packages.active_packages()), 2)

    def test_updated_companion_is_metadata_only(self):
        responses = catalog_fixture()
        tree = next(iter(responses.values()))
        new = dict(id="lingyi/topics", format="daily-workbench.topics/1", version="1.3.0",
                   html="ignore-html", name="ignore-name")

        def publish_row():
            raw = json.dumps(new).encode()
            sha = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
            tree["tree"] = [dict(path="topics.wbplugin.json", type="blob", mode="100644", sha=sha, size=len(raw))]
            responses[f"/repos/{official_catalog.REPO}/git/blobs/{sha}"] = {
                "encoding": "base64", "size": len(raw), "content": base64.b64encode(raw).decode()}

        with patch.object(official_catalog, "fetch", side_effect=responses.__getitem__) as fetch:
            publish_row()
            packages.refresh_catalog()
            packages.refresh_catalog()
            self.assertEqual(fetch.call_count, 3)  # 两次目录，版本未变时不再读取包。
            self.assertEqual(packages.companions()[0]["version"], "1.3.0")
            self.assertNotIn("ignore-", json.dumps(packages.companions()))
            with packages.database() as db:
                self.assertNotIn("ignore-", db.execute("SELECT versions FROM companion_snapshot").fetchone()[0])
            new["id"] = "other"
            publish_row()
            with self.assertRaises(ValueError):
                packages.refresh_catalog()
            self.assertEqual(packages.companions()[0]["version"], "1.3.0")
            tree["tree"].clear()
            packages.refresh_catalog()
            self.assertEqual(packages.companions(), [])

    def test_catalog_network_failure_preserves_local_state(self):
        packages.change("x", "disable")
        before = (packages.inventory(), packages.companions())
        with patch.object(official_catalog, "fetch", side_effect=TimeoutError):
            with self.assertRaises(TimeoutError):
                packages.refresh_catalog()
        self.assertEqual(before, (packages.inventory(), packages.companions()))

    def test_companion_cannot_be_reclassified_by_name(self):
        responses = catalog_fixture()
        tree = next(iter(responses.values()))
        for entry in tree["tree"]:
            entry["path"] = entry["path"].replace("sample-feed/", "ai-collab/")
        with patch.object(official_catalog, "fetch", side_effect=responses.__getitem__):
            packages.refresh_catalog()
        self.assertEqual([r["id"] for r in packages.inventory()], ["x", "xhs"])

    def test_discovered_package_lifecycle(self):
        responses = catalog_fixture()
        tree, _, code = responses.values()
        key = "sample-feed"
        snapshot = {"accounts": [{"platform": "订阅采集", "collector": key}]}
        with patch.object(official_catalog, "fetch", side_effect=responses.__getitem__) as fetch:
            packages.refresh_catalog()
            self.assertEqual(fetch.call_count, 2)
            self.assertFalse(next(m for m in packages.inventory() if m["id"] == key)["installed"])
            encoded = code["content"]
            code["content"] = base64.b64encode(b"wrong").decode()
            with self.assertRaises(ValueError):
                packages.change(key, "install")
            code["content"] = encoded
            packages.change(key, "install")
            _, _, installed = next(p for p in packages.active_packages() if p[0] == key)
            self.assertEqual(packages.run(installed)["accounts"][0]["metrics"]["followers"], 7)
            tree["truncated"] = True
            with self.assertRaises(ValueError):
                packages.refresh_catalog()
            tree.update(truncated=False, tree=[])
            packages.refresh_catalog()
        packages.change(key, "disable")
        self.assertFalse(social_view(snapshot)["accounts"])
        packages.change(key, "enable")
        self.assertEqual(social_view(snapshot), snapshot)
        packages.change(key, "uninstall")
        self.assertNotIn(key, [row["id"] for row in packages.inventory()])
        self.assertFalse(social_view(snapshot)["accounts"])

    def test_publication_precision_and_cache(self):
        target = "xhs-0123456789abcdef01234567"
        other = "xhs-fedcba987654321001234567"
        snapshot = Path.home() / "social.json"
        snapshot.write_text(json.dumps({"posts": [
            {"id": target, "publishedAt": "2026-11-29T00:01:23+08:00"},
            {"id": other, "publishedAt": "2026-12-02T09:45:00+08:00", "publishedAtSource": "platform"},
        ]}))
        posts = [{"id": target, "publishedAt": "2026-12-01"}, {"id": other, "publishedAt": None}]
        detail = {"data": {"note": {"noteId": target[4:], "time": 1796122843000}}}
        with patch.object(xhs, "OUT", snapshot), patch.object(xhs, "run_json", return_value=detail) as fetch:
            xhs.fill_publication_times(posts, {target: "sample", other: "sample"}, "mcporter", time.monotonic()+60)
            self.assertEqual(fetch.call_count, 1)
        self.assertEqual(posts[0]["publishedAt"], "2026-12-01T19:00:43+08:00")
        self.assertEqual(posts[1]["publishedAt"], "2026-12-02T09:45:00+08:00")
        for source, expected in [(None, None), ("2026-12-01", "2026-12-01")]:
            posts = [{"id": target, "publishedAt": source}]
            mismatch = {"data": {"note": {"noteId": "other", "time": 1796122843000}}}
            with patch.object(xhs, "OUT", snapshot), patch.object(xhs, "run_json", return_value=mismatch):
                xhs.fill_publication_times(posts, {target: "sample"}, "mcporter", time.monotonic()+60)
            self.assertEqual(posts[0]["publishedAt"], expected)

    def test_upgrade_preserves_settings(self):
        for enabled, previous in [(0, b"old"), (1, b"old"), (0, None)]:
            with packages.database() as db:
                db.execute("UPDATE packages SET enabled=?,code=? WHERE id='xhs'", (enabled, previous))
                db.execute("PRAGMA user_version=1")
            with packages.database() as db:
                flag, code = db.execute("SELECT enabled,code FROM packages WHERE id='xhs'").fetchone()
            self.assertEqual(flag, enabled)
            expected = (packages.CATALOG/"xhs/collector.py").read_bytes() if previous else None
            self.assertEqual(code, expected)

    def test_old_snapshot_does_not_display_inferred_time(self):
        note = {"platform": "小红书", "id": "xhs-6b0d9e040000000000000000",
                "publishedAt": "2026-12-01T00:02:12+08:00"}
        self.assertIsNone(social_view({"posts": [note]})["posts"][0]["publishedAt"])
        verified = {**note, "publishedAtSource": "platform"}
        self.assertEqual(social_view({"posts": [verified]})["posts"][0], verified)

    def test_upgrade_view_and_independent_reinstall(self):
        old = {"generatedAt": "2026-12-02T12:00:00+08:00",
               "posts": [{"platform": "X", "id": "x-old"}, {"platform": "小红书", "id": "note-old"}],
               "accounts": [{"platform": "X"}, {"platform": "小红书"}]}
        with patch.object(packages, "urlopen", side_effect=AssertionError("新装时访问网络")):
            self.assertEqual(social_view(old), old)
            self.assertTrue(all(row["enabled"] for row in packages.inventory()))
        packages.change("x", "disable")
        self.assertEqual([row["id"] for row in social_view(old)["posts"]], ["note-old"])
        self.assertEqual(social_view(old)["weeklyRecap"]["generatedAt"], old["generatedAt"])
        packages.change("x", "uninstall")
        with patch.object(packages, "urlopen", return_value=BytesIO(b"wrong")):
            with self.assertRaises(ValueError):
                packages.change("x", "install")
        self.assertEqual([key for key, _, _ in packages.active_packages()], ["xhs"])
        code = (packages.CATALOG / "x/collector.py").read_bytes()
        with patch.object(packages, "urlopen", return_value=BytesIO(code)):
            packages.change("x", "install")
        self.assertEqual(social_view(old), old)


if __name__ == "__main__":
    unittest.main()
