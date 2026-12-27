#!/usr/bin/env python3
"""JSON-lines transport for one external member in one topic (see docs/GATEWAY_STDIO.md)."""
import fcntl
import hashlib
import json
import sqlite3
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import room  # noqa: E402


def pending(name, topic, after):
    # Filter before limiting: unrelated traffic must not advance our cursor.
    with room.connect() as db:
        return db.execute(
            """SELECT id, author, body, leader FROM msgs
               WHERE target=? AND topic=? AND state='pending' AND id>?
               ORDER BY id LIMIT 50""",
            (name, topic, after),
        ).fetchall()


def reply(name, topic, mid, text):
    if type(mid) is not int or not 0 < mid < 2**63:
        return False
    room.handoff.check(text, 24000)
    now = time.time()
    with room.connect() as db:
        # A reply can only finish a pending request for this member and topic.
        changed = db.execute(
            """UPDATE msgs SET state='done', elapsed=?-coalesce(started,ts)
               WHERE id=? AND topic=? AND target=? AND state='pending'""",
            (now, mid, topic, name),
        )
        if not changed.rowcount:
            return False
        db.execute(
            """INSERT INTO msgs(topic,ts,author,target,body,state,parent,leader)
               VALUES(?,?,?,'user',?,'done',?,(select leader from msgs where id=?))""",
            (topic, now, name, text, mid, mid),
        )
        return True


def serve(name, topic):
    stop = threading.Event()
    reported_at = None

    def poll():
        seen = 0
        while not stop.is_set():
            try:
                for row in pending(name, topic, seen):
                    obj = dict(type="message", id=row["id"], topic=topic, text=row["body"])
                    obj["from"] = row["author"]
                    obj["leader"] = row["leader"]
                    print(json.dumps(obj, ensure_ascii=False), flush=True)
                    seen = row["id"]
            except sqlite3.OperationalError as exc:
                print(f"gateway poll: {exc}", file=sys.stderr)
            except BrokenPipeError:
                stop.set()
                return
            stop.wait(0.3)

    thread = threading.Thread(target=poll, daemon=True)
    thread.start()
    try:
        for line in sys.stdin:
            try:
                msg = json.loads(line)
                if not isinstance(msg, dict):
                    continue
                if msg.get("type") == "quota":
                    import group
                    group.record_quota(name, msg.get("unit"), msg.get("remaining"))
                    reported_at = time.monotonic()
                elif msg.get("type") in ("reply", "say") and (
                    reported_at is None or time.monotonic() - reported_at > 900
                ):
                    raise ValueError("Send a quota report first; use unit unknown if unavailable")
                elif msg.get("type") == "reply":
                    reply(name, topic, msg.get("id"), msg.get("text"))
                elif msg.get("type") == "say":
                    room.post(name, msg.get("text"), "", topic)
            except (ValueError, sqlite3.Error) as exc:
                print(f"gateway input: {exc}", file=sys.stderr)
    finally:
        stop.set()
        thread.join(timeout=1)


def main():
    if len(sys.argv) not in (2, 3):
        print("usage: stdio.py <member-name> [topic]", file=sys.stderr)
        return 2
    room.initialize()
    name = sys.argv[1]
    topic = room.select_topic(sys.argv[2] if len(sys.argv) == 3 else "main")["id"]
    # Only one live reader per lane. Reconnects can replay unfinished IDs.
    key = hashlib.sha256(json.dumps([topic, name]).encode()).hexdigest()
    with (room.root / f"gateway-{key}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        room.register_member(name, name)
        serve(name, topic)


if __name__ == "__main__":
    try:
        sys.exit(main() or 0)
    except BlockingIOError:
        sys.exit("gateway already running for this member and topic")
    except ValueError as exc:
        sys.exit(str(exc))
