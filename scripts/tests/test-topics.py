"""
[INPUT]: 临时 HOME、离线选题页面与工作台插件接口。
[OUTPUT]: 验证安装、升级、权限、恢复、读写、并发和来源过滤。
[POS]: 不连接账号、插件仓库或真实数据库。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from server import topic_plugin as release, topic_store as store, topic_discovery as discovery


def item(key):
    return dict(id=key, title="选题库迁移", quote="", by="", url="", angle="", note="", draft="",
                at="2026-12-26T00:00:00Z", src=0, state=0, extra=[], forks=[], refs=[])


class TopicTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, {"HOME":temp.name, "WB_ENV_DISABLE":"1"})
        env.start()
        self.addCleanup(env.stop)
        self.package = dict(id=release.ID, format=release.FORMAT, version="1.2.0", html="<html>本机测试</html>")
        self.package["sha256"] = hashlib.sha256(self.package["html"].encode()).hexdigest()
        trust = patch.dict(release.TRUSTED, {"1.2.0":self.package["sha256"]})
        trust.start()
        self.addCleanup(trust.stop)

    def install(self):
        release.change(dict(action="install",generation=0,package=self.package))

    def test_invalid_stale_and_disable(self):
        with self.assertRaises(ValueError):
            release.change(dict(action="install", generation=0, package=dict(self.package,html="篡改")))
        self.install()
        with self.assertRaises(store.Conflict):
            release.change(dict(action="disable", generation=0))
        release.change(dict(action="disable", generation=1))
        with self.assertRaises(store.Disabled):
            store.library()

    def test_restore_keeps_data(self):
        self.install()
        store.library(dict(action="save",revision=1,book=dict(items=[item("a")], marks=[])))
        history = store.library()
        release.change(dict(action="uninstall",generation=1))
        with self.assertRaises(store.Disabled):
            store.library()
        release.change(dict(action="restore",generation=2))
        self.assertEqual(store.library(), history)
        self.assertTrue(release.status()["enabled"])

    def test_version_rollback_no_book_change(self):
        self.install()
        store.library(dict(action="save",revision=1,book=dict(items=[item("a")], marks=["rss:1"])))
        history = store.library()
        self.assertTrue(release.status()["upgrade"])
        new = dict(self.package,version="1.2.1",html="<html>升级回归</html>")
        new["sha256"] = hashlib.sha256(new["html"].encode()).hexdigest()
        with self.assertRaises(ValueError):
            release.change(dict(action="install",generation=1,package=new))
        with patch.dict(release.TRUSTED, {new["version"]:new["sha256"]}):
            release.change(dict(action="install",generation=1,package=new))
            self.assertEqual(release.status()["previous"],"1.2.0")
            release.change(dict(action="restore",generation=2))
            self.assertEqual(release.status()["version"],"1.2.0")
            self.assertEqual(store.library(),history)

    def test_disabled_update_and_restore(self):
        self.install()
        release.change(dict(action="disable", generation=1))
        page = "<html>选题库更新</html>"
        digest = hashlib.sha256(page.encode()).hexdigest()
        new = dict(self.package, version="1.3.0", html=page, sha256=digest)
        with patch.dict(release.TRUSTED, {"1.3.0":digest}):
            result = release.change(dict(action="install", generation=2, package=new))
            self.assertFalse(result["enabled"])
            self.assertFalse(result["upgrade"])
            prior = release.change(dict(action="restore", generation=3))
            self.assertFalse(prior["enabled"])
            self.assertTrue(prior["upgrade"])
            self.assertEqual(prior["previous"], "1.3.0")

    def test_catalog_install_pinned(self):
        with patch.object(release.catalog,"github_blob",return_value=json.dumps(self.package).encode()) as read:
            release.change(dict(action="install",generation=0))
            read.assert_called_once_with(release.BLOB,release.catalog.MAX_CODE)
        self.assertTrue(release.status()["enabled"])

    def test_migrate_material_and_keep_original(self):
        self.install()
        material = dict(id="source", title="选题", link="", sourceName="RSS", summary="", published="2026-12-26")
        old = dict(items=[item("a")], raw=[material], marks=[])
        first = store.library(dict(action="migrate",book=deepcopy(old)))
        second = store.library(dict(action="migrate",book=deepcopy(old)))
        self.assertEqual(first["book"]["raw"],[material])
        self.assertEqual(first,second)
        with self.assertRaises(store.Conflict):
            store.library(dict(action="save",revision=2,book=dict(items=[],marks=[])))

    def test_concurrent_save(self):
        self.install()
        def update(key):
            try:
                return store.library(dict(action="save", revision=1, book=dict(items=[item(key)], marks=[])))["revision"]
            except store.Conflict:
                return 409
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(update, ["a", "b"])), [2, 409])
        self.assertEqual(len(store.library()["book"]["items"]), 1)

    def test_history_filters_authors_and_materials(self):
        posts = [dict(platform="知识星球", authorMine=False), dict(platform="知识星球", authorMine=True),
                 dict(platform="公众号", contentState="material"), dict(platform="公众号", contentState="published"),
                 dict(platform="小红书", collector="xhs"), dict(platform="X", collector="x")]
        sample = [dict(p, id=str(i), title="选题库") for i, p in enumerate(posts)]
        result = list(discovery.owned(sample+sample, {"xhs":False, "x":True}))
        self.assertEqual([p["sourceName"] for p in result], ["知识星球","公众号","X"])

    def test_replies_check_owner_and_thread(self):
        parent = dict(title="原帖", link="", sourceName="X")
        root = dict(id="123", user={"screenName":"writer"})
        ask = dict(isReply=True, id="124", conversationId="123", user={"screenName":"reader"},
                   text="@writer 怎么迁移旧选题？")
        self.assertIsNone(discovery.questions([ask], parent, "123", "writer"))
        data = [root, ask, dict(ask,user=root["user"]), dict(ask, conversationId="345"),
                dict(ask,text="@other 怎么迁移？"),dict(ask,text="@writer 谢谢")]
        result = discovery.questions(data,parent,"123","writer")
        self.assertEqual([r["body"] for r in result], ["怎么迁移旧选题？"])
        self.assertNotIn("reader", json.dumps(result))

    def test_trend_uses_recent_real_intersection(self):
        now = discovery.dt.datetime.now(discovery.TZ)
        task = dict(item("task"), src=1, title="用 Codex 找选题")
        current = dict(title="Codex 更新", published=now.isoformat(),link="https://example.org/post")
        samples = [current,current,dict(current,link="https://mine.example.org/entry"),
                   dict(current,link="https://example.org/2",title="Mac 更新"),
                   dict(current,link="https://example.org/3",published="2020-01-01")]
        result = discovery.trends(samples,[],[],{"items":[task]},now,{"domains":["mine.example.org"]})
        self.assertEqual([r["related"] for r in result], ["task"])
        self.assertEqual(result[0]["refs"][0]["name"], task["title"])
        self.assertEqual(result[0]["link"],current["link"])

    def test_discovery_does_not_write_or_fetch(self):
        self.install()
        saved = store.library()
        with patch.object(discovery,"snapshot",return_value={}),patch.object(discovery,"run_json") as fetch:
            self.assertEqual(discovery.discover()["rows"], [])
            fetch.assert_not_called()
        self.assertEqual(store.library(), saved)
        release.change(dict(action="disable",generation=1))
        with self.assertRaises(store.Disabled):
            discovery.discover(fetch=True)

    def test_x_read_is_opt_in_bounded_and_cached(self):
        from plugins.x import collector
        entries=[dict(link="https://x.com/writer/status/"+str(10000000+i),
                      comments=1,sourceName="X",title="原帖") for i in range(8)]
        entries.insert(0, dict(entries[0],link="https://x.com/other/status/12345678"))
        def result(command,timeout):
            return [{"id":command[-1], "user":{"screenName":"writer"}}]
        with patch.object(discovery,"_cache",{}),patch.object(discovery,"xreach_ready",return_value=True), \
             patch.object(discovery.packages,"x_account",return_value="writer"),patch.object(collector,"xreach_command",side_effect=lambda *a:a), \
             patch.object(discovery,"run_json",side_effect=result) as fetch:
            discovery.replies(entries,False)
            fetch.assert_not_called()
            self.assertEqual(discovery.replies(entries,True)[1]["read"],6)
            discovery.replies(entries,True)
            self.assertEqual(fetch.call_count,6)
            self.assertNotIn("12345678",[x.args[0][-1] for x in fetch.call_args_list])


if __name__ == "__main__":
    unittest.main()
