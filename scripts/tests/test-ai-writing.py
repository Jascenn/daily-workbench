#!/usr/bin/env python3
"""
[INPUT]: 临时 HOME、离线声明样本、模拟的已登录与未登录请求。
[OUTPUT]: 校验安装和回退、九步格式、稿件隔离、冲突拦截和回读。
[POS]: 仅访问临时数据库。不连接模型、发布平台或真实知识库。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
import io
import json
import os
import sys
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from server import writing_plugin as plugin, writing_drafts as drafts, routes_collectors as routes


def package(version="1.0.0"):
    return dict(id="ai-writing", format="daily-workbench.writing/1", version=version,
                tasks=["核对第 %s 步" % i for i in range(1, 10)])


def article(title="安装说明"):
    return dict(title=title, angle="安装方法", sources="本机使用说明", outline="九步", body="第一版",
                picture="", channels=["独立博客"], versions={"独立博客": "博客文案"}, audit="", review="")


class Writing(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, {"HOME": tmp.name})
        env.start()
        self.addCleanup(env.stop)
        remote = patch.object(plugin.catalog, "github_blob", return_value=json.dumps(package()).encode())
        self.blob = remote.start()
        self.addCleanup(remote.stop)

    def change(self, action, **options):
        return plugin.change(dict(action=action, generation=plugin.status()["generation"], **options))

    def enable(self):
        self.change("install")
        self.change("toggle", enabled=True)

    def call(self, action, key="", **params):
        return drafts.handle(dict(action=action, id=key, generation=plugin.status()["generation"], **params))

    def test_fresh(self):
        self.assertFalse(plugin.status()["installed"])
        self.assertRaises(plugin.Inactive, drafts.handle, None)
        self.blob.assert_not_called()
        state = self.change("install")
        self.blob.assert_called_once_with(plugin.BLOB, 65536)
        self.assertFalse(state["enabled"] or state["studio"] or state["tasks"])
        self.assertRaises(plugin.Inactive, drafts.handle, None)

    def test_file(self):
        self.change("install", package=package("1.1.0"))
        self.blob.assert_not_called()
        self.assertEqual(self.change("toggle", enabled=True)["tasks"], package()["tasks"])

    def test_no_scripts_or_extra_fields(self):
        p = package()
        for k, v in (("id", "ai-collab"), ("format", "other"), ("version", "01.0.0"), ("tasks", []),
                     ("tasks", p["tasks"][:-1]), ("tasks", ["a"] * 10), ("script", "x"), ("url", "test")):
            self.assertRaises(ValueError, self.change, "install", package={**p, k: v})
        for bad in ("", "   ", "<script>", "x" * 601, "a\nb", None, 12):
            self.assertRaises(ValueError, self.change, "install", package=dict(p, tasks=[bad] * 9))
        self.assertEqual(plugin.status()["generation"], 0)

    def test_feature_switches(self):
        self.change("install")
        s = self.change("toggle", feature="ai", enabled=True)
        self.assertFalse(s["enabled"] or s["tasks"])
        self.assertRaises(plugin.Inactive, drafts.handle, None)
        self.assertTrue(self.change("toggle", feature="studio", enabled=True)["enabled"])
        s = self.change("toggle", feature="ai", enabled=False)
        self.assertTrue(s["studio"])
        self.assertFalse(s["tasks"])
        self.assertEqual(drafts.handle(None)["items"], [])
        self.assertRaises(ValueError, self.change, "toggle", feature="other", enabled=True)

    def test_version_and_restore(self):
        self.enable()
        self.assertRaises(ValueError, self.change, "install", package=package())
        newer = dict(package("1.10.0"), tasks=["新任务"] * 9)
        self.change("install", package=newer)
        self.assertRaises(ValueError, self.change, "install", package=package("1.9.0"))
        self.assertEqual(self.change("restore")["tasks"], package()["tasks"])
        self.assertEqual(self.change("restore")["tasks"], newer["tasks"])

    def test_generation(self):
        self.enable()
        self.assertRaises(plugin.Conflict, plugin.change, dict(action="uninstall", generation=1))
        self.assertRaises(plugin.Conflict, drafts.handle, dict(action="save", generation=True))
        self.assertTrue(plugin.status()["enabled"])

    def test_save_and_previous(self):
        self.enable()
        key = self.call("save", revision=0, doc=article())["id"]
        self.assertEqual(self.call("open", key)["doc"], article())
        self.assertRaises(ValueError, self.call, "previous", key)
        new = dict(article(), body="新版")
        self.call("save", key, revision=1, doc=new)
        self.assertEqual(self.call("previous", key)["doc"], article())
        self.assertEqual(self.call("open", key)["doc"], new)
        self.assertEqual(set(drafts.handle(None)["items"][0]), {"id", "title", "revision"})

    def test_conflict(self):
        self.enable()
        key = self.call("save", revision=0, doc=article())["id"]
        for rev in (False, True, 0, -1, "1", None):
            self.assertRaises(plugin.Conflict, self.call, "save", key, revision=rev, doc=article("覆盖"))
        self.assertEqual(self.call("open", key)["doc"], article())
        self.assertRaises(ValueError, self.call, "open", "../")

    def test_reject_incomplete_or_transient_fields(self):
        self.enable()
        for invalid in (dict(reply="未采纳"), dict(prompt="临时提示"), dict(title=" "), dict(body="中"*120001),
                        dict(channels=["X", "X"]), dict(channels=["未知"]), dict(versions={"X": {}})):
            self.assertRaises(ValueError, self.call, "save", revision=0, doc=dict(article(), **invalid))
        self.assertEqual(drafts.handle(None)["items"], [])

    def test_uninstall_keeps_drafts(self):
        self.enable()
        key = self.call("save", revision=0, doc=article())["id"]
        self.assertFalse(self.change("uninstall")["installed"])
        self.assertRaises(plugin.Inactive, self.call, "open", key)
        self.assertFalse(self.change("restore")["enabled"])
        self.change("toggle", enabled=True)
        self.assertEqual(self.call("open", key)["doc"], article())

    def test_routes(self):
        for path in (routes.WRITING, routes.DRAFTS):
            h = Mock(path=path, headers=Message())
            h.headers["Host"] = "localhost"
            h._authorized.return_value = False
            routes.handle(h)
            self.assertEqual(h._send.call_args.args[0], 401)
            h._authorized.return_value = True
            h.headers["Content-Type"] = "application/json"
            h.headers["Origin"] = "http://other.invalid"
            routes.handle(h, write=True)
            self.assertEqual(h._send.call_args.args[0], 403)
            h.headers.replace_header("Origin", "http://localhost")
            h.headers["Content-Length"] = "2"
            h.rfile = io.BytesIO(b"{}")
            routes.handle(h, write=True)
            self.assertEqual(h._send.call_args.args[0], 400)
            routes.handle(h)
            self.assertEqual(h._send.call_args.args[0], 200 if path == routes.WRITING else 403)
            self.assertEqual(h._send.call_args.kwargs["headers"]["Cache-Control"], "no-store")


if __name__ == "__main__":
    unittest.main()
