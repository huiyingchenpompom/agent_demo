import sys

import pytest

from aftercare.diagnosis import sources
from aftercare.flow import chat
from aftercare.store import Store
from dev_assistant import __main__ as dev
from local_ai import lesson
from local_ai.attention import attention, cache_bytes, softmax


def test_math_demo():
    score, weights, result = attention([1, 0], [[2, 0], [0, 2]], [[1, 0], [0, 1]])
    assert score == pytest.approx([2**0.5, 0])
    assert sum(weights) == pytest.approx(1) and weights[0] > weights[1]
    assert weights == result and softmax([1000, 1000]) == [0.5, 0.5]
    assert cache_bytes(4096) == 576 * 2**20
    assert cache_bytes(4096, 32) == 4 * cache_bytes(4096)


@pytest.mark.parametrize("reverse", [True, False])
@pytest.mark.parametrize("table,extra,why", [
    ("logs", {"event": "RX_TIMEOUT"}, "mixed_events"),
    ("configs", {"mode": "continuous"}, "mixed_config"),
])
def test_disagreement_never_picks_first(tmp_path, monkeypatch, reverse, table, extra, why):
    old = sources.DATA[table]
    new = dict(old[0], id="DIFFERENT", **extra)
    monkeypatch.setitem(sources.DATA, table, [new, *old] if reverse else [*old, new])
    out = chat(Store(tmp_path / "test.db"), "offline", "诊断 CAM-1001 10点 黑屏")
    assert out["diagnosis"]["stop"] == why
    assert "初步方向" not in out["answer"]
    assert {"DIFFERENT", old[0]["id"]} <= {row["id"] for row in out["evidence"]}


@pytest.mark.parametrize("first", ["queries", "paints"])
def test_no_round_trip_for_forced_choice(monkeypatch, first):
    menus = []
    def model(msg, menu, *args, **kwargs):
        menus.append(list(menu))
        return first, {}
    monkeypatch.setattr(dev, "select", model)
    assert dev.triage(dev.CASES["late"], "ollama")["code"] == "stale"
    assert menus == [["queries", "paints"]]


def test_keep_fallback_evidence():
    case = dict(dev.CASES["camera"], failure="复检表格异常")
    result = dev.triage(case)
    assert result["code"] == "frame_mismatch"
    assert list(result["observations"]) == ["queries", "paints", "frames"]
    assert "frames" in dev.candidates("表格和相机画面异常", {})


@pytest.mark.parametrize("case,code", [
    ("1001-14", "G2-02"), ("1001-23", "no_logs"), ("1002-10", "G1-01"),
    ("late", "stale"), ("sn-ui", "stale_ui"), ("sn-missing", "insufficient")
])
def test_replay_lesson(monkeypatch, capsys, case, code):
    monkeypatch.setattr(sys, "argv", ["lesson", case])
    lesson.main()
    out = capsys.readouterr().out
    assert code in out and "本轮模型请求次数 0" in out and "模型选择" not in out
