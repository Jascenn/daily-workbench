"""
[INPUT]: 临时用户目录、标准采集包与旧版快照格式。
[OUTPUT]: 验证独立启停、重装校验及离线周汇总。
[POS]: 标准插件的本地回归入口。
[PROTOCOL]: Update this header on change, then check GEMINI.md
"""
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
from server import standard_collectors as packages
from server.collector_views import social_view
from plugins.xhs import collector as xhs


class StandardCollectorsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.dict(os.environ, {"HOME": folder.name})
        env.start()
        self.addCleanup(env.stop)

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
