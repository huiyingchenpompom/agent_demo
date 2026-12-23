import asyncio
import json
from pathlib import Path
import shutil
import time

import pytest
from fastapi.testclient import TestClient

from dev_assistant.review import analysis, flow, knowledge, repository, runner, report, model
from dev_assistant.review.api import create_app
from dev_assistant.review.mcp_client import fetch
from dev_assistant.review.training.train import read_rows
from dev_assistant.review.watch import poll


@pytest.fixture(scope="module")
def bad():
    return flow.run()


def test_callers(bad):
    g = bad["graph"]
    assert g["nodes"]==5 and g["calls"]==3 and not g["errors"]
    assert g["symbols"]==["canApply","onReply","paintResult"]
    assert "accepted" not in str(g["paths"])
    assert len(g["changes"])==1 and len(g["paths"][-1])==3
    assert "replyGen == activeGen" in g["changes"][0]["before"]
    assert "replyGen == activeGen" not in g["changes"][0]["after"]


def test_logs_and_diagram(bad):
    e = bad["evidence"]
    assert [row["id"] for row in e["logs"]]==["LOG-42","LOG-41"]
    assert [row["conflict"] for row in e["logs"]]==[True,False]
    assert not e["design"]["missing"] and len(e["design"]["matched"])==2
    assert analysis.design_check("a --> b\nb --> c",[("a","b")])["missing"]==[("b","c")]
    assert analysis.match_logs("not json\n[]",["x"])==[]


def test_offline(bad):
    assert bad["trace"]==[] and bad["review"]["status"]=="disabled"
    assert [len(x["menu"]) for x in bad["steps"]]==[3,2,1]
    assert {"design/UI-7/1","standard/RULE-3/1","history/BUG-17/1"} <= {
        h["id"] for h in bad["evidence"]["history"]["hits"]}


def test_cli(tmp_path,monkeypatch):
    from dev_assistant.review.__main__ import main
    monkeypatch.setattr("sys.argv",["review","--out",str(tmp_path),"--define","EXAMPLE=1"])
    main()
    assert (tmp_path/"report.md").exists()


def test_compile_both_versions(bad):
    if not any(shutil.which(cc) for cc in ("cl.exe","g++","clang++")):
        pytest.skip("C++ compiler unavailable")
    assert bad["tests"]["verdict"]=="regression"
    good = flow.run(scenario="fixed")
    assert good["tests"]["verdict"]=="fixed_cases"
    assert good["source"]==bad["source"]
    assert [r["new"] for r in bad["tests"]["cases"]]==[True,True,False,False]
    assert good["tests"]["runs"]["new"]["mask"]==0


def test_no_generated_code():
    cases, src = runner.generate([], [1,1,1,"system('cmd')"])
    assert "cmd" not in src and len(cases)==4
    cases,src = runner.generate([], [42,42,7,8])
    assert len(cases)==4 and cases[-1]["source"]=="stale+model"
    assert runner.generate([], [True,1,1,2])[0][-1]["source"]=="stale"


def test_semantic_probe_and_model_disagreement():
    for name,vector in model.PROBES.items():
        cases,_ = runner.generate([],vector)
        assert cases[-1]["source"]=="model"
        assert cases[-1]["expected"]==(name=="matching_reply")
    check = flow.reconcile({"status":"ok","risk":"regression"},{"verdict":"fixed_cases"})
    assert check=={"action":"manual_review","discrepancy":True}
    assert not flow.reconcile({"status":"disabled"},{"verdict":"regression"})["discrepancy"]


def test_local_planning_and_observation(monkeypatch):
    def choose(menu,context,mode):
        if "history" in menu:
            return "history"
        assert context["evidence"]["history"]
        return "logs"
    monkeypatch.setattr(model,"choose",choose)
    monkeypatch.setattr(model,"assess",lambda *a:dict(risk="uncertain",case=[51,51,3,4]))
    r = flow.run(mode="ollama")
    assert [s["action"] for s in r["steps"]]==["history","logs","design"]
    assert r["tests"]["cases"][-1]["source"]=="model"


def test_explicit_degradation(monkeypatch):
    def fail(*args):
        raise ValueError("bad output")
    monkeypatch.setattr(model,"choose",lambda *a:"shell")
    monkeypatch.setattr(knowledge,"vectorize",fail)
    monkeypatch.setattr(model,"assess",fail)
    r = flow.run(mode="ollama",dense=True)
    assert r["steps"][0]["origin"]=="fallback"
    assert r["review"]["status"]=="unavailable"
    assert r["evidence"]["history"]["method"]=="BM25+RRF"
    assert len(r["warnings"])==4


def test_hybrid(monkeypatch):
    monkeypatch.setattr(knowledge,"vectorize",lambda *a:([[1,0],[0,1],[1,0]],1))
    r = knowledge.retrieve({"review_context/design.md":"# A\nx\n# B\ny"},"query",True)
    assert r["hits"][0]["id"]=="design/B/1" and r["dimension"]==2 and r["cached"]==1


def test_external_snapshot_and_watch(tmp_path,monkeypatch):
    def forbidden(*args):
        raise AssertionError("must not execute an external repo")
    monkeypatch.setattr(runner,"verify",forbidden)
    path = repository.fixture(tmp_path,"fixed")
    file = path/"src/gate.cpp"
    file.write_text("ignored dirty file","utf8")
    out = tmp_path/"reports"
    first = repository.revision(path,"HEAD^")
    sha = poll(path,out,previous=first)
    assert poll(path,out,previous=sha)==sha
    r = json.loads((out/sha/"result.json").read_text("utf8"))
    assert r["tests"]["verdict"]=="external_static_only"
    assert "ignored" not in r["diff"] and (out/sha/"graph.mmd").exists()
    assert file.read_text("utf8")=="ignored dirty file"
    with pytest.raises(ValueError):
        flow.run(repo=path,include=["../outside"])


def test_save_and_mcp(tmp_path,bad):
    report.save(bad,tmp_path)
    assert {"report.md","graph.mmd","unit.cpp","result.json","diff.patch"}=={p.name for p in tmp_path.iterdir()}
    r = asyncio.run(asyncio.wait_for(fetch(tmp_path/"result.json"),45))
    assert r["test_result"]["verdict"]==bad["tests"]["verdict"]
    assert r["impact"]["head"]==bad["head"]


def test_api(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        assert client.post("/reviews",json={"repo":"."}).status_code==422
        assert client.get("/reviews/missing").status_code==404
        response = client.post("/reviews",json={"scenario":"fixed"})
        assert response.status_code==202
        for _ in range(300):
            data = client.get("/reviews/"+response.json()["job"]).json()
            if data["status"] in ("done","failed"):
                break
            time.sleep(.1)
        assert data["status"]=="done" and data["result"]["ms"]>0


def test_training_splits(tmp_path):
    data = Path(flow.__file__).parent/"training/cases.jsonl"
    rows = read_rows(data)
    assert len(rows["train"])==8 and len(rows["test"])==6
    sample = tmp_path/"duplicates.jsonl"
    sample.write_text(data.read_text("utf8")+json.dumps({**rows["train"][0],"code":"q","split":"test"}))
    with pytest.raises(ValueError):
        read_rows(sample)
