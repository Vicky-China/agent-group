#!/usr/bin/env python3
"""stdio JSON-lines gateway: let any external AI process join the group chat.

Usage:  python3 gateway/stdio.py <member-name> [topic]

Protocol (one JSON object per line, UTF-8, newline delimited):

framework -> AI
    {"type":"message","id":42,"topic":"main","from":"user","text":"..."}

AI -> framework
    {"type":"reply","id":42,"text":"..."}          # answer a routed message
    {"type":"say","text":"hello"}                  # post to the room
    {"type":"say","text":"hi","to":"@codex"}       # @mention someone

The gateway keeps polling the room database (core/room.py) for messages
addressed to <member-name> and writes replies back through the same store.
"""
import json
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "core"))
import room  # noqa: E402


def main():
    if len(sys.argv) < 2:
        print("usage: stdio.py <member-name> [topic]", file=sys.stderr)
        return 2
    name = sys.argv[1]
    topic = sys.argv[2] if len(sys.argv) > 2 else "main"
    room.initialize()
    out = sys.stdout
    lock = threading.Lock()
    stop = threading.Event()
    seen = 0

    def emit(obj):
        with lock:
            out.write(json.dumps(obj, ensure_ascii=False) + "\n")
            out.flush()

    def poll():
        nonlocal seen
        while not stop.is_set():
            try:
                snap = room.snapshot(seen, 50, topic)
                for m in snap["messages"]:
                    seen = max(seen, m["id"])
                    if m["target"] == name and m["state"] == "pending":
                        emit({
                            "type": "message",
                            "id": m["id"],
                            "topic": topic,
                            "from": m["author"],
                            "text": m["body"],
                        })
            except Exception:
                pass
            time.sleep(0.3)

    threading.Thread(target=poll, daemon=True).start()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except Exception:
            continue
        kind = msg.get("type")
        if kind == "reply":
            rid = int(msg.get("id", 0))
            text = str(msg.get("text", ""))
            with room.connect() as c:
                row = c.execute("select * from msgs where id=?", (rid,)).fetchone()
                if row is not None:
                    c.execute("update msgs set state='done',elapsed=?-started where id=?",
                              (time.time(), rid))
                    c.execute("insert into msgs(topic,ts,author,target,body,state,parent) values(?,?,?,?,?,?,?)",
                              (row["topic"], time.time(), name, "user", text, "done", rid))
        elif kind == "say":
            text = str(msg.get("text", ""))
            to = str(msg.get("to", "")).lstrip("@")
            if to:
                target, body = room.parse("@" + to + " " + text)
            else:
                target, body = "", text
            room.post(name, body, target, topic)
    stop.set()


if __name__ == "__main__":
    sys.exit(main() or 0)
