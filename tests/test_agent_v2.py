"""Replay, policy, evidence validation and CLI acceptance without network access."""
import json
from shutil import copytree

import httpx
import pytest

from aftercare.diagnosis import local, context
from aftercare.diagnosis.memory import CaseMemory
from local_ai import workspace, coach, reading
from eval.agent_v2 import trial


@pytest.fixture
def incident(tmp_path):
    return copytree(workspace.EXAMPLE/"noisy",tmp_path/"case")


def change(folder, **patch):
    file = folder/"query.json"
    values = {**json.loads(file.read_text("utf8")),**patch}
    file.write_text(json.dumps(values),encoding="utf8")


def test_no_model_offline(incident,monkeypatch):
    monkeypatch.setattr(local,"select",lambda *a,**k: pytest.fail("planner not allowed"))
    monkeypatch.setattr(local,"examine",lambda *a,**k: pytest.fail("model not allowed"))
    result = local.diagnose(incident)
    assert not result["model_input"] and not result["trace"]
    assert result["selection"]["selected"] == ["runtime.txt:"+str(n) for n in (1,6,7,8,9,10)]
    assert result["workflow"]["stop"]=="direct_match"
    assert result["observations"]["search_manual"][0]["id"]=="manual.md/DOC-B/1"


def test_priority_survives_100_rows():
    rows = [dict(id=str(n), event="TICK", time=str(n),text="",frame="09") for n in range(100)]
    rows[85].update(event="WRITE_FAIL", text="x"*230+" EACCES")
    rows[89].update(event="READY")
    packed, skipped = context.pack(rows, {}, "?"*500)
    assert not skipped
    assert len(packed)==6
    assert [r["id"] for r in packed][:2]==["85","89"]
    assert "EACCES" in packed[0]["text"]


def test_history_requested_and_tool_budget(incident):
    change(incident,question="同样的问题历史上出现过吗？")
    full = local.diagnose(incident)
    assert full["workflow"]["stop"]=="exhausted"
    assert len(full["observations"]["search_history"])==1
    limited = local.diagnose(incident,budget=1)
    assert limited["workflow"]["stop"]=="budget"
    assert set(limited["observations"])=={"read_logs","read_config"}
    assert local.diagnose(incident,budget=0)["workflow"]["used"]==0
    with pytest.raises(ValueError):
        local.diagnose(incident,budget=4)


def test_wrong_code_does_not_skip_history(incident):
    (incident/"manual.md").write_text("# A WRITE_FAIL ENOSPC 空间不足",encoding="utf8")
    r=local.diagnose(incident)
    assert "search_history" in r["observations"]


def test_conditional_menu_and_citations(incident,monkeypatch):
    def planner(messages,tools,*args,**kwargs):
        assert set(tools)=={"read_config","search_manual"}
        assert "runtime.txt:9" in messages[0]["content"]
        return "search_manual",{}
    monkeypatch.setattr(local,"select",planner)
    seen={}
    def answer(question, packet, **kw):
        seen.update(kw)
        assert any(row["id"]=="config.csv:2" for row in packet)
        return dict(source="runtime.txt:9", observation="EACCES", next_check="核对目录")
    monkeypatch.setattr(local,"examine",answer)
    r=local.diagnose(incident,"ollama")
    assert [step["action"] for step in r["steps"]]==["read_logs","search_manual","read_config"]
    assert seen["sources"]==r["selection"]["selected"] and seen["profile"]=="diagnostic"
    assert r["opinion"]["source"]=="runtime.txt:9"
    assert not any(h["id"].startswith("history") for h in r["model_input"])


@pytest.mark.parametrize("source,observation",[("runtime.txt:3","错引"),("runtime.txt:7","只有通知"),
                                               ("manual.md/DOC-B/1","手册"),("runtime.txt:9","ENOSPC"),
                                               ("runtime.txt:9","WRITE_FAIL"), ("runtime.txt:9","EACCES ENOSPC")])
def test_fail_closed(incident,monkeypatch,source,observation):
    monkeypatch.setattr(local,"select",lambda *a,**kw: ("delete",{}))
    monkeypatch.setattr(local,"examine",lambda *a,**kw:dict(source=source,observation=observation))
    result=local.diagnose(incident,"ollama")
    assert result["opinion"] is None and len(result["warnings"])==2
    assert result["steps"][1]["origin"]=="fallback"
    assert set(result["observations"])=={"read_logs","read_config","search_manual"}


def test_model_input_budget_and_unknown_refs():
    rows=[dict(id=str(i),time="2026-06-08 10:00:00",event="E"*70,frame="1"*45,text="x"*500)
          for i in range(10)]
    docs={"search_manual":[dict(id="T"*128,text="y"*600)]*2}
    packet,skipped=context.pack(rows,docs,"?"*500)
    assert skipped and len(json.dumps(dict(question="?"*500,evidence=packet),ensure_ascii=False))<=2900
    with pytest.raises(ValueError):
        reading.examine("x",[{"id":"a"}],sources=["z"])
    with pytest.raises(ValueError):
        reading.examine("x",[{"id":"a"},{"id":"a"}])


def test_ambiguous_time_no_guess(incident,monkeypatch):
    monkeypatch.setattr(local,"examine",lambda *a,**kw: pytest.fail("should abstain"))
    with (incident/"runtime.txt").open("a", encoding="utf8") as f:
        f.write("\n2026-06-08 10:00:08 [CAM-P] [WRITE_OK] frame=714 ok\n")
    result=local.diagnose(incident,mode="ollama")
    assert result["workflow"]["stop"]=="conflicting_time"
    assert not result["model_input"] and not result["trace"]


def test_no_cross_frame_or_old_memory_as_current_evidence(incident,tmp_path):
    args=dict(case_id="C1",memory_path=tmp_path/"m.sqlite")
    local.diagnose(incident,**args)
    change(incident,at="2026-06-08 12:00:00")
    r=local.diagnose(incident,mode="ollama",**args)
    assert r["memory"]["previous"]["summary"]["outcome"]=="write_failed"
    assert not r["memory"]["saved"] and r["workflow"]["stop"]=="no_logs"
    assert not r["model_input"] and r["opinion"] is None
    with (incident/"runtime.txt").open("a",encoding="utf8") as f:
        f.write("\n2026-06-08 10:00:05 [CAM-P] [WRITE_FAIL] frame=715 timeout\n")
    change(incident,frame="",at="2026-06-08 10:00:12")
    assert local.diagnose(incident,"ollama")["workflow"]["stop"]=="need_frame"


def test_dense_error_degrades_explicitly(incident,monkeypatch):
    from dev_assistant.review import knowledge
    def down(*a,**kw):
        raise httpx.ConnectError("unavailable")
    monkeypatch.setattr(knowledge,"vectorize",down)
    result=local.diagnose(incident,dense=True)
    assert result["retrieval"]["requested_dense"]
    assert "cosine" not in result["retrieval"]["method"]
    assert "BM25" in result["warnings"][0]


def test_cli_persistence_forget_and_replay(incident,tmp_path,monkeypatch):
    monkeypatch.setattr(workspace,"CASES",tmp_path/"db.sqlite")
    out=tmp_path/"one"
    workspace.run("diagnose",incident,out=out,case_id="lab")
    assert "记忆版本" in (out/"report.md").read_text("utf8")
    assert workspace.run("forget",incident,case_id="lab")==1
    assert CaseMemory(workspace.CASES).load("lab","CAM-P","714","2026-06-08 10:00:12")["summary"] is None
    with pytest.raises(ValueError):
        workspace.run("review",incident,case_id="lab")
    with pytest.raises(ValueError):
        workspace.run("forget",incident)


def test_offline_end_to_end(tmp_path):
    checks=trial(tmp_path/"lab")
    assert len(checks)>=10 and all(checks.values())


def test_teaching_waits_and_retries():
    show=[]
    answers=iter(["7","q"])
    assert coach.teach(lambda prompt: next(answers), show.append)==1
    assert any("再看一眼" in msg for msg in show)
    assert not any("第 2 步" in msg for msg in show)
    answers=iter(["7","9","a","eacces","b","b","markAvailable"])
    assert coach.teach(lambda prompt: next(answers),show.append)==0
    assert "6 个检查点通过" in show[-1]
