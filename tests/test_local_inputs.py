"""Regression tests for replacing all samples. Do not require an Ollama daemon."""
import json
import shutil

import pytest

from aftercare.diagnosis.local import diagnose
from aftercare.diagnosis import local as diagnostic
from aftercare.planner import PlanError
from dev_assistant.review import flow, repository
from local_ai import workspace as lab
from local_ai import reading


def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf8")
    return path


def query(directory, **kwargs):
    q = dict(device="线 C-9", at="2026-02-20 13:05:00", minutes=5, question="为什么标签没印出？")
    write(directory/"query.json",json.dumps({**q, **kwargs},ensure_ascii=False))


def sample(tmp_path):
    root = tmp_path/"设备"
    shutil.copytree(lab.EXAMPLE/"device",root)
    return root


def test_isolation_and_non_overwriting(tmp_path):
    root = lab.init(tmp_path/"my")
    assert not list((root/"review/before").iterdir())
    assert not (root/"device/runtime.txt").exists()
    query(root/"device")
    lab.init(root)
    assert "线 C-9" in (root/"device/query.json").read_text("utf8")
    with pytest.raises(ValueError, match="一份日志"):
        diagnose(root/"device")
    with pytest.raises(ValueError, match="没有 C/C"):
        lab.run("review",root/"review",out=tmp_path/"report")


def test_midnight_filter_and_retry(tmp_path):
    root = sample(tmp_path)
    result = diagnose(root)
    assert result["counts"] == dict(total=10,other_device=1,outside_window=2,other_frame=2)
    data = result["observations"]
    assert [r["id"] for r in data["read_logs"]] == [f"runtime.txt:{i}" for i in (2,3,5,6,7)]
    assert {r["value"] for r in data["read_config"]} == {"E:/staging","60s"}
    assert [r["id"] for r in data["search_history"]] == ["history.csv:2"]
    assert data["search_manual"][0]["id"].startswith("manual.md/")
    assert "未见" in result["facts"][1]
    assert result["trace"] == []
    query(root, **{**result["query"],"minutes":2,"at":"2026-05-11 00:01:01"})
    other = diagnose(root)
    assert "runtime.txt:10" in other["facts"][1]
    assert "未见" not in other["facts"][1]


def test_unrelated_custom_csv_and_gbk(tmp_path):
    query(tmp_path,columns=dict(device="产线",text="告警内容",event="告警码"),frame="007")
    (tmp_path/"logs.csv").write_bytes(
        ("时间,产线,告警码,告警内容,帧号\n"
         "2026-02-20 13:00:00,线 C-9,PAPER,打印机缺纸,007\n"
         "2026-02-20 13:03:00,线 C-9,PAPER,另一个请求,7\n"
         "2026-02-20 13:05:00,线 C-9,OK,补纸完成,007\n").encode("gb18030"))
    r = diagnose(tmp_path)
    assert [s["text"] for s in r["observations"]["read_logs"]] == ["打印机缺纸","补纸完成"]
    assert len(r["missing"])==3
    assert "CAM-A" not in json.dumps(r)
    write(tmp_path/"runtime.log","x")
    with pytest.raises(ValueError, match="一份日志"):
        diagnose(tmp_path)


def test_empty_evidence_is_not_a_model_call(tmp_path,monkeypatch):
    root = sample(tmp_path)
    query(root)
    monkeypatch.setattr(diagnostic, "examine", lambda *a: pytest.fail("no evidence"))
    result = diagnose(root,"ollama")
    assert result["trace"] == [] and result["opinion"] is None
    assert result["observations"] == {"read_logs":[]}
    assert "停止" in result["facts"][0]


def test_no_cloud_fallback_and_honest_failure(tmp_path,monkeypatch):
    path = sample(tmp_path)
    with pytest.raises(ValueError):
        diagnose(path,"deepseek")
    def stop(*args,**kwargs):
        raise PlanError
    def unavailable(*args,**kwargs):
        raise ValueError
    monkeypatch.setattr(diagnostic,"select",stop)
    monkeypatch.setattr(diagnostic,"examine",unavailable)
    r = diagnose(path,"ollama")
    assert r["steps"][1]["origin"] == "fallback"
    assert r["warnings"] and not r["opinion"]


def test_custom_text_error_location(tmp_path):
    query(tmp_path)
    write(tmp_path/"runtime.log","wrong format")
    with pytest.raises(ValueError,match="runtime.log:1"):
        diagnose(tmp_path)
    write(tmp_path/"runtime.log","[2026-02-20 13:01:02.500] [线 C-9] [PAPER] 打印机缺纸")
    r = diagnose(tmp_path)
    assert "未指定帧号" in r["facts"][0]
    assert r["observations"]["read_logs"][0]["event"]=="PAPER"


def test_user_code_pair(tmp_path,monkeypatch):
    def forbidden(*a):
        pytest.fail("No fixture, git or binary execution for a loose file pair.")
    monkeypatch.setattr(repository, "git", forbidden)
    monkeypatch.setattr(flow.runner, "verify", forbidden)
    before = write(tmp_path/"旧.cpp","bool allow(int qty){ return qty > 0; }\n")
    after = write(tmp_path/"新.cpp","bool allow(int qty){ return qty >= 0; }\n")
    context = tmp_path/"资料"
    write(context/"events.jsonl",'{"symbol":"Stock::allow","message":"qty=0 invalid"}')
    result = flow.run(before=before, after=after, context=context)
    assert result["changed"] == ["新.cpp"]
    assert result["evidence"]["logs"][0]["text"]=="qty=0 invalid"
    assert result["tests"]["verdict"]=="external_static_only"
    assert result["evidence"]["history"]["hits"] == []
    assert "qty >=" in result["diff"]
    with pytest.raises(ValueError):
        flow.run(before=before,after=before)
    with pytest.raises(ValueError):
        flow.run(before=before)
    with pytest.raises(ValueError):
        flow.run(context=context)
    with pytest.raises(ValueError):
        flow.run(repo=tmp_path,before=before,after=after)


def test_cross_file_log_callee_and_report(tmp_path):
    out = tmp_path/"report"
    r = lab.run("review",lab.EXAMPLE/"review",out=out)
    assert r["graph"]["nodes"]==6 and r["graph"]["calls"]==5
    assert set(r["graph"]["symbols"])=={"handleFrame","drainQueue","captureDone"}
    assert "persistImage" in r["graph"]["log_symbols"]
    assert "ENOSPC" in r["evidence"]["logs"][2]["text"]
    assert r["tests"]["verdict"]=="external_static_only"
    assert not (out/"unit.cpp").exists()
    with pytest.raises(ValueError, match="覆盖"):
        lab.run("review",lab.EXAMPLE/"review",out=out)


def test_git_context_replacement(tmp_path):
    repo = repository.fixture(tmp_path, "regression")
    ctx = tmp_path/"empty"
    ctx.mkdir()
    r = flow.run(repo=repo,context=ctx)
    assert r["inputs"]["files"]==[]
    assert r["evidence"]["logs"]==[] and r["evidence"]["history"]["hits"]==[]
    assert not r["evidence"]["design"]["declared"]


def test_device_to_review(tmp_path):
    dest = tmp_path/"diagnosis"
    lab.run("diagnose",lab.EXAMPLE/"device",out=dest)
    path = lab.EXAMPLE/"review"
    r = flow.run(before=path/"before",after=path/"after",context=dest/"review_context")
    logs = r["evidence"]["logs"]
    assert [row["id"] for row in logs] == ["runtime.txt:2","runtime.txt:3","runtime.txt:5","runtime.txt:6"]
    assert not any("CAM-B" in row["text"] or "429" in row["text"] for row in logs)


def test_model_cannot_invent_citations(monkeypatch):
    monkeypatch.setenv("AFTERCARE_LOCAL_MODEL","qwen3:4b")
    class Mock:
        def __init__(self, **kwargs):
            pass
        def __enter__(self):
            return self
        def __exit__(self,*args):
            pass
        def post(self,url,json):
            assert url.startswith("http://127.0.0.1:")
            assert json["format"]["properties"]["source"]["enum"]==["L2"]
            return self
        def raise_for_status(self):
            return self
        def json(self):
            return dict(model="qwen3:4b", done=True, done_reason="stop",
                        message=dict(content='{"source":"L99","observation":"x","next_check":"y"}'))
    monkeypatch.setattr(reading.httpx, "Client", Mock)
    with pytest.raises(ValueError,match="引用"):
        reading.examine("x",[dict(id="L2",text="x")])
