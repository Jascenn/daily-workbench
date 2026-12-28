#!/usr/bin/env python3
"""
[INPUT]: 临时协作插件库、配置目录、两种本机会话样本和模拟鉴权请求。
[OUTPUT]: 校验插件版本、启停与卸载、扫描隔离、增量去重、审核撤销、并发冲突及回读。
[POS]: 独立回归测试。禁止读取真实会话或写入常用工作台。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
import datetime as dt
import io
import json
import os
import sys
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from unittest.mock import patch, Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from server import rework as rw, rework_scan as scanner, rework_plugin as plugin

NOW = dt.datetime.now().astimezone()
TODAY = NOW.date().isoformat()
ROW = {"id": "r1", "title": "核对日期", "desc": "日期需核验", "rule": "回读",
       "project": "回归测试", "events": [["fail", TODAY, "未回读", "日期不对吧"]]}


class ReworkTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.local = dict(id="ai-rework", format=plugin.FORMAT, version="1.0.0",
                          sources=["Codex", "Claude Code"], phrases=["错了", "漏了", "不对吧", "怎么又", "还是不行"],
                          example=dict(title="日期", project="验收", desc="核对日期", rule="回读",
                                       steps=["日期错误", "补入检查", "首次", "第二次", "第三次"]))
        for ctx in (patch.dict(os.environ, {"HOME": tmp.name}),
                    patch.object(plugin.catalog, "github_blob", return_value=json.dumps(self.local).encode()),
                    patch.object(rw, "collect", side_effect=lambda cursors, **opts: scanner.collect(cursors, self.home, **opts))):
            ctx.start()
            self.addCleanup(ctx.stop)
        self.collab("install", package=dict(id="ai-collab", format="daily-workbench.collab/1", version="1.0.0",
                                             modules=["receipts", "analysis", "rework", "weekly"], agents={},
                                             preview=dict(tasks=3, handoffs=2, rework=3),
                                             analysis=["stages", "trend", "handoffs"]))
        self.collab("toggle", enabled=True)
        self.change("install")
        self.change("toggle", enabled=True)
        self.codex = self.home / ".codex/sessions/2026/12/23/a.jsonl"
        self.claude = self.home / ".claude/projects/test/b.jsonl"
        for f in (self.codex, self.claude):
            f.parent.mkdir(parents=True)

    def append(self, path, text, role="user", stamp=NOW, **kw):
        if path == self.codex:
            row = dict(type="response_item", payload=dict(type="message", role=role,
                       content=[dict(type="input_text", text=text)]))
        else:
            row = dict(type="user", message=dict(role=role, content=text))
        row.update(timestamp=stamp.isoformat(), **kw)
        with path.open("a") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    def test_two_sources_and_filters(self):
        self.append(self.codex, "日期不对吧")
        self.append(self.claude, [{"type": "text", "text": "你漏了本周的汇总"}])
        self.append(self.claude, [{"type": "tool_result", "text": "还是不行"}])
        self.append(self.claude, "怎么又错了", isSidechain=True)
        self.append(self.codex, "答案错了", role="assistant")
        self.append(self.codex, "你理解错了", stamp=NOW - dt.timedelta(days=31))
        for t in ("好，继续", "密码不对吧", "网址错了 https://example.org", "怎么又发到 @某人",
                  "<environment_context>还是不行", "弄错了" + "字" * 300, "这次我改主意了"):
            self.append(self.codex, t)
        got = rw.scan()
        self.assertEqual({i["source"] for i in got["candidates"]}, {"Codex", "Claude Code"})
        self.assertEqual(len(got["candidates"]), 2)
        self.assertEqual(got["rows"], [])
        self.assertNotIn(str(self.home), json.dumps(got))

    def test_incremental_tail_and_skip_duplicates(self):
        rw.update(dict(action="save", rows=[ROW], revision=0))
        self.append(self.codex, "日期 不对吧！")
        self.append(self.codex, "你漏了第二项")
        self.append(self.claude, "你漏了第二项。")
        self.assertEqual(len(rw.scan()["candidates"]), 1)
        self.assertTrue(all(x["read"] == 0 for x in rw.scan()["scan"]["sources"].values()))
        self.append(self.claude, "怎么又换了名字")
        data = self.claude.read_bytes()
        self.claude.write_bytes(data[:-3])
        self.assertEqual(rw.scan()["scan"]["added"], 0)
        self.claude.write_bytes(data)
        self.assertEqual(rw.scan()["scan"]["added"], 1)

    def test_review_rescan_undo_and_backup(self):
        self.append(self.codex, "日期不对吧")
        key = rw.scan()["candidates"][0]["id"]
        for action in ("save", "ignore"):
            rev = rw._load()["revision"]
            result = rw.update(dict(action=action, revision=rev, rows=[ROW], candidateId=key))
            self.assertFalse(result["candidates"])
            self.assertEqual(len(result["rows"]), int(action == "save"))
            self.append(self.claude, "日期不对吧")
            self.assertFalse(rw.scan()["candidates"])
            restored = rw.update(dict(action="undo", revision=rev + 1, rows=[], candidateId=key))
            self.assertEqual(restored["candidates"][0]["id"], key)
            self.assertEqual(restored["rows"], [])
        self.assertEqual(os.stat(rw._path()).st_mode & 0o777, 0o600)
        self.assertEqual(os.stat(rw._path().parent).st_mode & 0o777, 0o700)
        self.assertTrue(rw._path().with_name("previous.json").is_file())

    def test_conflict_and_invalid_edits(self):
        rw.update(dict(action="save", rows=[ROW], revision=0))
        with self.assertRaises(rw.Conflict):
            rw.update(dict(action="save", rows=[], revision=0))
        for rows in ([ROW, ROW], [dict(ROW, id='"><')], [dict(ROW, events=[])],
                     [dict(ROW, events=ROW["events"] + [["pass", TODAY, "未落实先通过"]])],
                     [dict(ROW, events=[["fail", "2020-02-31", "无效日期"]])]):
            with self.assertRaises(ValueError):
                rw.update(dict(action="save", revision=1, rows=rows))
        self.assertEqual(rw._load()["rows"], [ROW])

    def test_stale_scan_and_external_links(self):
        with patch.object(rw, "collect") as collect, self.assertRaises(rw.Conflict):
            rw.update(dict(action="scan", generation=0))
        collect.assert_not_called()
        external = self.home / "elsewhere.jsonl"
        self.append(external, "怎么又改了")
        self.claude.symlink_to(external)
        self.assertEqual(rw.scan()["candidates"], [])

    def test_auto_opt_in(self):
        self.append(self.claude, "怎么又改了")
        self.assertIsNone(rw.scan(auto=True))
        self.assertFalse(rw._path().exists())
        rw.update(dict(action="auto", enabled=True, revision=0))
        self.assertEqual(len(rw.scan(auto=True)["candidates"]), 1)
        self.assertIsNone(rw.scan(auto=True))
        rw.update(dict(action="auto", enabled=False, revision=1))
        self.assertIsNone(rw.scan(auto=True))

    def change(self, action, **values):
        rw.change_plugin(dict(action=action, generation=rw.plugin_info()["generation"], **values))

    def test_feature_lifecycle(self):
        rw.update(dict(action="save", revision=0, rows=[ROW]))
        self.change("auto", enabled=True, revision=1)
        before = rw._path().read_bytes()
        self.change("toggle", enabled=False)
        self.assertFalse(rw.plugin_info()["enabled"])
        with patch.object(rw, "collect") as collect:
            self.assertIsNone(rw.scan(auto=True))
            with self.assertRaises(plugin.Inactive):
                rw.scan()
            collect.assert_not_called()
        with self.assertRaises(plugin.Inactive):
            rw.update(dict(action="save", rows=[], revision=2))
        self.change("uninstall")
        self.assertFalse(rw.plugin_info()["installed"])
        self.assertIsNone(rw.scan(auto=True))
        self.change("install")
        self.assertFalse(rw.plugin_info()["enabled"])
        self.change("toggle", enabled=True)
        self.assertTrue(rw.plugin_info()["auto"])
        self.assertEqual(before, rw._path().read_bytes())

    def test_install_without_bundle(self):
        local = self.local
        self.change("uninstall")
        with patch.object(plugin.catalog, "github_blob", side_effect=AssertionError):
            self.assertFalse(rw.plugin_info()["installed"])
            self.change("install", package=local)
            self.assertFalse(rw.plugin_info()["enabled"])
            self.change("toggle", enabled=True)
            self.assertEqual(plugin.active()[1], local)
            self.append(self.codex, "你漏了验收步骤")
            self.assertEqual(len(rw.scan()["candidates"]), 1)

    def test_independent_package_update(self):
        old, package = plugin.active()
        newer = dict(package, version="1.1.0", phrases=["核算偏差"], sources=["Codex"])
        self.change("install", package=newer)
        with self.assertRaises(ValueError):
            rw.change_plugin(dict(action="toggle", generation=old, enabled=False))
        for invalid in (package, newer, dict(newer, version="1.2.0", sources=["/tmp"]),
                        dict(newer, version="2.0.0", script="x"), dict(newer, version="0.4"),
                        dict(newer, version="2.1.0", phrases=["<script>"])):
            with self.assertRaises(ValueError):
                self.change("install", package=invalid)
        self.append(self.codex, "这次核算偏差较大")
        self.append(self.claude, "不对吧")
        self.assertEqual([r["source"] for r in rw.scan()["candidates"]], ["Codex"])
        self.assertEqual(plugin.active()[1], newer)
        self.change("toggle", enabled=False)
        self.change("install", package=dict(newer, version="1.10.0"))
        self.assertFalse(rw.plugin_info()["enabled"])

    def test_disable_during_scan(self):
        def stop(cursors, **kw):
            self.change("toggle", enabled=False)
            self.change("toggle", enabled=True)
            self.assertTrue(kw["cancel"].is_set())
        with patch.object(rw, "collect", side_effect=stop), self.assertRaises(rw.Conflict):
            rw.scan()
        self.assertFalse(rw._path().exists())

    def test_routes_and_uninstall(self):
        from server.routes_collectors import handle as handle_plugins
        request = dict(generation=rw.plugin_info()["generation"], action="uninstall")
        payload = json.dumps(request).encode()
        h = Mock(headers=Message(), rfile=io.BytesIO(payload))
        h.headers["Host"] = "localhost"
        h.headers["Content-Type"] = "application/json"
        h.headers["Content-Length"] = str(len(payload))
        h.headers["Origin"] = "http://localhost"
        for auth, code in [(False, 401), (True, 200)]:
            h._authorized.return_value = auth
            h.path = "/api/plugins/rework"
            handle_plugins(h, write=True)
            self.assertEqual(h._send.call_args.args[0], code)
        self.assertFalse(h._send.call_args.args[1]["installed"])
        for write in (False, True):
            h.rfile = io.BytesIO(payload)
            rw.handle_rework(h, write)
            self.assertEqual(h._send.call_args.args[0], 403)
        self.assertFalse(rw._path().exists())

    def collab(self, action, **options):
        rw.change_collab(dict(action=action, generation=rw.collab_plugin.status()["generation"], **options))

    def test_collab_master_and_weekly_only(self):
        rw.update(dict(action="save", revision=0, rows=[ROW]))
        before = rw._path().read_bytes()
        self.collab("toggle", feature="rework", enabled=False)
        self.assertIsNone(rw.scan(auto=True))
        rw.collect.assert_not_called()
        h = Mock(headers=Message())
        h._authorized.return_value = True
        rw.handle_rework(h, False)
        view = h._send.call_args.args[1]
        self.assertEqual(view["rows"][0]["events"], [["fail", TODAY]])
        self.assertNotIn("rule", view["rows"][0])
        self.assertEqual(view["candidates"], [])
        with self.assertRaises(plugin.Inactive):
            rw.update(dict(action="auto", revision=1, enabled=True))
        self.collab("toggle", enabled=False)
        rw.handle_rework(h, False)
        self.assertEqual(h._send.call_args.args[0], 403)
        self.collab("toggle", enabled=True)
        self.assertFalse(rw.collab_plugin.allowed("rework"))
        self.collab("toggle", feature="rework", enabled=True)
        rw.handle_rework(h, False)
        self.assertEqual(h._send.call_args.args[1]["rows"], [ROW])
        self.assertEqual(before, rw._path().read_bytes())

    def test_collab_install_update_restore(self):
        cp = rw.collab_plugin
        self.assertTrue(cp.allowed("receipts"))
        pkg = cp.status()["package"]
        gen = cp.status()["generation"]
        self.collab("toggle", feature="analysis", enabled=False)
        new = dict(pkg, version="1.1.0", modules=["receipts", "analysis"], analysis=["trend"])
        self.collab("install", package=new)
        self.assertFalse(cp.allowed("analysis", "rework", "weekly"))
        self.assertTrue(cp.allowed("receipts"))
        self.assertEqual(cp.status()["package"], new)
        with self.assertRaises(ValueError):
            cp.change(dict(action="toggle", generation=gen, enabled=False))
        for invalid in (pkg, new, dict(new, version="2.0.0", script="x"),
                        dict(new, version="1.4.0", agents={"codex": "claude"}),
                        dict(new, version="2.0.0", modules=["unknown"]),
                        dict(new, version="1.3.0", preview=dict(pkg["preview"], tasks=-1))):
            with self.assertRaises(ValueError):
                self.collab("install", package=invalid)
        self.collab("restore")
        self.assertEqual(cp.status()["package"], pkg)
        self.collab("uninstall")
        self.assertFalse(cp.status()["installed"])
        self.assertFalse(cp.allowed("weekly"))
        self.assertIsNone(rw.scan(auto=True))
        self.collab("install", package=pkg)
        self.assertFalse(cp.status()["enabled"])
        self.collab("toggle", enabled=True)
        self.assertFalse(cp.allowed("analysis"))
        self.assertTrue(cp.allowed("weekly"))

    def test_collab_scan_cancel(self):
        def stop(cursors, **kw):
            self.collab("toggle", enabled=False)
            self.collab("toggle", enabled=True)
            self.assertTrue(kw["cancel"].is_set())
        with patch.object(rw, "collect", side_effect=stop), self.assertRaises(rw.Conflict):
            rw.scan()
        self.assertFalse(rw._path().exists())

    def test_api_permissions(self):
        handler = Mock(headers=Message(), rfile=io.BytesIO(b"{}"))
        handler.headers["Host"] = "localhost"
        handler.headers["Content-Type"] = "application/json"
        handler.headers["Origin"] = "http://other.invalid"
        for authorized, write, code in [(False, False, 401), (False, True, 401),
                                         (True, True, 403), (True, False, 200)]:
            handler._authorized.return_value = authorized
            rw.handle_rework(handler, write)
            self.assertEqual(handler._send.call_args.args[0], code)
        self.assertEqual(handler._send.call_args.kwargs["headers"]["Cache-Control"], "no-store")
        self.assertFalse(rw._path().exists())


if __name__ == "__main__":
    unittest.main()
