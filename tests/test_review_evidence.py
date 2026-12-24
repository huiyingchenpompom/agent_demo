"""Counterexamples for log screening. No live model or external binary."""
import json

from dev_assistant.review import analysis, flow, model, report


def choose(*entries):
    lines = "\n".join(json.dumps(dict(symbol="persistImage", **row)) for row in entries)
    return analysis.match_log_evidence(lines, ["persistImage"])


def test_late_error_survives_both_limits():
    hits, meta = choose(*[dict(text=f"frame={i} OK") for i in range(14)],
                        dict(text="frame=14 ENOSPC"))
    assert len(hits) == 10 and hits[-1]["id"] == "events.jsonl:15"
    assert meta["matched"] == 15
    assert meta["model_omitted"] == 12 and meta["report_omitted"] == 5
    assert meta["selected_ids"] == ["events.jsonl:1", "events.jsonl:2", "events.jsonl:15"]
    assert "ENOSPC" in meta["reasons"]["events.jsonl:15"]
    assert meta["model_input_ids"] == []


def test_choose_distinct_signals_then_restore_timeline():
    hits, meta = choose(
        dict(id="e3", text="2026-05-11 00:00:03 [WRITE_FAIL] frame=7"),
        dict(id="e4", text="2026-05-11 00:00:04 [WRITE_FAIL] frame=8"),
        dict(id="e2", text="2026-05-11 00:00:01 READ_FAIL"),
        dict(id="e1", text="2026-05-10 23:59:59 retry"))
    assert [row["id"] for row in hits] == ["e1","e2","e3","e4"]
    assert meta["ordering"] == "time"
    assert meta["selected_ids"] == ["e1", "e2", "e3"]


def test_ambiguous_ids_replaced_and_partial_times_use_file_order():
    hits, meta = choose(dict(id="diff",text="x"),
                        dict(id="same",text="2026-05-11 00:00:05 y"),
                        dict(id="same",text="2026-05-11 00:00:01 z"))
    assert meta["ordering"] == "source"
    assert meta["selected_ids"] == ["log-row/1","log-row/2","log-row/3"]
    assert [row["id"] for row in hits] == meta["selected_ids"]


def test_conflict_priority_and_long_prefix():
    hits, meta = choose(dict(text="正常"),dict(text="重试"),
                        dict(level="ERROR",text="I/O"),
                        dict(text="x"*500 + " 超时"),
                        dict(part=3,activePart=4,replyGen=2,activeGen=2,painted=True))
    assert meta["selected_ids"] == ["events.jsonl:3","events.jsonl:4","events.jsonl:5"]
    assert "不一致" in meta["reasons"]["events.jsonl:5"]
    assert len(hits[3]["text"]) <= 260 and "超时" in hits[3]["text"]


def test_only_selected_rows_reach_model_and_citation_list(tmp_path,monkeypatch):
    before, after = tmp_path/"before.cpp",tmp_path/"after.cpp"
    before.write_text("bool save(int id){return id>0;}",encoding="utf8")
    after.write_text("bool save(int id){return id>=0;}",encoding="utf8")
    context = tmp_path/"context"
    context.mkdir()
    (context/"runtime.txt").write_text("save OK\n"*14+"\nsave WRITE_FAIL\n",encoding="utf8")
    expected = ["runtime.txt:1", "runtime.txt:2", "runtime.txt:16"]
    seen = []
    def check(packet):
        ids = [row["id"] for row in packet["evidence"]["logs"]]
        seen.append(ids)
        assert ids == expected
    def fake_choose(menu,packet,mode):
        if "logs" in menu:
            return "logs"
        check(packet)
        return menu[0]
    def fake_assess(packet,allowed,demo):
        check(packet)
        assert not demo and allowed == ["diff", *expected]
        return dict(risk="uncertain",reason="x",evidence=expected[-1],
                    suggestion="x",test="x",case=None)
    monkeypatch.setattr(model,"choose",fake_choose)
    monkeypatch.setattr(model,"assess",fake_assess)
    kwargs = dict(before=before,after=after,context=context)
    r = flow.run(mode="ollama",**kwargs)
    assert len(seen)==2
    assert r["log_selection"]["model_input_ids"] == expected
    assert len(r["evidence"]["logs"]) == 10
    md = report.markdown(r)
    assert "runtime.txt:16" in md and "12 条" in md and "5 条" in md
    assert "仅报告" in md and "入选" in md
    offline = flow.run(mode="offline",**kwargs)
    assert offline["log_selection"]["model_input_ids"] == []
    assert offline["log_selection"]["selected_ids"] == expected
    assert "离线模式未向模型发送日志" in report.markdown(offline)
