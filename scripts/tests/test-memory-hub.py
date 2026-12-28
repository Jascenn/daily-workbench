"""
[INPUT]: 临时 HOME、最小声明、模拟中枢与工作台路由。
[OUTPUT]: 验证启停、并发、回退、权限、只读范围和字段最小化。
[POS]: 离线测试，不连接真实中枢或读取用户配置。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from server import collab_plugin as plugin, memory_hub as hub


def package(**changes):
    data = dict(id="ai-collab", format="daily-workbench.collab/1", version="1.0.0",
                modules=list(plugin.MODULES), agents={"agy": "antigravity"},
                preview=dict(tasks=3, handoffs=2, rework=3), analysis=["stages", "handoffs", "trend"])
    return {**data, **changes}


def change(action, **kw):
    return plugin.change(dict(action=action, generation=plugin.status()["generation"], **kw))


def toggle(enabled, feature=None):
    return change("toggle", enabled=enabled, feature=feature)


class TestCollab(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        env = patch.dict(os.environ, {"HOME": home.name}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.handler = Mock()
        self.handler._authorized.return_value = True
        self.source = ([dict(id="id-1", title="测试标题", status="verified", evidence="正文",
                             detail="说明", created_by="sender", retry_count=0, metadata="忽略")],
                       [dict(id="h", from_agent="agy", to_agent="codex", summary="交接正文", refs="私有引用")])

    def get(self, code=200):
        hub.handle(self.handler)
        call = self.handler._send.call_args
        self.assertEqual(call.args[0], code)
        self.assertIn("no-store", call.kwargs["headers"]["Cache-Control"])
        return call.args[1]

    def enable(self):
        self.assertFalse(change("install", package=package())["enabled"])
        toggle(True)

    def test_uninstalled_or_disabled_no_reads(self):
        with patch.object(hub, "read_board", side_effect=AssertionError):
            self.assertFalse(plugin.status()["installed"])
            self.get(403)
            self.enable()
            toggle(False)
            self.get(403)
            toggle(True)
            toggle(False, "receipts")
            toggle(False, "analysis")
            self.get(403)
            change("uninstall")
            self.get(403)

    def test_auth_first(self):
        self.handler._authorized.return_value = False
        with patch.object(plugin, "status", side_effect=AssertionError):
            self.get(401)

    def test_declaration_only(self):
        for field in [dict(id="ai-writing"), dict(modules=["receipts"]*2), dict(agents={"x":"remote"}),
                      dict(version="999999.0.1"), dict(analysis=[]), dict(preview={"tasks":0}),
                      dict(agents={"codex":"muse"}), dict(script="test"), dict(url="invalid")]:
            with self.assertRaises(ValueError):
                change("install", package=package(**field))
        self.assertEqual(plugin.status()["generation"], 0)

    def test_pinned_install_and_versions(self):
        with patch.object(plugin.catalog, "github_blob", return_value=json.dumps(package()).encode()) as read:
            st = change("install")
            read.assert_called_once_with(plugin.BLOB, 65536)
        with self.assertRaises(ValueError):
            change("install", package=package())
        toggle(True)
        toggle(False, "analysis")
        with self.assertRaises(plugin.Conflict):
            plugin.change(dict(action="uninstall", generation=st["generation"]))
        with self.assertRaises(ValueError):
            toggle(1)
        with self.assertRaises(ValueError):
            toggle(True, "unknown")
        self.assertTrue(change("install", package=package(version="1.0.1"))["enabled"])
        self.assertEqual(change("restore")["version"], "1.0.0")
        self.assertFalse(change("uninstall")["installed"])
        restored = change("restore")
        self.assertFalse(restored["enabled"])
        self.assertFalse(restored["flags"]["ai-collab-analysis"])

    def test_only_analysis_removes_text(self):
        self.enable()
        toggle(False, "receipts")
        with patch.object(hub, "read_board", return_value=self.source):
            body = self.get()
        self.assertEqual(body["tasks"], [dict(phase="verified", updatedAt="", hasEvidence=True, retryCount=0)])
        self.assertEqual(body["handoffs"], [dict(fromAgent="agy", toAgent="codex")])

    def test_receipt_fields(self):
        self.enable()
        toggle(False, "analysis")
        with patch.object(hub, "read_board", return_value=self.source):
            body = self.get()
        self.assertEqual(body["tasks"][0]["detail"], "说明")
        self.assertNotIn("metadata", body["tasks"][0])
        self.assertNotIn("humanInterventions", body["tasks"][0])
        self.assertEqual(body["handoffs"][0]["summary"], "交接正文")

    def test_settings_change_during_read(self):
        self.enable()
        def revoke():
            toggle(False, "receipts")
            return self.source
        with patch.object(hub, "read_board", side_effect=revoke):
            self.assertNotIn("tasks", self.get(409))

    def test_unconfigured_stays_offline(self):
        self.enable()
        with patch.object(hub, "_call", side_effect=AssertionError):
            self.assertFalse(self.get()["configured"])

    def test_explicit_source_and_only_read_methods(self):
        self.enable()
        with patch.dict(os.environ, {"AGENT_MEMORY_HUB_URL":"https://example.invalid/mcp",
                                     "AGENT_MEMORY_HUB_TOKEN":"test"}), patch.object(hub, "_call", side_effect=self.source) as call:
            self.assertTrue(self.get()["configured"])
        self.assertEqual([c.args[2:] for c in call.call_args_list],
                         [("list_tasks", {}), ("get_handoffs", {"limit":10})])

    def test_reject_unprotected_remote_and_keep_errors_private(self):
        self.enable()
        with patch.dict(os.environ, {"AGENT_MEMORY_HUB_URL":"http://example.invalid",
                                     "AGENT_MEMORY_HUB_TOKEN":"private-value"}), patch.object(hub, "_call", side_effect=AssertionError):
            self.get(503)
        with patch.object(hub, "read_board", side_effect=ValueError("private-value")):
            self.assertNotIn("private-value", str(self.get(503)))

    def test_response_shape_and_legacy_states(self):
        with patch.object(hub.http.client,"HTTPSConnection") as conn:
            resp = conn.return_value.getresponse.return_value
            resp.status = 200
            resp.read.return_value = b'{"result":{"content":[{"text":"[]"}]}}'
            self.assertEqual(hub._call(hub.urlsplit("https://example.invalid/mcp"),"test","list_tasks",{}), [])
            resp.status = 302
            with self.assertRaises(ValueError):
                hub._call(hub.urlsplit("https://example.invalid/mcp"),"test","list_tasks",{})
        rows = [dict(status="done",result=text) for text in ("完成","重复单作废：已处理","hub-watcher 自动执行失败")]
        rows.append(dict(status="other"))
        self.assertEqual([t["phase"] for t in hub.board((rows, []),False)["tasks"]],
                         ["done","duplicate","failed","unknown"])


if __name__ == "__main__":
    unittest.main()
