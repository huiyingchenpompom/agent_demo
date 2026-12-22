"""Regression after an observed tool call cited the wrong, but valid, extract."""
import httpx
import pytest
from aftercare.flow import chat
from aftercare.store import Store


@pytest.mark.parametrize("choice,expected", [("外部触发", "G2-04"), ("普通预览", "G2-01")])
def test_replay_too_generic_citation(tmp_path, monkeypatch, choice, expected):
    replies = iter([("search_manual", "{}"), ("cite", '{"id":"G2-01"}')])

    def replay(*a, **kwargs):
        name, args = next(replies)
        msg = {"tool_calls": [{"function": {"name": name, "arguments": args}}]}
        return httpx.Response(200, request=httpx.Request("POST", "https://example.invalid/"),
                              json={"choices":[{"message": msg}]})

    monkeypatch.setenv("DEEPSEEK_API_KEY", "fixture")
    monkeypatch.setattr(httpx, "post", replay)
    db = Store(tmp_path / "test.db")
    first = chat(db, "deepseek", "CAM-1001 有脉冲但没有图像")
    assert not first["evidence"] and first["trace"][-1] == "check_mode"
    second = chat(db, "deepseek", choice, first["session_id"])
    assert second["evidence"][0]["id"] == expected
    assert "confirmed_mode" in second["trace"]
    assert "有脉冲" in db.read(first["session_id"])[2]["issue"]


def test_monitor_does_not_get_camera_procedure(tmp_path):
    out = chat(Store(tmp_path / "t.db"), "offline", "CAM-1002 相机没问题，是显示器黑屏")
    assert out["trace"][-1] == "check_subject" and not out["evidence"]


def test_switch_while_clarifying(tmp_path):
    store = Store(tmp_path / "t.db")
    r = chat(store, "offline", "CAM-2001 有触发信号没画面")
    assert r["trace"][-1] == "check_mode"
    r = chat(store, "offline", "CAM-1001 黑屏", r["session_id"])
    assert r["evidence"][0]["id"] == "G2-01"
    assert not store.read(r["session_id"])[2].get("ask_mode")
