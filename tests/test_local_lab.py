import json
import sqlite3
from contextlib import closing

import httpx
import pytest

from aftercare.planner import PlanError, READ, choose_evidence, select
from dev_assistant import incident
from local_ai.trace import capture


@pytest.fixture
def respond(monkeypatch):
    monkeypatch.setenv("AFTERCARE_LOCAL_MODEL", "qwen3:4b")
    original = httpx.Client

    def install(payload, **extras):
        def handle(request):
            body = json.loads(request.content)
            assert body["format"]["required"] == ["action"]
            assert body["stream"] is False and "tools" not in body
            data = dict(model="qwen3:4b", done=True, done_reason="stop",
                        message={"content": json.dumps(payload)})
            data.update(extras)
            return httpx.Response(200, json=data)
        monkeypatch.setattr(httpx, "Client",
                            lambda **kw: original(transport=httpx.MockTransport(handle), **kw))
    return install


@pytest.mark.parametrize("payload,extras", [
    ({"action": "submit"}, {}), ({"action": "search_manual", "sql": "extra"}, {}),
    ({"action": "search_manual"}, {"done_reason": "length"}),
    ({"action": "search_manual"}, {"model": "other"}),
    ({"action": "search_manual"}, {"done": False}), ([], {}),
    ({"action": "search_manual"}, {"message": {"content": "invalid"}}),
])
def test_local_model_rejects_invalid(respond, payload, extras):
    respond(payload, **extras)
    with capture() as records, pytest.raises(PlanError):
        select([], READ, None, "ollama")
    assert records[0]["action"] is None


def test_limited_citation(respond):
    respond({"action": "cite:G2-01"})
    with capture() as records:
        assert choose_evidence([], [{"id": "G2-01"}], "ollama") == "G2-01"
    assert records[0]["action"] == "cite"
    with pytest.raises(PlanError):
        choose_evidence([], [{"id": "G2-02"}], "ollama")


def test_history_is_not_detail():
    with closing(sqlite3.connect(":memory:")) as db:
        incident.seed(db)
        rows = incident.history(db, "S7")
        assert [r[1] for r in rows] == ["T1", "T2"]
        assert incident.defects(db, rows[0]) == ["D1"]
        assert incident.defects(db, rows[1]) == []
        assert incident.history(db, "unknown") == []
        for sn, in db.execute("SELECT DISTINCT sn FROM work"):
            events = incident.history(db, sn)
            assert all(r[-1] != "OK" for r in events[:-1])


@pytest.mark.parametrize("case,expected", [
    ("backend", "wrong_response"), ("ui", "stale_ui"),
    ("missing", "insufficient"), ("aligned", "aligned"),
])
def test_result_does_not_depend_on_model_guess(case, expected, respond):
    assert incident.investigate(case)["result"] == expected
    for label in incident.TOOLS:
        respond({"action": label})
        data = incident.investigate(case, "ollama")
        assert data["result"] == expected
        assert data["first"] == label
        assert len(data["reads"]) <= 5
