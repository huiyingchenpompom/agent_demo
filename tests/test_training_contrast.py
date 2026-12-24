import json
import pytest

from dev_assistant.review.training import contrast


def test_training_comparison_same_test_and_counterexamples(tmp_path):
    paths = contrast.datasets(tmp_path)
    old, new = [contrast.read_rows(paths[name]) for name in ("original","contrast")]
    assert len(old["train"])==8 and len(new["train"])==24
    assert old["test"]==new["test"] and len(new["test"])==14
    groups={row["group"] for row in new["test"]}
    assert groups.isdisjoint(row["group"] for row in new["train"])
    for group,left,right in contrast.TRAIN+contrast.CHALLENGE:
        rows=[r for r in new["train"]+new["test"] if r["group"]==group]
        assert rows[0]["code"]==rows[1]["code"] and rows[0]["label"]!=rows[1]["label"]


def test_experiment_refuses_reload_drift(tmp_path,monkeypatch):
    def fake(cmd,**kwargs):
        if "--evaluate" not in cmd:
            directory=tmp_path/"x"/"original"
            directory.mkdir()
            (directory/"metrics.json").write_text('{"base":1,"adapter":2}',encoding="utf8")
        return contrast.subprocess.CompletedProcess(cmd,0,stdout=json.dumps(dict(base=1,adapter=3)))
    monkeypatch.setattr(contrast.subprocess,"run",fake)
    with pytest.raises(ValueError,match="reloaded metrics"):
        contrast.experiment(tmp_path/"x")


def test_no_auto_deployment():
    def run(score):
        return dict(base=dict(test=dict(n=14,correct=7)),adapter=dict(test=dict(n=14,correct=score)))
    data=dict(original=run(8),contrast=run(8))
    assert not contrast.compare(data)["improved_on_fixture"]
    data["contrast"]=run(9)
    assert contrast.compare(data)["improved_on_fixture"]
    assert not contrast.compare(data)["automatic_promotion"]
    data["contrast"]["base"]["test"]["n"]=12
    with pytest.raises(ValueError):
        contrast.compare(data)
