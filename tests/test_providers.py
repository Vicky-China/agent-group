"""Exercise README examples against a private host, without real AI services."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
from contextlib import closing
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
MANAGE = [sys.executable, "-B", "-c",
          "import sys; sys.path.insert(0,'core'); import ai_manage; print(ai_manage.run(sys.argv[1:]))"]
class ClientTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)
        self.env = dict(os.environ, HOME=temp.name, AGENT_GROUP_DATA=temp.name,
                        AGENT_GROUP_PROVIDERS=str(self.data / "none.toml"))

    def manage(self, *args):
        return subprocess.check_output(MANAGE + list(args), env=self.env, cwd=ROOT,
                                       text=True, timeout=15)

    def test_documented_flow(self):
        self.manage("add", "demo-cat", "/usr/bin/cat")
        self.manage("test", "demo-cat")
        self.assertIn("demo-cat", self.manage("list"))
        self.manage("remove", "demo-cat")
        self.assertNotIn("demo-cat", self.manage("list"))

    def test_chat_api(self):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                self.server.received = (self.path, payload["model"], self.headers["Authorization"])
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"choices":[{"message":{"content":"OK"}}]}')

        self.env["TEST_KEY"] = "test-only-value"
        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                url = f"http://127.0.0.1:{server.server_port}/v1"
                self.manage("api", "local", url, "test-model", "TEST_KEY")
                self.manage("test", "local")
                self.assertEqual(server.received, ("/v1/chat/completions",
                                                    "test-model", "Bearer test-only-value"))
                self.assertNotIn(self.env["TEST_KEY"], (self.data / "ai.json").read_text())
            finally:
                server.shutdown()
                thread.join(timeout=3)
