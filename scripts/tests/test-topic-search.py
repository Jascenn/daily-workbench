"""
[INPUT]: 临时 SQLite、测试选题包、替代网络请求的公开条目。
[OUTPUT]: 验证即时与定时查询的权限、到期、去重、暂停和失败保留。
[POS]: 选题联网搜索的离线回归。测试不接触个人选题和浏览器。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
import hashlib
import os
import sys
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from unittest.mock import patch, Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from server import routes_collectors as routes_plugins, topic_search as search, topic_store as store, topic_plugin as release
from server import topic_reddit, topic_youtube


class SearchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        for ctx in (patch.dict(os.environ, HOME=temp.name, WB_ENV_DISABLE="1"),
                    patch.object(search, "_last", {})):
            ctx.start()
            self.addCleanup(ctx.stop)
        page = "<html>联网搜索测试</html>"
        digest = hashlib.sha256(page.encode()).hexdigest()
        trust = patch.dict(release.TRUSTED, {"1.3.0": digest})
        trust.start()
        self.addCleanup(trust.stop)
        package = dict(id=release.ID, format=release.FORMAT, version="1.3.0", html=page, sha256=digest)
        release.change(dict(action="install", generation=0, package=package))
        self.plan = dict(action="schedule", query="agent memory", sources=list(search.SOURCES), group="ai",
                         hours=6, revision=0)
        self.rule()
        self.fetch = {}
        for key, mod in search.SOURCES.items():
            ctx = patch.object(mod, "fetch", return_value=[dict(key=key, title="Agent Memory")])
            self.fetch[key] = ctx.start()
            self.addCleanup(ctx.stop)

    def rule(self, **changes):
        state = store.library()
        rule = dict(id="ai", name="Agent 记忆系统", enabled=True, mode="any",
                    sources=list(search.SOURCES), terms=["agent memory"], exclude=[])
        state["book"]["rules"] = [{**rule, **changes}]
        store.library(dict(action="save", revision=state["revision"], book=state["book"]))

    def test_manual_is_ephemeral_and_throttled(self):
        initial, saved = search.status(), store.library()
        request = dict(action="search", query="  Agent 记忆系统 ", sources=["youtube"])
        data = search.execute(request)
        self.assertEqual(len(data["manual"]["youtube"]["rows"]), 1)
        self.fetch["youtube"].assert_called_once_with("Agent 记忆系统")
        self.fetch["reddit"].assert_not_called()
        with self.assertRaises(store.Conflict):
            search.execute(request)
        self.assertEqual(initial, search.status())
        self.assertEqual(saved, store.library())

    def test_due_dedup_and_partial_failure(self):
        saved = store.library()
        first = search.execute(self.plan)
        last = first["jobs"]["reddit"]
        self.assertEqual(last["next"]-last["last"], 21600)
        self.assertIsNone(search.tick())
        self.assertEqual(search.status(), first)
        self.fetch["reddit"].assert_called_once_with("agent memory")
        self.fetch["reddit"].side_effect = FileNotFoundError()
        self.fetch["youtube"].return_value += [dict(key="new"), dict(key="new")]
        with patch.object(search.time, "time", return_value=last["next"]+1):
            second = search.tick()["jobs"]
            search.tick()
        self.assertEqual(self.fetch["youtube"].call_count, 2)
        self.assertEqual(second["youtube"]["added"], 1)
        self.assertEqual(len(second["youtube"]["rows"]), 2)
        self.assertTrue(second["reddit"]["error"])
        self.assertEqual(last["rows"], second["reddit"]["rows"])
        self.assertEqual(last["success"], second["reddit"]["success"])
        self.assertEqual(saved, store.library())

    def test_scope_and_pause(self):
        state = search.execute(self.plan)
        self.rule(sources=["reddit"])
        self.assertTrue(search.status()["jobs"]["youtube"]["paused"])
        self.rule(terms=["长期记忆"])
        with patch.object(search.time, "time", return_value=state["jobs"]["reddit"]["next"]):
            self.assertFalse(search.tick()["jobs"]["reddit"]["rows"])
            self.rule(enabled=False)
            self.assertTrue(search.tick()["jobs"]["reddit"]["paused"])
            release.change(dict(action="disable", generation=release.status()["generation"]))
            self.assertIsNone(search.tick())
            with self.assertRaises(store.Disabled):
                search.execute(dict(self.plan, action="search"))
        for f in self.fetch.values():
            self.assertEqual(f.call_count, 1)

    def test_stale_stop_and_interval(self):
        first = search.execute(self.plan)
        with self.assertRaises(store.Conflict):
            search.execute(self.plan)
        later = search.execute(dict(self.plan, hours=12, revision=first["revision"], sources=["youtube"]))
        self.assertEqual(later["jobs"]["youtube"]["next"], first["jobs"]["youtube"]["last"]+43200)
        self.fetch["youtube"].assert_called_once()
        stopped = search.execute(dict(self.plan, hours=0, revision=later["revision"], sources=["reddit"]))
        self.assertEqual(set(stopped["jobs"]), {"youtube"})

    def test_invalid_plan_does_not_call_public_services(self):
        for bad in (dict(group="private"), dict(hours=1), dict(sources=["rss"]), dict(sources=[]),
                    dict(query="未配置"), dict(sources=["reddit"]*2), dict(query="\nagent memory")):
            with self.assertRaises(ValueError):
                search.execute({**self.plan, **bad})
        for f in self.fetch.values():
            f.assert_not_called()
        self.assertEqual(search.status()["revision"], 0)

    def test_recheck_after_fetch_and_rollback(self):
        def disable(query):
            self.rule(enabled=False)
            return [dict(key="late")]
        self.fetch["reddit"].side_effect = disable
        search.execute(dict(self.plan, sources=["reddit"]))
        self.rule()
        self.assertFalse(search.status()["jobs"]["reddit"]["rows"])
        with patch.object(release, "identify", return_value=("1.2.0", "")):
            self.assertIsNone(search.tick())
            with self.assertRaises(store.Disabled):
                search.status()

    def test_default_and_daily_interval(self):
        self.assertEqual(search.status()["jobs"], {})
        self.assertIsNone(search.tick())
        for fetch in self.fetch.values():
            fetch.assert_not_called()
        state = search.execute(dict(self.plan, hours=24))
        for job in state["jobs"].values():
            self.assertEqual(job["next"] - job["last"], 86400)

    def test_switch_during_collection(self):
        def switch(query):
            for action in ("disable", "enable"):
                release.change(dict(action=action, generation=release.status()["generation"]))
            return [dict(key="late")]
        self.fetch["reddit"].side_effect = switch
        search.execute(dict(self.plan, sources=["reddit"]))
        self.assertEqual(search.status()["jobs"]["reddit"]["rows"], [])
        with self.assertRaises(store.Conflict):
            search.execute(dict(action="search", query="agent memory", sources=["reddit"]))

    def test_auth_origin(self):
        h = Mock()
        h.headers = Message()
        h.headers["Host"] = "127.0.0.1"
        h.headers["Origin"] = "https://example.org"
        h.headers["Content-Type"] = "application/json"
        h.path = "/api/plugins/topics/search"
        h._authorized.return_value = False
        routes_plugins.handle(h)
        self.assertEqual(h._send.call_args.args[0], 401)
        h._authorized.return_value = True
        routes_plugins.handle(h, write=True)
        self.assertEqual(h._send.call_args.args[0], 403)


class CollectorTests(unittest.TestCase):
    def test_youtube_metadata_only(self):
        with patch.object(topic_youtube, "executable", return_value="yt-dlp"), \
                patch.object(topic_youtube.subprocess, "run", return_value=Mock(stdout='{"entries":[]}')) as call:
            self.assertEqual(topic_youtube.fetch("agent memory"), [])
        args = call.call_args.args[0]
        self.assertIn("--ignore-config", args)
        self.assertIn("--skip-download", args)
        self.assertIn("--flat-playlist", args)
        self.assertEqual(args[-2:], ["--", "ytsearch12:agent memory"])

    def test_public_links_and_missing_dates(self):
        yt = dict(id="75XsHokthck", title="Agent Memory")
        rows = topic_youtube.parse([yt, yt, dict(yt, id="bad")])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["published"], "")
        link = "https://www.reddit.com/r/LocalLLM/comments/abc123/"
        entry = dict(link=link+"?test=1", title="Agent Memory")
        posts = topic_reddit.parse([entry, entry, dict(entry, link=link.replace("reddit.com", "example.org"))])
        self.assertEqual([r["link"] for r in posts], [link])


if __name__ == "__main__":
    unittest.main()
