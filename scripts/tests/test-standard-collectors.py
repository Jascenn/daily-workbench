"""
[INPUT]: 临时用户目录、标准采集包与旧版快照格式。
[OUTPUT]: 验证独立启停、重装校验及离线周汇总。
[POS]: 标准插件的本地回归入口。
[PROTOCOL]: Update this header on change, then check GEMINI.md
"""
from io import BytesIO
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from server import standard_collectors as packages
from server.collector_views import social_view


class StandardCollectorsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.dict(os.environ, {"HOME": folder.name})
        env.start()
        self.addCleanup(env.stop)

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
