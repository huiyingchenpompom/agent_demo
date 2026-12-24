"""Versioned local evidence summaries, with no free-form logs or model replies."""
from contextlib import closing, contextmanager
from datetime import datetime, timedelta
import json
from pathlib import Path
import re
import sqlite3
import time

from .local_data import stamp

MAX_SNAPSHOTS = 8
EVIDENCE_TTL = timedelta(hours=24)
RETENTION_SECONDS = 30 * 24 * 3600
_CODE = re.compile(r"[\w.:/-]{1,64}")


class MemoryConflict(ValueError):
    """The caller must reload the case before trying another write."""


def _identity(case_id, device, frame):
    for name, value in (("case_id", case_id), ("device", device), ("frame", frame)):
        if (not isinstance(value, str) or len(value) > 128 or value.strip() != value
                or not value.isprintable() or (not value and name != "frame")):
            raise ValueError(f"{name} 需要 128 字符以内的有效标识。")


def _encode(summary):
    if not isinstance(summary, dict) or set(summary) != {"events", "count", "outcome"}:
        raise ValueError("只允许保存事件码、数量和状态码。")
    events, count, outcome = summary["events"], summary["count"], summary["outcome"]
    if (type(count) is not int or not 1 <= count <= 100
            or not isinstance(events, list) or not 1 <= len(events) <= count):
        raise ValueError("记忆需要有效事件，日志数量为 1 到 100。")
    if any(not isinstance(code, str) or not _CODE.fullmatch(code) for code in [*events, outcome]):
        raise ValueError("记忆仅接受 1 到 64 字符的事件码和状态码。")
    return json.dumps(summary, ensure_ascii=False, sort_keys=True)


class CaseMemory:
    """One case ID binds to one device and frame, including after forget."""

    def __init__(self, path):
        if not str(path).strip() or str(path) == ":memory:":
            raise ValueError("请指定用于持久化的 SQLite 文件。")
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._transaction(write=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS diagnosis_cases (
                case_id TEXT PRIMARY KEY, device TEXT NOT NULL, frame TEXT NOT NULL,
                revision INTEGER NOT NULL, last_at TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS diagnosis_snapshots (
                case_id TEXT NOT NULL REFERENCES diagnosis_cases(case_id),
                revision INTEGER NOT NULL, at TEXT NOT NULL, expires REAL NOT NULL,
                summary TEXT NOT NULL, PRIMARY KEY (case_id, revision))""")
            db.execute("CREATE INDEX IF NOT EXISTS diagnosis_expiry ON diagnosis_snapshots(expires)")
            db.execute("DELETE FROM diagnosis_snapshots WHERE expires <= ?", (time.time(),))

    @contextmanager
    def _transaction(self, *, write=False):
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.execute("PRAGMA foreign_keys = ON")
            # Reserve the write lock before reading the revision. The check and write
            # then see one state even if two processes started from the same version.
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db

    @staticmethod
    def _head(db, case_id, device, frame):
        row = db.execute("SELECT device, frame, revision, last_at FROM diagnosis_cases WHERE case_id=?",
                         (case_id,)).fetchone()
        if row is None:
            return 0, None
        if row[:2] != (device, frame):
            raise ValueError("此案件已绑定其他设备或帧号，请核实查询条件。")
        return row[2:]

    def load(self, case_id, device, frame, at):
        """Read as of the query time. revision always refers to the current head."""
        _identity(case_id, device, frame)
        at = stamp(at, "at")
        with self._transaction() as db:
            revision, _ = self._head(db, case_id, device, frame)
            row = db.execute("""SELECT at, summary FROM diagnosis_snapshots
                WHERE case_id=? AND at<=? AND expires>? ORDER BY revision DESC LIMIT 1""",
                (case_id, at.isoformat(sep=" "), time.time())).fetchone()
        if row and at - datetime.fromisoformat(row[0]) < EVIDENCE_TTL:
            return dict(revision=revision, at=row[0], summary=json.loads(row[1]))
        return dict(revision=revision, at=None, summary=None)

    def save(self, case_id, device, frame, at, summary, expected_revision):
        """Append only from an up-to-date caller, within a single transaction."""
        _identity(case_id, device, frame)
        at = stamp(at, "at").isoformat(sep=" ")
        payload = _encode(summary)
        if type(expected_revision) is not int or expected_revision < 0:
            raise ValueError("expected_revision 必须是非负整数。")
        with self._transaction(write=True) as db:
            revision, latest = self._head(db, case_id, device, frame)
            if revision != expected_revision:
                raise MemoryConflict("案件版本已更新，请重新读取后再写入。")
            if latest and at < latest:
                raise ValueError("不能用早于最新记录的查询覆盖记忆。")
            revision += 1
            db.execute("""INSERT INTO diagnosis_cases(case_id,device,frame,revision,last_at)
                        VALUES (?,?,?,?,?) ON CONFLICT(case_id) DO UPDATE SET
                        revision=excluded.revision, last_at=excluded.last_at""",
                       (case_id, device, frame, revision, at))
            now = time.time()
            db.execute("INSERT INTO diagnosis_snapshots(case_id,revision,at,expires,summary) VALUES (?,?,?,?,?)",
                       (case_id, revision, at, now + RETENTION_SECONDS, payload))
            db.execute("DELETE FROM diagnosis_snapshots WHERE expires <= ?", (now,))
            db.execute("DELETE FROM diagnosis_snapshots WHERE case_id=? AND revision<=?",
                       (case_id, revision - MAX_SNAPSHOTS))
        return revision

    def forget(self, case_id, device, frame):
        """Erase all summaries and advance the version to invalidate pending writes."""
        _identity(case_id, device, frame)
        with self._transaction(write=True) as db:
            revision, _ = self._head(db, case_id, device, frame)
            if not revision:
                return 0
            removed = db.execute("DELETE FROM diagnosis_snapshots WHERE case_id=?", (case_id,)).rowcount
            db.execute("UPDATE diagnosis_cases SET revision=revision+1 WHERE case_id=?", (case_id,))
            return removed
