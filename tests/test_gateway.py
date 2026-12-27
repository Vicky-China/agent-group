"""Run the actual host and an external gateway against the same SQLite room."""
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]

# Run the host in its own process with no live credentials or model calls.
HOST = """
import sys, threading, time
sys.path.insert(0, 'core')
import group, room
threading.Thread(target=room.host, args=(group,), daemon=True).start()
until=time.monotonic()+8
while time.monotonic()<until:
    with room.connect() as db:
        ready=room.live(db)
    if ready and 'extbot' in room.member_names():
        break
    time.sleep(.05)
else:
    raise RuntimeError('room or gateway never became ready')
mid=room.post('user','hello','extbot')
print(mid,flush=True)
# Wait for two whole host cycles before letting the test send the reply.
time.sleep(1.8)
print(room.snapshot()['messages'][0]['state'],flush=True)
sys.stdin.readline()
print(room.snapshot()['messages'][-1]['body'],flush=True)
"""


class GatewayTest(unittest.TestCase):
    def test_delayed_external_reply(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, HOME=tmp, AGENT_GROUP_DATA=tmp,
                       AGENT_GROUP_PROVIDERS=str(REPO / "examples/providers.toml"))
            def launch(*args):
                return subprocess.Popen(
                    [sys.executable, "-B", *args], cwd=REPO, env=env,
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                )

            def read(proc):
                self.assertTrue(select.select([proc.stdout], [], [], 12)[0], "timeout")
                line = proc.stdout.readline()
                self.assertTrue(line, "unexpected EOF")
                return line.strip()

            host = launch("-c", HOST)
            gateway = launch("gateway/stdio.py", "extbot")
            try:
                mid = int(read(host))
                msg = json.loads(read(gateway))
                self.assertEqual((msg["id"], msg["text"]), (mid, "hello"))
                self.assertEqual(read(host), "pending")
                print(json.dumps(dict(type="quota", unit="requests", remaining=5)),
                      file=gateway.stdin, flush=True)
                for text in ("first", "duplicate"):
                    print(json.dumps(dict(type="reply", id=mid, text=text)),
                          file=gateway.stdin, flush=True)
                gateway.stdin.close()
                self.assertEqual(gateway.wait(timeout=5), 0)
                print("check", file=host.stdin, flush=True)
                self.assertEqual(read(host), "first")
                self.assertEqual(host.wait(timeout=5), 0)
            finally:
                for proc in (gateway, host):
                    if proc.poll() is None:
                        proc.terminate()
                        proc.wait(timeout=5)
                    proc.stdin.close()
                    proc.stdout.close()
