"""SQLite case memory tests use independent connections and local synthetic events."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import sqlite3
from threading import Barrier

import pytest

from aftercare.diagnosis import memory
from aftercare.diagnosis.memory import CaseMemory, MemoryConflict


CASE = ("ticket-4", "CAM-A", "007")
START = "2026-05-10 23:59:59"
END = "2026-05-11 00:01:00"
FAILED = dict(count=2, events=["READY", "WRITE_FAIL"], outcome="write_failed")
RECOVERED = dict(count=3, events=["READY", "WRITE_FAIL", "WRITE_OK"], outcome="retry_ok")


@pytest.fixture
def store(tmp_path):
    return CaseMemory(tmp_path/"私有"/"memory.sqlite")


def test_persistent_as_of_read_and_same_timestamp(store):
    assert store.load(*CASE, END) == dict(revision=0, at=None, summary=None)
    assert store.save(*CASE, START, FAILED, 0) == 1
    assert CaseMemory(store.path).save(*CASE, END, RECOVERED, 1) == 2
    assert store.load(*CASE, "2026-05-10 23:59:58.999") == dict(revision=2, at=None, summary=None)
    assert store.load(*CASE, START) == dict(revision=2, at=START, summary=FAILED)
    assert store.load(*CASE, END)["summary"] == RECOVERED
    assert store.save(*CASE, "2026-05-11T00:01:00.000", FAILED, 2) == 3
    assert store.load(*CASE, END) == dict(revision=3, at=END, summary=FAILED)
    with pytest.raises(ValueError, match="早于"):
        store.save(*CASE, START, FAILED, 3)


@pytest.mark.parametrize("device,frame", [("CAM-B","007"),("CAM-A","7"),("CAM-A","")])
def test_device_and_frame_binding(store, device, frame):
    store.save(*CASE, START, FAILED, 0)
    wrong = (CASE[0], device, frame)
    for action, args in [(store.load,(END,)), (store.save,(END, RECOVERED, 1)), (store.forget,())]:
        with pytest.raises(ValueError, match="绑定"):
            action(*wrong, *args)
    assert store.load(*CASE, END)["summary"] == FAILED
    assert store.load("另案", CASE[1], CASE[2], END)["summary"] is None
    assert store.save("无帧号", CASE[1], "", END, RECOVERED, 0) == 1


def test_atomic_conflict_two_writers(store):
    barrier = Barrier(2, timeout=10)
    def contender(summary):
        other = CaseMemory(store.path)
        version = other.load(*CASE, END)["revision"]
        barrier.wait()
        try:
            return other.save(*CASE, END, summary, version)
        except MemoryConflict:
            return "conflict"
    with ThreadPoolExecutor(max_workers=2) as workers:
        outcomes = list(workers.map(contender, [FAILED, RECOVERED]))
    assert set(outcomes) == {1, "conflict"}
    assert store.load(*CASE, END)["summary"] == [FAILED, RECOVERED][outcomes.index(1)]


def test_forget_isolated_and_stale_writes_cannot_restore_history(store):
    assert store.forget(*CASE) == 0
    store.save(*CASE, START, FAILED, 0)
    store.save(*CASE, END, RECOVERED, 1)
    store.save("other", "CAM-A", "007", END, RECOVERED, 0)
    assert store.forget(*CASE) == 2
    assert CaseMemory(store.path).load(*CASE, END) == dict(revision=3, at=None, summary=None)
    assert store.load("other", "CAM-A", "007", END)["summary"] == RECOVERED
    with pytest.raises(ValueError, match="绑定"):
        store.load(CASE[0], "CAM-C", "007", END)
    for old in (0,1,2):
        with pytest.raises(MemoryConflict):
            store.save(*CASE, END, FAILED, old)
    assert store.save(*CASE, END, RECOVERED, 3) == 4


def test_rolling_limit_and_query_time_expiry(store):
    for i in range(10):
        store.save(*CASE, f"2026-05-10 08:00:{i:02}", FAILED, i)
    assert store.load(*CASE, "2026-05-10 08:00:01")["summary"] is None
    assert store.load(*CASE, "2026-05-10 08:00:02")["summary"] == FAILED
    assert store.load(*CASE, "2026-05-11 08:00:08.999999")["summary"] == FAILED
    assert store.load(*CASE, "2026-05-11 08:00:09")["summary"] is None
    assert store.forget(*CASE) == 8


def test_wall_clock_expiration_independent_of_replayed_timestamp(store, monkeypatch):
    monkeypatch.setattr(memory.time, "time", lambda: 10.0)
    store.save(*CASE, START, FAILED, 0)
    monkeypatch.setattr(memory.time, "time", lambda: 10.0 + 30*24*3600)
    assert store.load(*CASE, START)["summary"] is None
    assert CaseMemory(store.path).load(*CASE, START)["revision"] == 1
    with closing(sqlite3.connect(store.path)) as db:
        assert db.execute("SELECT COUNT(*) FROM diagnosis_snapshots").fetchone()[0] == 0


@pytest.mark.parametrize("bad", [
    {}, None, dict(FAILED, count=0), dict(FAILED, count=True), dict(FAILED, count=1),
    dict(FAILED, count=101), dict(FAILED, events=[]), dict(FAILED, events="WRITE_FAIL"),
    dict(FAILED, events=["raw user text"]), dict(FAILED, outcome=""), dict(FAILED, log="raw"),
])
def test_invalid_or_empty_input_never_overwrites(store, bad):
    store.save(*CASE, START, FAILED, 0)
    with pytest.raises(ValueError):
        store.save(*CASE, END, bad, 1)
    assert store.load(*CASE, END) == dict(revision=1, at=START, summary=FAILED)


def test_validate_identity_version_and_timestamp(store):
    for key in [("", "cam", ""), ("case", "", ""), (" case", "cam", ""), ("case","cam",None)]:
        with pytest.raises(ValueError):
            store.load(*key, START)
    with pytest.raises(ValueError):
        store.save(*CASE, "2026-02-31 13:15:12", FAILED, 0)
    for rev in (False, -1, "0"):
        with pytest.raises(ValueError):
            store.save(*CASE, END, FAILED, rev)
    assert store.load(*CASE, END)["revision"] == 0
