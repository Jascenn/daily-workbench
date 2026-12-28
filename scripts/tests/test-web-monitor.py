"""
[INPUT]: 临时用户目录、模拟站点响应和模拟搜索摘要。
[OUTPUT]: 验证空配置、独立来源、设置回读、异常回退和跨配置隔离。
[POS]: 公开版网站与搜索监控离线测试。不读取实际账号或请求外部资源。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from server import routes_collectors, topic_store, web_sources as config


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT/path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class MonitorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        for ctx in (patch.dict(os.environ, {"HOME":tmp.name, "USERPROFILE":tmp.name}, clear=True),
                    patch("socket.getaddrinfo", side_effect=AssertionError("不应解析地址")),
                    patch("subprocess.run", side_effect=AssertionError("不应调用外部工具"))):
            ctx.start()
            self.addCleanup(ctx.stop)
        self.monitor = module("monitor","scripts/sync/web-monitor.py")
        self.monitor.OUT = self.home/"web-presence.json"
        self.gsc = module("gsc","scripts/tools/gsc.py")
        self.gsc.CACHE = self.home/"gsc-cache.json"

    def save(self, sites=(), rss="", gsc=()):
        return config.handle(dict(action="save", revision=config.handle()["revision"],
                                  config=dict(sites=list(sites), rss=rss, gsc=list(gsc))))

    def test_empty_skips_all_sources(self):
        with patch.object(self.monitor, "web_get") as get, patch.object(self.monitor, "_gsc_section") as search, \
             patch.object(self.monitor, "_words_section") as words, patch.object(self.monitor, "_ai_usage_section") as ai:
            result = self.monitor.build()
            for call in (get,search,words,ai):
                call.assert_not_called()
        self.assertEqual(result["monitorState"],"off")
        self.assertFalse(result["sites"] or result["blog"] or result["alerts"] or result["visitors"])
        self.assertFalse(config.directory().exists())

    def test_site_only_and_revision(self):
        first = self.save(sites=["example.org","https://example.org/"])
        with patch.object(self.monitor,"web_get",return_value=({"state":"ok","url":"https://example.org/"},b"")) as get:
            result = self.monitor.build()
        get.assert_called_once_with("https://example.org/", timeout=20, body_limit=65536)
        self.assertEqual(len(result["sites"]),1)
        self.assertFalse(result["search"] or result["blog"] or result["alerts"])
        self.save()
        with self.assertRaises(topic_store.Conflict):
            config.handle(dict(action="save", revision=first["revision"], config=first["config"]))
        backup, = config.directory().glob("web-monitor.*.bak")
        self.assertEqual(json.loads(backup.read_text()),first["config"])
        self.assertEqual(config.load()["sites"],[])

    def test_reject_bad_values_keep_previous(self):
        self.save(sites=["example.org"])
        for addr in ("localhost", "127.0.0.1", "https://user:pass@example.org/",
                     "https://example.org/?key=x", "file:///tmp/a", "http://[::1]/", "foo.local", "x:8080"):
            with self.subTest(addr=addr), self.assertRaises(ValueError):
                self.save(rss=addr)
        self.assertEqual(config.load()["sites"], ["https://example.org/"])

    def test_invalid_config_does_not_load_snapshot(self):
        config.directory().mkdir(parents=True)
        (config.directory()/"web-monitor.json").write_text("broken")
        self.monitor.OUT.write_text('{"sites":["old"]}')
        result = config.current(self.monitor.OUT)
        self.assertEqual(result["monitorState"], "invalid")
        self.assertFalse(result["sites"])

    def test_feed_change_clear_and_retry(self):
        self.save(rss="https://one.example.org/rss")
        feed = b"<rss><channel><item><title>previous-blog</title><link>https://one.example.org/post</link></item></channel></rss>"
        with patch.object(self.monitor, "web_get", return_value=({"state":"ok"},feed)):
            old = self.monitor.build()
        self.assertFalse(old["sites"])
        self.monitor.OUT.write_text(json.dumps(old))
        with patch.object(self.monitor, "web_get", return_value=({"state":"down"},b"")):
            self.assertTrue(self.monitor.build()["blog"]["usingPrevious"])
            self.save(rss="https://two.example.org/rss")
            self.assertEqual(config.current(self.monitor.OUT)["monitorState"],"pending")
            self.assertIsNone(self.monitor.build()["blog"]["latest"])
        self.save()
        self.assertEqual(config.current(self.monitor.OUT)["monitorState"],"off")

    def test_gsc_not_connected_never_uses_old_cache(self):
        self.gsc.CACHE.write_text('{"sites":["previous"]}')
        personal = config.directory().parent
        personal.mkdir(parents=True)
        (personal/"gsc-service-account.json").write_text("private")
        with patch.object(self.gsc,"_refresh") as refresh, patch.object(self.gsc,"_read_cache") as read:
            self.assertTrue(self.gsc.gsc_snapshot()["notConfigured"])
            self.save(gsc=["example.org"])
            self.assertTrue(self.gsc.gsc_snapshot()["needsKey"])
            refresh.assert_not_called()
            read.assert_not_called()

    def test_gsc_fallback_requires_same_account_and_property(self):
        props = self.save(gsc=["one.example.org","https://one.example.org/posts/"])["config"]["gsc"]
        self.assertEqual(props, ["sc-domain:one.example.org","https://one.example.org/posts/"])
        key = config.directory()/"gsc-service-account.json"
        key.write_text("one")
        with patch.object(self.gsc,"_refresh",return_value={"sites":["old"],"generatedAt":"2020-01-01T00:00:00+00:00"}) as refresh:
            self.gsc.gsc_snapshot()
            refresh.assert_called_once_with(props,key)
        with patch.object(self.gsc,"_refresh",side_effect=ValueError("sensitive-marker")):
            self.assertEqual(self.gsc.gsc_snapshot()["sites"],["old"])
            self.save(gsc=["other.example.org"])
            self.assertFalse(self.gsc.gsc_snapshot()["sites"])
            self.save(gsc=props)
            key.write_text("different")
            result = self.gsc.gsc_snapshot()
            self.assertFalse(result["sites"])
            self.assertNotIn("sensitive-marker",json.dumps(result))
            key.rename(self.home/"saved-key")
            self.assertTrue(self.gsc.gsc_snapshot()["needsKey"])

    def test_gsc_only(self):
        self.save(gsc=["example.org"])
        with patch.object(self.monitor,"web_get") as get, patch.object(self.monitor,"_gsc_section",return_value={"sites":[]}) as search:
            data = self.monitor.build()
        get.assert_not_called()
        search.assert_called_once_with(["sc-domain:example.org"])
        self.assertFalse(data["blog"] or data["sites"] or data["alerts"])

    def test_old_snapshot_not_imported(self):
        self.monitor.OUT.write_text('{"sites":["old"],"aiUsage":{"panel":{"tokens":123}}}')
        self.assertNotIn("aiUsage",config.current(self.monitor.OUT))
        self.save(sites=["example.org"])
        self.assertEqual(config.current(self.monitor.OUT)["sites"],[])

    def test_optional_usage_has_no_defaults(self):
        usage = module("usage","scripts/tools/ai_usage.py")
        usage.CACHE = self.home/"ai-usage-cache.json"
        usage.CACHE.write_text('{"panel":{"tokens":123}}')
        self.assertTrue(usage.snapshot()["notConfigured"])
        with patch.dict(os.environ,{"WB_RELAY_USAGE":"1"}):
            self.assertNotIn("tokens",usage.snapshot()["panel"])
            usage.PUBLIC.mkdir(parents=True)
            usage.PANEL_FILE.write_text('{"baseline":{"tokens":20}}')
            self.assertEqual(usage.snapshot()["panel"]["tokens"],20)
        words = module("words","scripts/sync/words.py")
        self.assertTrue(words.words_snapshot()["notConfigured"])

    def test_independent_refresh_only_contacts_saved_sites(self):
        saved = self.save(sites=["example.org"])
        with patch.dict(os.environ, {"WB_CODEX_USAGE":"1", "WORDS_URL":"https://news.example.org/feed"}), \
             patch.object(self.monitor,"web_get",return_value=({"state":"ok","url":"https://example.org/"},b"")) as get, \
             patch.object(self.monitor,"_words_section") as words, patch.object(self.monitor,"_ai_usage_section") as ai, \
             patch.object(self.monitor,"notion_daily_visitors") as notion, patch.object(self.monitor,"analytics_config") as analytics:
            with patch.object(config,"_refresh",side_effect=lambda scope:self.monitor.build(True,scope)):
                config.handle(dict(action="refresh",revision=saved["revision"]))
            get.assert_called_once_with("https://example.org/",timeout=20,body_limit=65536)
            for call in (words,ai,notion,analytics):
                call.assert_not_called()

    def test_refresh_rejects_unsaved_or_stale_config(self):
        first = config.handle()
        with self.assertRaises(ValueError):
            config.handle(dict(action="refresh",revision=first["revision"]))
        saved = self.save(gsc=["example.org"])
        with self.assertRaises(topic_store.Conflict):
            config.handle(dict(action="refresh",revision=first["revision"]))
        with self.assertRaises(ValueError):
            config.handle(dict(action="refresh",revision=saved["revision"]))
        with self.assertRaises(ValueError):
            self.monitor.build(True, "stale")

    def test_gsc_activation_has_no_implicit_website(self):
        data = self.save(gsc=["example.org"])
        self.assertFalse(data["keyReady"])
        (config.directory()/"gsc-service-account.json").write_text("unreadable")
        with patch.object(self.gsc,"_access_token") as token:
            result = self.gsc.gsc_snapshot()
        token.assert_not_called()
        self.assertFalse(result["sites"])
        self.assertIn("error",result)
        self.assertNotIn("unreadable",json.dumps(result))

    def test_settings_require_authorized_session_and_origin(self):
        req = Mock(path=routes_collectors.WEB, headers=Message())
        req._authorized.return_value = False
        routes_collectors.handle(req)
        self.assertEqual(req._send.call_args.args[0],401)
        req._authorized.return_value = True
        req.headers["Host"] = "localhost"
        req.headers["Content-Type"] = "application/json"
        routes_collectors.handle(req,write=True)
        self.assertEqual(req._send.call_args.args[0],403)


if __name__ == "__main__":
    unittest.main()
