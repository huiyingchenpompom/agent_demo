import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import httpx
import pytest
from fastapi.testclient import TestClient

from aftercare.api import create_app
from aftercare.catalog import warranty
from aftercare.flow import chat
from aftercare.planner import PlanError, select, READ
from aftercare.store import Store, Conflict


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "tmp.db")) as api:
        yield api


def ask(c, message, sid=None):
    reply = c.post("/chat", json={"message": message, "session_id": sid})
    assert reply.status_code == 200, reply.text
    return reply.json()


def draft(c):
    sid = ask(c, "CAM-1001 黑屏")["session_id"]
    record = ask(c, "请帮我申请报修", sid)["draft"]
    assert record["issue"] == "黑屏" and record["serial"] == "CAM-1001"
    return {"session_id": sid, "draft_id": record["id"]}


def test_missing_device_then_switch(client):
    r = ask(client, "相机昨天还好，今天黑屏了")
    assert r["trace"] == ["ask_serial"]
    sid = r["session_id"]
    assert ask(client, "编号是 CAM-1001", sid)["evidence"][0]["id"] == "G2-01"
    assert ask(client, "CAM-1002 黑屏", sid)["evidence"][0]["id"] == "G1-01"
    assert ask(client, "CAM-2001 黑屏", sid)["evidence"][0]["id"] == "U1-01"
    assert not ask(client, "CAM-3001 黑屏", sid)["evidence"]
    assert not ask(client, "CAM-1001 和 CAM-2001", sid)["asset"]
    assert not ask(client, "CAM-9999 无图", sid)["asset"]


def test_device_change_clears_old_draft_context(client):
    sid = ask(client, "CAM-1001 黑屏")["session_id"]
    assert not ask(client, "CAM-1002 申请报修", sid)["draft"]


def test_term_is_inclusive():
    assert warranty("CAM-1001", date(2028, 1, 31))["status"] == "在保"
    assert warranty("CAM-1001", date(2028, 2, 1))["status"] == "已过期"
    assert warranty("CAM-3001")["status"] == "待核实"


def test_unknown_session_and_extra_args(client):
    assert client.post("/chat", json={"message": "hi", "session_id": "0"*32}).status_code == 404
    for payload in [{"message": " "}, {"message": "x"*361}, {"message": "ok", "mode": "deepseek"}]:
        assert client.post("/chat", json=payload).status_code == 422
    assert client.get("/").status_code == 200
    assert not ask(client, "CAM-1001 直接提交工单")["draft"]


def test_confirm_scoped_replay_and_tamper(client):
    data = draft(client)
    other = ask(client, "CAM-2001 黑屏")["session_id"]
    assert client.post("/confirm", json={**data, "session_id": other}).status_code == 409
    assert client.post("/confirm", json={**data, "issue": "调包"}).status_code == 422
    one = client.post("/confirm", json=data).json()
    two = client.post("/confirm", json=data).json()
    assert one["ticket_id"] == two["ticket_id"] and not one["replayed"] and two["replayed"]


def test_draft_invalidated_by_successful_turn(client):
    data = draft(client)
    ask(client, "还在保修期吗", data["session_id"])
    assert client.post("/confirm", json=data).status_code == 409


def test_expired(client):
    d = draft(client)
    store = client.app.state.store
    sid, rev, mem = store.read(d["session_id"])
    mem["draft"]["expires"] = 1
    store.save(sid, rev, mem)
    assert client.post("/confirm", json=d).status_code == 409


def test_concurrent_approval(tmp_path):
    path = tmp_path / "same.db"
    db = Store(path)
    sid = chat(db, "offline", "CAM-1001 黑屏")["session_id"]
    token = chat(db, "offline", "申请报修", sid)["draft"]["id"]
    old = db.read(sid)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: db.confirm(sid, token), range(24)))
    assert len({r["ticket_id"] for r in results}) == 1
    assert sum(r["replayed"] for r in results) == 23
    with db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM tickets").fetchone()[0] == 1
    with pytest.raises(Conflict):
        db.save(*old)
    assert Store(path).confirm(sid, token)["replayed"]


def model_output(name, args):
    call = {"id": "foo", "function": {"name": name, "arguments": json.dumps(args)}}
    return httpx.Response(200, request=httpx.Request("POST", "https://example.invalid/"),
                          json={"choices": [{"message": {"tool_calls": [call]}}]})


def test_mock_remote_selection(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "fixture")
    responses = iter([model_output("search_manual", {}), model_output("cite", {"id":"G2-04"})])
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: next(responses))
    result = chat(Store(tmp_path / "foo.db"), "deepseek", "CAM-1001 有脉冲但没有图像")
    assert result["evidence"][0]["id"] == "G2-04"


@pytest.mark.parametrize("name,args", [("submit", {}), ("search_manual", {"serial":"X"}), ("cite", {})])
def test_forbidden_tools(name, args, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "fixture")
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: model_output(name, args))
    with pytest.raises(PlanError):
        select([], READ, None, "deepseek")


def test_fabricated_evidence_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "fixture")
    responses = iter([model_output("search_manual", {}), model_output("cite", {"id":"U1-01"})])
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: next(responses))
    with TestClient(create_app(tmp_path/"x.db", "deepseek")) as c:
        r = c.post("/chat", json={"message":"CAM-1001 黑屏"})
        assert r.status_code == 503
        with c.app.state.store.connection() as db:
            assert db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0


def test_timeout_is_not_silent_fallback(tmp_path, monkeypatch):
    def fail(*args, **kwargs):
        raise httpx.ReadTimeout("simulated")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "fixture")
    monkeypatch.setattr(httpx, "post", fail)
    with TestClient(create_app(tmp_path / "x.db", "deepseek")) as c:
        assert c.post("/chat", json={"message": "CAM-1001 黑屏"}).status_code == 503
