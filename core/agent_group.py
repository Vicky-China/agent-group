"""Embeddable, single-owner room runtime for Linux and WSL."""
import fcntl
import sqlite3
import threading
import time

import group
import room


class Runtime:
    """Use from one owner thread. Other threads may set the serve stop event."""

    def __init__(self, backend=group, *, blocking=False):
        self.backend = backend
        self.blocking = blocking
        self._lock = None
        self._workers = {}

    def __enter__(self):
        if self._lock is not None:
            raise RuntimeError("Runtime already open")
        room.initialize()
        lock = (room.root / "room.lock").open("a")
        try:
            flags = fcntl.LOCK_EX | (0 if self.blocking else fcntl.LOCK_NB)
            fcntl.flock(lock, flags)
            with room.connect() as db:
                db.execute("update msgs set state='interrupted' where state='running'")
                self._heartbeat(db)
        except BaseException:
            lock.close()
            raise
        self._lock = lock
        self._sync_at = self._clean_at = 0
        return self

    def __exit__(self, *exc):
        try:
            for worker in self._workers.values():
                worker.join()
            self._workers.clear()
            with room.connect() as db:
                db.execute("delete from heartbeat where id=1")
        finally:
            self._lock.close()
            self._lock = None

    def _require_open(self):
        if self._lock is None:
            raise RuntimeError("Use Runtime as a context manager")

    @staticmethod
    def _heartbeat(db):
        db.execute("insert or replace into heartbeat values(1,?)", (time.time(),))

    def new_topic(self, title):
        self._require_open()
        return room.new_topic(title)["id"]

    def send(self, text, *, topic="main"):
        self._require_open()
        target, body = room.parse(text)
        return room.post("user", body, target, topic)

    def snapshot(self, *, topic="main", after=0, limit=80):
        self._require_open()
        return room.snapshot(after, limit, topic)

    def tick(self):
        """Refresh liveness and dispatch ready queues without waiting for replies."""
        self._require_open()
        now = time.monotonic()
        sync = now >= self._sync_at
        clean = now >= self._clean_at
        with room.connect() as db:
            self._heartbeat(db)
            if sync:
                room.sync_tasks(self.backend, db)
            if clean:
                room._prune_empty(db, 600)
            db.execute("""update msgs set state='expired' where state='pending'
                          and ts<? and target in (select name from members)""",
                       (time.time() - 300,))
            ready = room.ready_lanes(db)
        if sync:
            self._sync_at = now + 3
        if clean:
            self._clean_at = now + 60
        room.dispatch_ready(self.backend, self._workers, ready)

    def serve(self, stop=None):
        self._require_open()
        if stop is None:
            stop = threading.Event()
        while not stop.is_set():
            try:
                self.tick()
            except sqlite3.OperationalError as error:
                if getattr(error, "sqlite_errorcode", 0) & 255 not in (
                    sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED
                ):
                    raise
            stop.wait(0.8)

    def wait(self, message_id, *, timeout=30):
        """Drive all queues until this request finishes. Timeout never resubmits."""
        self._require_open()
        deadline = time.monotonic() + timeout
        while True:
            with room.connect() as db:
                row = db.execute("""select m.state, r.body from msgs m
                    left join msgs r on r.parent=m.id
                    where m.id=? and m.author='user'""", (message_id,)).fetchone()
            if row is None:
                raise KeyError(message_id)
            if row["state"] == "done":
                return row["body"]
            if row["state"] != "pending" and row["state"] != "running":
                raise RuntimeError(row["body"] or row["state"])
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(message_id)
            self.tick()
            time.sleep(min(0.1, remaining))
