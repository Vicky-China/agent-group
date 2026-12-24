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
    time.sleep(0.8)
    assert "extbot" in room.member_names()
    target, body = room.parse("@extbot hello external ai")
    assert target == "extbot", target
    room.post("user", body, target, "main")
    print("posted  :", body)

    line = gw.stdout.readline()
    print("gateway :", line.strip())
    msg = json.loads(line)
    assert msg["type"] == "message" and msg["text"] == body

    gw.stdin.write(json.dumps({"type": "reply", "id": msg["id"], "text": "hi from extbot"}) + "\n")
    gw.stdin.flush()
    time.sleep(0.5)

    snap = room.snapshot(0, 10, "main")
    for m in snap["messages"]:
        print(f'  #{m["id"]} {m["author"]} -> {m["target"]}: {m["body"]} [{m["state"]}]')
    assert any(m["author"] == "extbot" and m["body"] == "hi from extbot" for m in snap["messages"])
    print("OK: external AI joined the room via stdio gateway")
finally:
    gw.stdin.close()
    gw.terminate()
