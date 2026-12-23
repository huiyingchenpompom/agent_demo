import json
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

from aftercare.api import create_app
from aftercare.diagnosis import engine, sources
from aftercare.flow import chat
from aftercare.planner import PlanError
from aftercare.store import Store
from evaluate_diagnosis import run


@pytest.fixture
def db(tmp_path):
    return Store(tmp_path / "sim.db")


def test_paths_and_citations(db):
    cases = list(run(db))
    assert len(cases) >= 10
    assert not any(e for _, _, e in cases), cases


def test_change_only_log_replans_and_preserves_binding(db, monkeypatch):
    question = "诊断 CAM-1001 10点 黑屏"
    first = chat(db, "offline", question)
    assert first["evidence"][-1]["id"] == "G2-04"
    monkeypatch.setitem(sources.DATA, "logs", [
        dict(id="FRESH", serial="CAM-1001", hour=10, event="RX_TIMEOUT", text="接收超时"),
        dict(id="OTHER", serial="CAM-1002", hour=10, event="FRAME_OK", text="无关记录"),
    ])
    second = chat(db, "offline", question, first["session_id"])
    assert first["trace"][3] == "read_config" and second["trace"][3] == "search_history"
    assert [r["id"] for r in second["evidence"]] == ["FRESH","H14","C10","G2-02"]
    assert "G2-04" not in second["answer"]


def test_model_timeout_during_diagnosis_bubbles_out(db, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "fixture")
    with patch.object(httpx, "post", side_effect=httpx.ReadTimeout("simulated")):
        with pytest.raises(PlanError):
            chat(db, "deepseek", "诊断 CAM-1001 10点 黑屏")
    with db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0


@pytest.mark.parametrize("q,last", [
    ("诊断 CAM-1001 25点 黑屏", "ask_window"),
    ("诊断 CAM-1001 昨天10点 黑屏", "ask_window"),
    ("诊断 CAM-1001 14:76 黑屏", "ask_window"),
    ("诊断 CAM-1001 10点到11点 黑屏", "ask_window"),
    ("诊断 CAM-1001 固件1.0 无图", "check_scope"),
    ("诊断 CAM-1001 VISION-U2 无图", "check_scope"),
    ("诊断 CAM-9999 黑屏", "unknown"),
    ("诊断 CAM-1001 和 CAM-1002", "ambiguous"),
])
def test_invalid_scope_before_observation(db, q, last):
    out = chat(db, "offline", q)
    assert out["trace"][-1] == last
    assert "diagnosis" not in out


def test_pending_then_ticket_and_switch(db):
    sid = chat(db, "offline", "诊断 10点 黑屏")["session_id"]
    result = chat(db, "offline", "CAM-1001", sid)
    assert result["diagnosis"]["steps"][-1]["query"] == "外部触发无响应"
    assert "G2-01" not in result["answer"] and "G2-04" in result["answer"]
    assert "steps" not in db.read(sid)[2]
    d = chat(db, "offline", "申请报修", sid)["draft"]
    assert d["issue"] == "诊断 10点 黑屏"
    other = chat(db, "offline", "诊断 CAM-3001 黑屏", sid)
    assert not other["draft"] and not other["evidence"]
    assert "G2-04" not in other["answer"]
    with db.connection() as c:
        assert c.execute("SELECT COUNT(*) FROM tickets").fetchone()[0] == 0


def test_seriously_conflicting_or_missing_sources(db, monkeypatch):
    q = "诊断 CAM-1001 10点 无图"
    monkeypatch.setitem(sources.DATA, "configs", [])
    assert chat(db, "offline", q)["diagnosis"]["stop"] == "missing_config"
    monkeypatch.setitem(sources.DATA, "logs", [{"id":"X","serial":"CAM-1001","hour":10,
                                               "event":"UNKNOWN","text":"未知"}])
    assert chat(db, "offline", q)["diagnosis"]["stop"] == "unknown_event"


def test_no_match_two_queries(db, monkeypatch):
    monkeypatch.setattr(sources, "search", lambda *args: [])
    out = chat(db, "offline", "诊断 CAM-1002 黑屏")
    assert out["diagnosis"]["stop"] == "insufficient"
    assert out["trace"].count("refine_manual") == 1 and "G1-01" not in out["answer"]


def test_limits(db, monkeypatch):
    monkeypatch.setattr(engine, "MAX_READS", 2)
    assert chat(db, "offline", "诊断 CAM-1001 无图")["trace"][-1] == "budget"
    monkeypatch.setattr(engine, "SECONDS", 0)
    assert chat(db, "offline", "诊断 CAM-1001 无图")["trace"][-1] == "timeout"


def response(name, args=None):
    fn = dict(name=name, arguments=json.dumps(args or {}))
    return httpx.Response(200, request=httpx.Request("POST", "https://example.invalid"),
                          json={"choices":[{"message":{"tool_calls":[{"function":fn}]}}]})


def test_replan_with_fresh_evidence_and_skip_history(db, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "fixture")
    actions = iter(["search_manual", "refine_manual", "read_config", "finish"])
    seen = []

    def provider(url, **kwargs):
        body = kwargs["json"]
        prompt = json.loads(body["messages"][1]["content"])
        assert "CAM-1001" not in body["messages"][1]["content"]
        seen.append([step["tool"] for step in prompt["observations"]])
        menu = [x["function"]["name"] for x in body["tools"]]
        assert not set(seen[-1]).intersection(menu)
        assert "draft_ticket" not in menu and "submit" not in menu
        name = next(actions)
        assert name in menu
        return response(name)

    monkeypatch.setattr(httpx, "post", provider)
    out = chat(db, "deepseek", "诊断 CAM-1001 黑屏")
    assert seen == [["read_logs","search_manual","refine_manual","read_config"][:i] for i in range(1,5)]
    assert "G2-04" in out["answer"] and "search_history" not in out["trace"]


@pytest.mark.parametrize("bad,args", [("finish",{}), ("submit",{}), ("read_logs",{}),
                                      ("read_config",{"serial":"CAM-1002"})])
def test_invalid_suggestion_http_rollback(tmp_path, monkeypatch, bad, args):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "fixture")
    replies = iter([response("read_config"), response(bad,args)])
    if bad == "read_config":
        replies = iter([response(bad,args)])
    monkeypatch.setattr(httpx, "post", lambda *a, **kw:next(replies))
    with TestClient(create_app(tmp_path/"web.db","deepseek")) as c:
        sid = c.post("/chat", json={"message":"CAM-1001"}).json()["session_id"]
        original = c.app.state.store.read(sid)
        assert c.post("/chat", json={"message":"诊断 黑屏", "session_id":sid}).status_code == 503
        assert c.app.state.store.read(sid) == original


def test_ollama_loopback_only(db,monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "do-not-send")
    monkeypatch.setenv("AFTERCARE_LOCAL_MODEL","qwen3:4b")
    def fake(request):
        assert request.url.host == "127.0.0.1" and request.url.port == 11434
        assert "authorization" not in request.headers
        assert json.loads(request.content)["model"] == "qwen3:4b"
        assert request.url.path == "/api/chat" and json.loads(request.content)["think"] is False
        name = "search_manual" if "G1-01" not in request.content.decode() else "finish"
        return httpx.Response(200, json={"done": True, "model": "qwen3:4b",
            "done_reason": "stop", "message": {"content": json.dumps({"action": name})}})
    original = httpx.Client
    def client(**kwargs):
        assert not kwargs["trust_env"] and not kwargs["follow_redirects"]
        return original(transport=httpx.MockTransport(fake), **kwargs)
    with patch.object(httpx,"Client",client):
        out = chat(db, "ollama", "诊断 CAM-1002 黑屏")
        assert out["trace"][-1] == "complete"
        monkeypatch.setenv("AFTERCARE_LOCAL_MODEL","unknown-cloud")
        with pytest.raises(PlanError):
            chat(db, "ollama", "诊断 CAM-1002 黑屏")
