"""
[INPUT]: 隔离的用户目录、独立清单和无联网权限的插件路由。
[OUTPUT]: 验证空安装、账号选择、按权限读写、外部工具缺失以及个人文件隔离。
[POS]: 公开版首次使用回归。只在临时目录写入测试数据。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
import datetime as dt
import json
import os
import sys
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from server import collab_plugin, first_run, plugin_guide as guide, rework, routes_collectors
from server import standard_collectors as packages, topic_discovery as topics, topic_store
from server import workflow_plugin as flow, workflows


class GuideTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        for ctx in (patch.dict(os.environ, {"HOME":directory.name, "WB_X_ACCOUNT":""}),
                    patch.object(first_run, "ROOT", self.home)):
            ctx.start()
            self.addCleanup(ctx.stop)
        self.old = self.home/".config"/"daily-workbench"
        self.old.mkdir(parents=True)

    def test_first_local(self):
        self.assertTrue(first_run.first_visit()["show"])
        first_run.save(dict(mode="local", first=True))
        self.assertEqual(list(packages.active_packages()), [])
        self.assertEqual(guide.handle()["profile"], dict(role="", terms=[], domains=[]))
        self.assertEqual(guide.handle()["tasks"]+guide.flows(), [])
        self.assertFalse(rework._path().exists())

    def test_profile_conflict_and_separate_home(self):
        body = dict(action="profile", revision=0, role="个人学习", terms=["露营","露营"], domains=["www.example.org"])
        guide.handle(body)
        self.assertEqual(guide.profile()["terms"], ["露营"])
        self.assertEqual(guide.profile()["domains"], ["example.org"])
        with self.assertRaises(topic_store.Conflict):
            guide.handle(body)
        with self.assertRaises(ValueError):
            guide.handle(dict(body, revision=1, domains=["https://example.org/"]))
        with patch.dict(os.environ, {"HOME":str(self.home/"other")}):
            self.assertFalse(guide.profile()["terms"])
        self.assertEqual(guide.handle()["revision"], 1)

    def test_user_terms_and_domains(self):
        now = dt.datetime.now(topics.TZ)
        article = dict(title="露营有了新变化", link="https://news.example.org/item", published=now.isoformat())
        past = [dict(title="露营准备", link="https://example.net/item", sourceName="博客")]
        def matches(**prefs):
            return topics.trends([article], [], past, dict(items=[]), now, prefs)
        self.assertFalse(matches(terms=[".*"]))
        self.assertFalse(matches(terms=["露营"], domains=["example.org"]))
        self.assertTrue(matches(terms=["露营"], domains=["other.example.org"]))
        self.assertFalse(topics.trends([article], [], [], dict(items=[]), now, {"terms":["露营"]}))

    def test_x_uses_confirmed_account(self):
        self.assertEqual(packages.x_account(), "")
        with packages.database() as db:
            db.execute("INSERT INTO first_run VALUES(1,'connect','writer')")
        self.assertEqual(packages.x_account(), "writer")
        with patch.dict(os.environ, {"WB_X_ACCOUNT":"@reader"}):
            self.assertEqual(packages.x_account(), "reader")
        with patch.dict(os.environ, {"WB_X_ACCOUNT":"invalid/name"}):
            self.assertEqual(packages.x_account(), "")

    def test_environment_no_credentials(self):
        source = dict(x=dict(session=True, installed=True, username="undisclosed"), xhs={})
        with patch.object(first_run, "status", return_value=dict(sources=source)), \
             patch.object(guide.platform, "system", return_value="Windows"), \
             patch("server.topic_youtube.executable", side_effect=FileNotFoundError):
            checks = guide.handle({"action":"check"})["checks"]
            self.assertNotIn("undisclosed", json.dumps(checks))
            self.assertFalse(checks["mac"] or checks["youtube"])
            self.assertEqual(checks["xhs"], "需手动配置")
            self.assertEqual(checks["x"], "需选账号")

    def test_manual_flow_and_private_config(self):
        (self.old/"workflows.json").write_text('{"flows":[{"id":"old","name":"private-marker"}]}')
        flow.change(dict(action="toggle", key="workflows", generation=0, enabled=True))
        self.assertFalse(flow.status()["configured"])
        guide.handle(dict(action="flow", revision=0, title="验收", steps=["核对","打包","核对"]))
        self.assertTrue(flow.status()["configured"])
        self.assertEqual(len(guide.flows()[0]["steps"]), 3)
        request = Mock()
        workflows.handle_workflows(request)
        status, page = request._send.call_args.args[:2]
        self.assertEqual(status, 200)
        self.assertIn("验收", page)
        self.assertNotIn("private-marker", page)
        flow.change(dict(action="toggle", generation=1, key="workflows-source-personal", enabled=False))
        self.assertFalse(guide.handle()["flows"])
        self.assertFalse(flow.status()["configured"])

    def test_standalone_and_private_files(self):
        folder = self.old/"rework"
        folder.mkdir()
        marker = folder/"records.json"
        marker.write_text("private-marker")
        pkg = dict(id="ai-rework", format="daily-workbench.rework/1", version="1.0.0",
                   sources=["Codex"], phrases=["漏了"], example=dict(title="日期", project="验收",
                   desc="核对", rule="回读", steps=["一","二","三","四","五"]))
        rework.change_plugin(dict(action="install", generation=0, package=pkg))
        state = rework.change_plugin(dict(action="toggle", generation=1, enabled=True))
        self.assertTrue(state["standalone"])
        self.assertFalse(state["auto"])
        row = dict(id="r1", title="日期", desc="漏了日期", rule="回读", project="验收",
                   events=[["fail",dt.date.today().isoformat(),"回读"]])
        rework.update(dict(action="save", revision=0, generation=2, rows=[row]))
        self.assertEqual(rework._load()["rows"], [row])
        self.assertEqual(marker.read_text(), "private-marker")
        rework.change_plugin(dict(action="standalone", generation=2, enabled=False))
        with self.assertRaises(rework.plugin.Inactive):
            rework.update(dict(action="save", revision=1, rows=[]))

    def test_local_task_uses_receipt_permission(self):
        body = dict(action="task", title="检查", revision=0)
        with self.assertRaises(topic_store.Disabled):
            guide.handle(body)
        pkg = dict(id="ai-collab", format="daily-workbench.collab/1", version="1.0.0",
                   modules=["receipts"], agents={}, preview=dict(tasks=3, handoffs=2, rework=3),
                   analysis=["stages"])
        collab_plugin.change(dict(action="install", generation=0, package=pkg))
        collab_plugin.change(dict(action="toggle", generation=1, enabled=True))
        key = guide.handle(body)["tasks"][0]["id"]
        guide.handle(dict(action="finish", revision=1, id=key, done=True))
        self.assertTrue(guide.handle()["tasks"][0]["done"])
        collab_plugin.change(dict(action="toggle", generation=2, feature="receipts", enabled=False))
        self.assertFalse(guide.handle()["tasks"])

    def test_session_and_origin(self):
        req = Mock(path=routes_collectors.LOCAL, headers=Message())
        req._authorized.return_value = False
        routes_collectors.handle(req)
        self.assertEqual(req._send.call_args.args[0], 401)
        req._authorized.return_value = True
        req.headers["Host"] = "localhost"
        req.headers["Content-Type"] = "application/json"
        routes_collectors.handle(req, write=True)
        self.assertEqual(req._send.call_args.args[0], 403)


if __name__ == "__main__":
    unittest.main()
