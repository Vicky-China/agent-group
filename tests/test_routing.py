"""Offline regression tests for a clean checkout, with an isolated room."""
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "core"))
sys.path.insert(0, str(REPO))


def setUpModule():
    global room, stdio
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    env = patch.dict(os.environ, {
        "HOME": tmp.name,
        "AGENT_GROUP_DATA": str(Path(tmp.name) / "data"),
        "AGENT_GROUP_PROVIDERS": str(REPO / "examples/providers.toml"),
    })
    env.start()
    unittest.addModuleCleanup(env.stop)
    import room
    from gateway import stdio
    room.initialize()


class Routing(unittest.TestCase):
    def setUp(self):
        with room.connect() as db:
            db.execute("delete from msgs")
            db.execute("insert or replace into heartbeat values(1,?)", (time.time(),))

    def test_dispatch_uses_scheduled_topic(self):
        other = room.new_topic("other")["id"]
        first = room.post("user", "first", "echo")
        second = room.post("user", "second", "echo", other)
        workers = {}
        with patch.object(room, "respond", return_value="ok") as respond:
            room.dispatch_ready(None, workers, [("echo", other)])
            worker = workers["echo", other]
            worker.join(5)
            self.assertFalse(worker.is_alive())
            self.assertEqual(respond.call_args.args[1]["id"], second)
        room.dispatch_ready(None, workers, [])
        self.assertFalse(workers)
        self.assertIsNone(room.claim_pending("echo", other))
        self.assertEqual(room.claim_pending("echo", "main")["id"], first)

    def test_running_blocks_only_matching_queue(self):
        other = room.new_topic("parallel")["id"]
        first = room.post("user", "first", "echo")
        room.post("user", "next", "echo")
        parallel = room.post("user", "parallel", "echo", other)
        self.assertEqual(room.claim_pending("echo", "main")["id"], first)
        self.assertIsNone(room.claim_pending("echo", "main"))
        self.assertEqual(room.claim_pending("echo", other)["id"], parallel)

    def test_prune_inside_heartbeat_transaction(self):
        topic = room.new_topic("empty")["id"]
        with room.connect() as db:
            db.execute("update heartbeat set ts=?", (time.time(),))
            db.execute("update topics set used=0 where id=?", (topic,))
            room._prune_empty(db, 600)
            self.assertIsNone(db.execute("select 1 from topics where id=?", (topic,)).fetchone())

    def test_runtime_ownership_and_cleanup(self):
        from agent_group import Runtime
        with Runtime("echo") as app:
            with self.assertRaises(BlockingIOError):
                with Runtime("echo"):
                    self.fail("second owner")
            self.assertTrue(app.snapshot()["online"])
        with self.assertRaises(RuntimeError):
            app.send("@echo closed")
        self.assertFalse(room.snapshot()["online"])
        with Runtime("echo") as reopened:
            self.assertTrue(reopened.snapshot()["online"])

    def test_runtime_timeout_does_not_resubmit(self):
        from agent_group import Runtime
        with Runtime("echo") as app:
            topic = app.new_topic("headless")
            mid = app.send("@echo test", topic=topic)
            with self.assertRaises(TimeoutError):
                app.wait(mid, timeout=0)
            self.assertIn("test", app.wait(mid, timeout=5))
            messages = app.snapshot(topic=topic)["messages"]
            self.assertEqual([m["parent"] for m in messages], [None, mid])

    def test_exit_finishes_worker_and_stopped_loop_dispatches_nothing(self):
        import threading
        from agent_group import Runtime
        stop = threading.Event()
        stop.set()
        with patch.object(room, "respond", return_value="finished") as respond:
            with Runtime("echo") as app:
                mid = app.send("@echo finish")
                app.serve(stop)
                respond.assert_not_called()
                app.tick()
            respond.assert_called_once()
        self.assertTrue(any(m["parent"] == mid and m["body"] == "finished"
                            for m in room.snapshot()["messages"]))

    def test_service_adapter_without_terminal(self):
        import superagent_client as client
        from agent_group import Runtime
        with patch.object(client, "Agent") as agent, patch.object(client, "submit", return_value="rid"), \
             patch.object(client, "wait", return_value=("completed", "ok")):
            agent.return_value.api.return_value = {}
            with Runtime("echo") as app:
                self.assertEqual(app.wait(app.send("@superagent test"), timeout=5), "ok")

    def test_identity_travels_with_queued_requests(self):
        from agent_group import Runtime
        with Runtime("echo:echo-1") as app:
            app.report_quota("requests", 12)
            first = app.send("@群主 first")
            self.assertEqual(app.roster()["leader"], "echo:echo-1")
        with Runtime("qoder") as app:
            self.assertIn("@echo:echo-1", app.wait(first, timeout=5))
            self.assertEqual(app.snapshot()["messages"][-1]["leader"], "echo:echo-1")
            self.assertEqual(app.roster()["members"]["echo:echo-1"]["quota"]["remaining"], 12)

    def test_task_owner_and_member_reports(self):
        import group
        with patch.object(group.h, "call", return_value={"rev": 1, "state": "active"}):
            group.handle("qoder", "report_quota", {"unit": "credits", "remaining": 8})
            request = group.handle("qoder", "request", dict(
                task="test.owner", target="codex-win", body="Review locally"))
            rid = request["id"]
            self.assertEqual(request["leader"], "qoder")
            with self.assertRaises(ValueError):
                group.handle("codex-win", "act", dict(id=rid, action="accept", text="ok"))
            group.handle("codex-win", "report_quota", {"unit": "unknown"})
            group.handle("codex-win", "act", dict(id=rid, action="accept", text="ok"))
            for other in ("superagent", "codex-wsl", "codex-win"):
                with self.assertRaises(ValueError):
                    group.handle(other, "act", dict(id=rid, action="approve", text="yes"))
            result = group.handle("qoder", "act", dict(id=rid, action="approve", text="yes"))
            self.assertEqual(result["state"], "approved")
            self.assertEqual(result["quota"]["unit"], "unknown")

    def test_quota_scope_expiry_and_limits(self):
        import group
        import quota
        for bad in (-1, 101, True, float("nan")):
            with self.assertRaises(ValueError):
                group.handle("ollama", "report_quota", dict(unit="percent", remaining=bad))
        with self.assertRaises(ValueError):
            group.handle("ollama", "report_quota", dict(unit="unknown", member="qoder"))
        now = time.time()
        metrics = {"windowsMinutes": {
            str(k): dict(sample=now, usedPercent=k, resets=now+60) for k in (10, 60)}}
        from contextlib import closing
        with closing(group.db()) as db:
            self.assertEqual(quota.read(db, "test", metrics)["remaining"], 40)
            quota.report(db, "test", "percent", 0)
            self.assertEqual(quota.read(db, "test", {})["remaining"], 0)
            with patch.object(quota.time, "time", return_value=now+1000):
                self.assertIsNone(quota.read(db, "test", metrics)["remaining"])
        roster = group.handle("ollama", "roster", {})
        self.assertNotIn("dispatcher", roster)
        self.assertEqual(roster["members"]["ollama"]["quota"]["unit"], "local")
        self.assertTrue(all("remaining" in m["quota"] for m in roster["members"].values()))

    def test_mcp_surface_and_caller_binding(self):
        import json
        import subprocess
        commands = [
            ("tools/list", {}),
            ("tools/call", {"name": "report_quota", "arguments": {"unit": "tokens", "remaining": 17}}),
            ("tools/call", {"name": "roster", "arguments": {}}),
        ]
        data = "".join(json.dumps(dict(jsonrpc="2.0", id=i, method=m, params=p)) + "\n"
                       for i, (m, p) in enumerate(commands))
        result = subprocess.check_output(
            [sys.executable, "-B", str(REPO / "core/group.py"), "serve", "echo:echo-1"],
            text=True, input=data, timeout=10)
        schema, report, roster = [json.loads(line)["result"] for line in result.splitlines()]
        tools = {t["name"]: t["inputSchema"]["properties"] for t in schema["tools"]}
        self.assertNotIn("dispatch", tools["act"]["action"]["enum"])
        self.assertNotIn("routes", tools["request"])
        self.assertNotIn("handback", tools)
        self.assertFalse(report["isError"])
        board = json.loads(roster["content"][0]["text"])
        self.assertEqual(board["leader"], "echo:echo-1")
        self.assertEqual(board["members"]["echo:echo-1"]["quota"]["remaining"], 17)

    def test_group_ollama_guard(self):
        import group
        with patch("ollama_runtime.require_model", side_effect=ValueError("missing")) as check:
            with self.assertRaisesRegex(ValueError, "missing"):
                group.ollama("qwen3:8b", "test")
            check.assert_called_once_with("qwen3:8b")

    def test_data_is_isolated(self):
        import group
        self.assertEqual(room.root, Path(os.environ["AGENT_GROUP_DATA"]))
        self.assertEqual(group.root, room.root)
        self.assertEqual(room.handoff.base, room.root)

    def test_default_and_explicit_leader(self):
        for caller in ("qoder", "ollama", "echo"):
            self.assertEqual(room.parse("hello", caller), (caller, "hello"))
            self.assertEqual(room.parse("@群主 hello", caller), (caller, "hello"))
        with self.assertRaises(ValueError):
            room.parse("@副群主 hello")
        with self.assertRaises(ValueError):
            room.parse("hello")

    def test_named_provider_models(self):
        for mention, target in [("@echo:echo-1", "echo:echo-1"),
                                ("＠Ollama:QWEN3:8B", "ollama:qwen3:8b")]:
            with self.subTest(mention=mention):
                parsed, body = room.parse(mention + " hello")
                self.assertEqual((parsed, body), (target, "hello"))
                room.post("user", body, parsed)
        for target in ("echo:missing", "echo:", "unknown:foo", "qoder:not-a-model", "codex:not-a-model"):
            with self.assertRaises(ValueError):
                room.parse("@" + target + " hello")
            with self.assertRaises(ValueError):
                room.post("user", "hello", target)

    def test_model_id_reaches_cli_unchanged(self):
        config = room.root / "mock.toml"
        config.write_text('[provider.TestAI]\nmodels=["Lab:Small"]\n'
                          'command=["echo","{model}"]\n', encoding="utf-8")
        with patch.dict(os.environ, AGENT_GROUP_PROVIDERS=str(config)):
            target, body = room.parse("@testai:lab:small hello")
            self.assertEqual(target, "TestAI:Lab:Small")
            room.post("user", body, target)
            room.pump(None, target)
            self.assertEqual(room.snapshot()["messages"][-1]["body"], "Lab:Small")

    def test_external_member_owns_lane_and_reply(self):
        room.register_member("extbot")
        target, text = room.parse("@extbot hello")
        mid = room.post("user", text, target)
        room.post("user", "another", "echo")
        with room.connect() as db:
            self.assertEqual([x[0] for x in room.ready_lanes(db)], ["echo"])
        # A worker scheduled before registration must still yield to stdio.
        room.pump(None, target)
        self.assertEqual([r["id"] for r in stdio.pending(target, "main", 0)], [mid])
        self.assertFalse(stdio.reply("other", "main", mid, "wrong"))
        self.assertFalse(stdio.reply(target, "other", mid, "wrong"))
        self.assertTrue(stdio.reply(target, "main", mid, "correct"))
        self.assertFalse(stdio.reply(target, "main", mid, "duplicate"))
        rows = room.snapshot()["messages"]
        self.assertEqual([m["body"] for m in rows if m["parent"] == mid], ["correct"])
        self.assertEqual(rows[0]["state"], "done")
        self.assertIsNotNone(rows[0]["elapsed"])

    def test_external_messages_survive_busy_topic(self):
        room.register_member("slowBot")
        mid = room.post("user", "first", "slowBot")
        for _ in range(55):
            room.post("another", "noise")
        self.assertEqual([r["id"] for r in stdio.pending("slowBot", "main", 0)], [mid])

    def test_gateway_cannot_shadow_builtin_or_provider(self):
        for name in ("codex", "Echo", "ollama", "system"):
            with self.assertRaises(ValueError):
                room.register_member(name)

    def test_provider_discover_is_cached(self):
        pr = room.providers()
        self.assertIs(pr.discover(), pr.discover())

    def test_provider_chat_passes_executor_role(self):
        seen = []

        class FakeProviders:
            @staticmethod
            def discover():
                return {"fake": object()}

            @staticmethod
            def call(name, req):
                seen.append(req)
                return {"text": "ok"}

        r = {"id": 1, "topic": "main", "author": "user", "body": "hi", "target": "fake"}
        with patch.object(room, "providers", lambda: FakeProviders):
            with patch.object(room, "folder", lambda t: "/tmp"):
                self.assertEqual(room.provider_chat(r, "fake"), "ok")
        self.assertEqual(seen[0]["system"], room.EXEC)
