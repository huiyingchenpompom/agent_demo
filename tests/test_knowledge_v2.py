"""Evidence tests for the shared device/manual and code review retriever."""
import json

import pytest

from dev_assistant.review import knowledge
from eval.retrieval_v2 import evaluate


def files(markdown):
    return {"review_context/design.md": markdown}


def test_label_compatibility_and_same_title():
    docs = knowledge.chunks(files("# A\nfirst\n# A\nsecond\n# A~2\nthird"))
    assert docs["design/A/1"]["text"].endswith("first")
    assert docs["design/A~2/1"]["text"].endswith("third")
    assert docs["design/A~3/1"]["text"].endswith("second")
    docs = knowledge.chunks(files("# A\n" + "申" * 700))
    assert list(docs) == ["design/A/1","design/A/2"]
    with pytest.raises(ValueError,match="256"):
        knowledge.chunks(files("# Repeated title\nbody\n"*257))


def test_identifier_specificity_and_score_breakdown():
    docs = files("# A\nE-2090 accept_reply_count acceptReplyV2\n"
                 "# B\nE-209 accept_reply acceptReply ENOSPC")
    rows = knowledge.retrieve(docs,"故障E-209返回 accept_reply acceptReply ENOSPC 428")["hits"]
    assert rows[0]["id"]=="design/B/1"
    assert rows[0]["matched_identifiers"]==["E-209","ENOSPC","acceptReply","accept_reply"]
    assert rows[0]["rerank_bonus"]==0.006
    assert rows[0]["score"]==pytest.approx(rows[0]["rrf"]+0.006)
    assert rows[1]["matched_identifiers"]==[]
    assert "428" not in knowledge.identifiers("frame 428")


def test_late_exact_match_survives_candidate_limit():
    text = "".join(f"# N{i}\n预览失败 文件不存在 读取文件失败\n" for i in range(10))
    text += "# MATCH\nE-447 卷配额\n" + "如何核查日志以及磁盘情况"*20
    rows = knowledge.retrieve(files(text),"预览失败 文件不存在 读取文件失败 E-447",top=1)["hits"]
    assert rows[0]["id"]=="design/MATCH/1"


def test_repeated_passages_do_not_hide_other_sources():
    docs = files("# DOC-10 传输超时\nRX_TIMEOUT 查看 交换机\n"
                 "# DOC-11 传输超时\nRX_TIMEOUT 查看\n交换机\n"
                 "# DOC-12 传输超时\nRX_TIMEOUT 禁止查看交换机\n"
                 "# DOC-13 传输超时\nRX_TIMEOUT 查看 网卡")
    result = knowledge.retrieve(docs,"传输超时 RX_TIMEOUT",domain="device")
    assert result["deduplicated"]==1
    assert len(result["hits"])==3
    assert [row["duplicate_ids"] for row in result["hits"] if row["duplicate_ids"]]==[["design/DOC-11/1"]]
    assert any("禁止" in row["text"] for row in result["hits"])


def test_domains_use_distinct_query_instructions(monkeypatch):
    queries = []
    def embed(texts,cache):
        queries.append(texts[0])
        return [[1.,0.],[0.,1.],[1.,0.]], 1
    monkeypatch.setattr(knowledge,"vectorize",embed)
    for domain in ["review","device"]:
        res = knowledge.retrieve(files("# A\nx\n# B\ny"), "connection lost", dense=True, domain=domain)
        assert res["hits"][0]["id"]=="design/B/1" and res["hits"][0]["cosine"]==1.
        assert res["cached"]==1 and res["dimension"]==2
    assert "code review" in queries[0] and "equipment" in queries[1]
    assert all(query.endswith("Query: connection lost") for query in queries)


def test_empty_and_invalid_inputs():
    assert knowledge.retrieve({}, "无资料",dense=True)["hits"]==[]
    assert knowledge.retrieve(files("# A\n无关"),"E-404")["hits"]==[]
    with pytest.raises(ValueError,match="domain"):
        knowledge.retrieve({}, "query",domain="other")


def test_frozen_offline_ablation():
    report = evaluate()
    assert json.loads(json.dumps(report))==report
    assert report["baseline"]==dict(count=22,top1=0.5909,mrr=0.6818,recall_at_3=0.7727)
    assert report["optimized"]==dict(count=22,top1=0.8182,mrr=0.8182,recall_at_3=0.8182)
    assert report["groups"]["legacy"]["baseline"]==report["groups"]["legacy"]["optimized"]
    assert sum(c["optimized"]==0 for c in report["cases"])==4
    assert any(c["baseline"]==0 and c["optimized"]==1 for c in report["cases"])
