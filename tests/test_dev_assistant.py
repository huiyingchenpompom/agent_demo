import pytest

from dev_assistant.__main__ import CASES, triage


@pytest.mark.parametrize("key,code", [
    ("late","stale"), ("aligned","aligned"), ("camera","frame_mismatch"), ("missing","missing")
])
def test_replay(key,code):
    result = triage(CASES[key])
    assert result["code"] == code and result["test"]
    assert len(result["observations"]) <= 3
    if key == "late":
        assert result["refs"] == ["Q1","V2"]


def test_no_external_provider():
    with pytest.raises(ValueError):
        triage(CASES["late"],"deepseek")


def test_local_model_can_request_paints_before_queries(monkeypatch):
    from dev_assistant import __main__ as dev
    calls = iter(["paints","queries"])

    def choose(messages, menu, default, mode, **kw):
        name = next(calls)
        assert name in menu and mode == "ollama"
        return name, {}

    monkeypatch.setattr(dev, "select", choose)
    answer = triage(CASES["late"], "ollama")
    assert list(answer["observations"]) == ["paints", "queries"] and answer["code"] == "stale"
