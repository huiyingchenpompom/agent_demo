"""Short SQLite transactions. Never hold a writer lock across model I/O."""
import json
import sqlite3
import time
from contextlib import contextmanager
from uuid import uuid4


class Conflict(Exception):
    """Session changed or draft is no longer actionable."""


class UnknownSession(Exception):
    pass


class Store:
    def __init__(self, path):
        self.path = path
        with self.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS sessions(
                    id TEXT PRIMARY KEY, rev INTEGER NOT NULL, data TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS tickets(
                    id TEXT PRIMARY KEY, session_id TEXT NOT NULL,
                    draft_id TEXT UNIQUE NOT NULL, serial TEXT NOT NULL,
                    issue TEXT NOT NULL, created INTEGER NOT NULL);
            """)

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=5)
        try:
            with db:
                yield db
        finally:
            db.close()

    def read(self, sid: str | None) -> tuple[str, int, dict]:
        if sid is None:
            return uuid4().hex, 0, {}
        with self.connection() as db:
            row = db.execute("SELECT rev, data FROM sessions WHERE id=?", (sid,)).fetchone()
            if row is None:
                raise UnknownSession
            return sid, row[0], json.loads(row[1])

    def save(self, sid, rev, data):
        blob = json.dumps(data, ensure_ascii=False)
        with self.connection() as db:
            if rev == 0:
                db.execute("INSERT INTO sessions VALUES(?, 1, ?)", (sid, blob))
            else:
                updated = db.execute(
                    "UPDATE sessions SET rev=rev+1, data=? WHERE id=? AND rev=?",
                    (blob, sid, rev))
                if updated.rowcount != 1:
                    raise Conflict("会话已更新，请重新查询后再操作。")

    def confirm(self, sid: str, draft_id: str) -> dict:
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute(
                "SELECT id FROM tickets WHERE session_id=? AND draft_id=?",
                (sid, draft_id)).fetchone()
            if prior:
                return {"ticket_id": prior[0], "replayed": True}
            row = db.execute("SELECT data FROM sessions WHERE id=?", (sid,)).fetchone()
            if not row:
                raise UnknownSession
            data = json.loads(row[0])
            draft = data.get("draft")
            if not draft or draft["id"] != draft_id or draft["expires"] <= time.time():
                raise Conflict("草稿无效或已过期，请重新申请报修。")
            tid = "WO-" + uuid4().hex
            db.execute("INSERT INTO tickets VALUES(?,?,?,?,?,?)",
                       (tid, sid, draft_id, draft["serial"], draft["issue"], int(time.time())))
            data.pop("draft")
            db.execute("UPDATE sessions SET rev=rev+1, data=? WHERE id=?",
                       (json.dumps(data, ensure_ascii=False), sid))
            return {"ticket_id": tid, "replayed": False}
