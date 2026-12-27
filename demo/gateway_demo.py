#!/usr/bin/env python3
"""Demo: an external AI process joins the group through gateway/stdio.py.

    python3 demo/gateway_demo.py

Starts the stdio gateway for member "extbot", posts a message addressed to it,
reads the JSON line the gateway emits, answers it, and checks the reply landed
in the room.
"""
import json
import os
import subprocess
import select
import sys
import tempfile
import time
from pathlib import Path

repo = Path(__file__).resolve().parent.parent
tmp = tempfile.mkdtemp(prefix="agent-group-gw-")
env = dict(os.environ, AGENT_GROUP_DATA=tmp)
sys.path.insert(0, str(repo / "core"))
os.environ["AGENT_GROUP_DATA"] = tmp
import room  # noqa: E402

room.initialize()
with room.connect() as c:
    c.execute("insert or replace into heartbeat(id,ts) values(1,?)", (time.time(),))

gw = subprocess.Popen(
    [sys.executable, str(repo / "gateway" / "stdio.py"), "extbot", "main"],
    stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env,
)
try:
    deadline = time.monotonic() + 8
    while "extbot" not in room.member_names():
        if gw.poll() is not None or time.monotonic() >= deadline:
            raise RuntimeError("gateway did not register")
        time.sleep(0.05)
    target, body = room.parse("@extbot hello external ai")
    assert target == "extbot", target
    room.post("user", body, target, "main", leader="echo")
    print("posted  :", body)

    if not select.select([gw.stdout], [], [], 8)[0]:
        raise TimeoutError("gateway did not deliver the message")
    line = gw.stdout.readline()
    print("gateway :", line.strip())
    msg = json.loads(line)
    assert msg["type"] == "message" and msg["text"] == body

    gw.stdin.write(json.dumps({"type": "quota", "unit": "unknown"}) + "\n")
    gw.stdin.write(json.dumps({"type": "reply", "id": msg["id"], "text": "hi from extbot"}) + "\n")
    gw.stdin.flush()
    gw.stdin.close()
    if gw.wait(timeout=8):
        raise RuntimeError('gateway failed')

    snap = room.snapshot(0, 10, "main")
    for m in snap["messages"]:
        print(f'  #{m["id"]} {m["author"]} -> {m["target"]}: {m["body"]} [{m["state"]}]')
    assert any(m["author"] == "extbot" and m["body"] == "hi from extbot" for m in snap["messages"])
    print("OK: external AI joined the room via stdio gateway")
finally:
    gw.stdin.close()
    if gw.poll() is None:
        gw.terminate()
        gw.wait(timeout=5)
    gw.stdout.close()
