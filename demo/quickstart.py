#!/usr/bin/env python3
"""Minimal end-to-end demo: two provider members in a group room.

Runs in a throwaway data directory so it touches nothing else:

    python3 demo/quickstart.py
"""
import os
import sys
import tempfile
import time
from pathlib import Path

repo = Path(__file__).resolve().parent.parent
tmp = tempfile.mkdtemp(prefix="agent-group-demo-")
os.environ["AGENT_GROUP_DATA"] = tmp
os.environ["AGENT_GROUP_PROVIDERS"] = str(repo / "examples" / "providers.toml")
sys.path.insert(0, str(repo / "core"))

import room  # noqa: E402

room.initialize()
with room.connect() as c:
    c.execute("insert or replace into heartbeat(id,ts) values(1,?)", (time.time(),))

print("providers:", room.provider_names())
print("targets:  ", [t[0] for t in room.targets])

target, body = room.parse("@echo hello from the agent-group demo")
print("parse ->", target, "|", body)
room.post("user", body, target, "main")

snap = room.snapshot(0, 10, "main")
msg = [m for m in snap["messages"] if m["state"] == "pending"][0]
print("routed to:", msg["target"])

reply = room.respond(None, dict(msg))
print("reply:", reply)
room.finish(dict(msg), reply, "done")

snap = room.snapshot(0, 10, "main")
for m in snap["messages"]:
    print(f'  #{m["id"]} {m["author"]} -> {m["target"]}: {m["body"][:60]} [{m["state"]}]')
