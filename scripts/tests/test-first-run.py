"""
[INPUT]: 隔离的用户目录、插件安装状态和向导选项。
[OUTPUT]: 验证完成前重复引导、按需安装、授权边界与只读验证、单项偏好、设置回滚、逐项验证、配置变更和本地模式。
[POS]: 初始化回归测试，不连接外部账号。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from server import first_run as setup, standard_collectors as plugins


class SetupTest(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        env = patch.dict(os.environ, HOME=home.name, WB_X_ACCOUNT="")
        env.start()
        self.addCleanup(env.stop)
        for key in ("XREACH_SESSION", "MCPORTER_CONFIG"):
            files = patch.object(setup, key, Path.home()/key)
            files.start()
            self.addCleanup(files.stop)
        setup._receipts.clear()

    def confirm(self, key, account="example"):
        with patch.object(setup, "verify_source", return_value={"message":"ok"}):
            return setup.verify({"id":key,"account":account})["receipt"]

    def test_save_one_source(self):
        payload = {"action":"save-source", "mode":"connect", "selected":["x"], "account":"example"}
        with patch.object(setup,"existing_data",return_value=False):
            setup.first_visit()
        with self.assertRaisesRegex(ValueError, "新手教程"):
            setup.save(payload)
        setup.save({"mode":"local"})
        with setup.database() as db:
            db.execute("UPDATE packages SET enabled=(id='xhs')")
        with self.assertRaises(ValueError):
            setup.save(payload)
        payload["receipts"] = {"x":self.confirm("x")}
        setup.save(payload)
        info = setup.status(set())
        self.assertEqual((info["mode"], info["account"]), ("local","example"))
        self.assertTrue(info["switches"]["xhs"] and info["switches"]["x"])
        with self.assertRaises(ValueError):
            setup.save(dict(payload,selected=["x","xhs"]))

    def test_install_does_not_verify(self):
        with patch.object(setup.installer, "prepare") as install:
            for key in ("rss", "other"):
                with self.assertRaises(ValueError):
                    setup.prepare_source({"id":key, "action":"prepare"})
            with self.assertRaises(ValueError):
                setup.prepare_source({"id":"x","action":"prepare","account":"invalid-name"})
            install.assert_not_called()
            self.confirm("x")
            result = setup.prepare_source({"id":"x","action":"prepare","account":"example"})
            self.assertNotIn("receipt", result)
            self.assertNotIn("x", setup._receipts)
            self.assertFalse(result["session"])

    def test_installer_integrity_and_consent(self):
        ins = setup.installer
        with patch.object(ins, "run") as invoke:
            for consent in (None, "scan", "chrome", "arc"):
                with self.assertRaises(ValueError):
                    ins.authorize("x", {"installed":True, "session":False}, consent)
            ins.prepare("xhs", {"installed":True, "configured":True})
            invoke.assert_not_called()
            path = Path.home()/"artifact"
            path.write_bytes(b"invalid")
            with self.assertRaisesRegex(ValueError, "校验失败"):
                ins.download("https://nodejs.org/test", path, ins.NODE_HASH["arm64"])

    def test_managed_login_and_external_precedence(self):
        ins = setup.installer
        ins.xhs_home().mkdir(parents=True)
        (ins.xhs_home()/"mcp").touch()
        ins.cookies().write_text('{"seed":1,"cookies":[]}')
        self.assertTrue(setup.inspect_source("xhs","")["scan"])
        ins.cookies().write_text('{"cookies":[{"value":"test"}]}')
        token = self.confirm("xhs")
        setup.MCPORTER_CONFIG.write_text('{"mcpServers":{"xiaohongshu":{"baseUrl":"test"}}}')
        self.assertFalse(setup.inspect_source("xhs","")["service"])
        with self.assertRaises(ValueError):
            setup.require_verified("xhs",{"receipts":{"xhs":token}})

    def test_first_visit_until_completed(self):
        with patch.object(setup, "ROOT", Path.home()):
            self.assertTrue(setup.first_visit()["show"])
            self.assertFalse(setup.status(set())["mode"])
            self.assertTrue(setup.first_visit()["show"])
            (Path.home()/"sections.json").touch()
            self.assertTrue(setup.first_visit()["show"])
            with self.assertRaises(ValueError):
                setup.save({"mode":"connect", "selected":["xhs"], "first":True})
            self.assertTrue(setup.needs_setup())
            setup.save({"mode": "local", "first":True})
            self.assertTrue(setup.save({"mode":"demo", "first":True})["alreadyCompleted"])
            self.assertEqual(setup.status(set())["mode"], "local")
            with patch.object(setup, "has_ca", side_effect=AssertionError):
                self.assertFalse(setup.first_visit()["show"])
            self.assertFalse(setup.needs_setup())

    def test_existing_data_and_previous_completion(self):
        with patch.object(setup, "existing_data", return_value=True):
            self.assertFalse(setup.first_visit()["show"])
        setup.save({"mode": "demo"})
        self.assertFalse(setup.first_visit()["show"])

    def test_offline(self):
        with patch.object(setup, "inspect_source", side_effect=AssertionError):
            before = setup.status(set())
            self.assertFalse(before["mode"])
            setup.save({"mode": "demo"})
            self.assertEqual(setup.status(set())["switches"], before["switches"])

    def test_atomic_and_override(self):
        setup.save({"mode": "connect", "selected": ["x"], "account": "example","receipts":{"x":self.confirm("x")}})
        for account in ("bad-name", [], "two words"):
            with self.assertRaises(ValueError):
                setup.save({"mode": "connect", "selected": ["x","xhs"], "account": account})
        with patch.dict(os.environ, WB_X_ACCOUNT="managed"):
            setup.save({"mode": "connect", "selected": ["x"], "account": "ignored","receipts":{"x":self.confirm("x")}})
            status = setup.status(set())
            self.assertTrue(status["managed"])
            self.assertEqual(status["account"], "example")
            self.assertFalse(status["switches"]["xhs"])

    def test_account_detection(self):
        session = Path.home() / "session.json"
        with patch.object(setup, "XREACH_SESSION", session), patch.object(setup, "node_version", return_value=24):
            session.write_text('{"ct0":"private","authToken":"private","username":"@sample"}')
            self.assertEqual(setup.inspect_source("x", "")["username"], "sample")
            self.assertNotIn("private", str(setup.status({"x"})))
            self.assertEqual(setup.inspect_source("x", "saved")["username"], "saved")
            self.assertEqual(setup.inspect_source("x", "saved")["usernames"], ["saved", "sample"])
            self.assertEqual(setup.inspect_source("x", "Sample")["usernames"], ["Sample"])
            with patch.dict(os.environ, WB_X_ACCOUNT="invalid account"):
                self.assertEqual(setup.inspect_source("x", "saved")["usernames"], [])
            with patch.dict(os.environ, WB_X_ACCOUNT="override"):
                self.assertEqual(setup.inspect_source("x", "saved")["usernames"], ["override"])
                self.assertEqual(setup.inspect_source("x", "saved")["username"], "override")
            session.write_text('{"username":"stale"}')
            self.assertNotIn("username", setup.inspect_source("x", ""))

    def test_verify_requires_matching_profile(self):
        ready = {"installed":True, "session":True, "configured":True}
        with patch.object(setup, "inspect_source", return_value=ready), patch.object(setup, "run_json") as run:
            run.return_value = {"screenName":"wrong"}
            with self.assertRaises(ValueError):
                setup.verify_source({"id":"x", "account":"sample"})
            run.return_value = {"screenName":"Sample"}
            self.assertIn("@sample", setup.verify_source({"id":"x", "account":"sample"})["message"])
            run.return_value = {"userBasicInfo":{}}
            with self.assertRaises(ValueError):
                setup.verify_source({"id":"xhs"})
            run.return_value = {"userBasicInfo":{"nickname":"private"}}
            self.assertNotIn("private", str(setup.verify_source({"id":"xhs"})))

    def test_all_selected_must_pass(self):
        args = {"mode":"connect","selected":["x","xhs"],"account":"example","receipts":{"x":self.confirm("x")}}
        with self.assertRaises(ValueError):
            setup.save(args)
        args["receipts"]["xhs"] = True
        with self.assertRaises(ValueError):
            setup.save(args)
        args["receipts"]["xhs"] = self.confirm("xhs")
        with self.assertRaises(ValueError):
            setup.save({**args, "account":"other"})
        setup.MCPORTER_CONFIG.write_text("{}")
        with self.assertRaises(ValueError):
            setup.save(args)
        self.assertFalse(setup.status(set())["mode"])
        args["receipts"]["xhs"] = self.confirm("xhs")
        setup.save(args)
        self.assertEqual(setup.status(set())["mode"],"connect")

    def test_expired_and_failed_retry(self):
        args = {"mode":"connect","selected":["x"],"account":"example","receipts":{"x":self.confirm("x")}}
        with patch.object(setup.time,"monotonic",return_value=float("inf")), self.assertRaises(ValueError):
            setup.save(args)
        with patch.object(setup,"verify_source",side_effect=ValueError), self.assertRaises(ValueError):
            setup.verify({"id":"x","account":"example"})
        with self.assertRaises(ValueError):
            setup.save(args)

    def test_feed_saved_only_after_verification(self):
        from server import feeds
        url = "https://example.org/rss"
        xml = b"<rss><channel><title>News</title><item><title>Article</title></item></channel></rss>"
        with patch.object(setup,"read_feed",return_value=("News",xml)):
            receipt=setup.verify({"id":"rss","url":url})["receipt"]
        args={"mode":"connect","selected":["rss"],"url":url,"receipts":{"rss":receipt}}
        with patch.object(feeds,"_rss_read",return_value=None), patch.object(feeds,"_rss_write") as write, patch.object(feeds,"_regen_sections"):
            with self.assertRaises(ValueError):
                setup.save({**args,"url":url+"2"})
            write.assert_not_called()
            setup.save(args)
            self.assertEqual(write.call_args.args[0]["subscriptions"][0]["entries"][0]["title"],"Article")

    def test_uninstalled(self):
        plugins.change("x", "uninstall")
        with self.assertRaises(ValueError):
            setup.save({"mode": "connect", "selected": ["x"]})
        self.assertFalse(setup.status(set())["mode"])


if __name__ == "__main__":
    unittest.main()
