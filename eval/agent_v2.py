"""Replay a synthetic incident with explicit acceptance checks, never with personal inputs."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from aftercare.diagnosis.local import diagnose
from dev_assistant.review.flow import run
from dev_assistant.review.report import save
from local_ai import input_report
from local_ai.reading import examine
from local_ai.trace import capture
from .retrieval_v2 import evaluate

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "examples/line7"


def trial(out, live=False):
    out = Path(out)
    out.mkdir(exist_ok=False, parents=True)
    mode = "ollama" if live else "offline"
    checks, evidence = {}, {"mode":mode, "checks":{}}
    def record(name, ok):
        checks[name] = bool(ok)
        evidence["checks"] = checks
        (out/"checks.json").write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding="utf8")
        print("PASS" if ok else "FAIL", name, flush=True)

    evidence["retrieval"] = evaluate()
    target = DATA/"noisy"
    with TemporaryDirectory() as temp:
        root = Path(temp)
        args = dict(memory_path=root/"cases.sqlite", case_id="synthetic-714", cache=root/"vectors.sqlite")
        first = diagnose(target,mode,dense=live,**args)
        input_report.save(first,out/"first")
        timeline = first["observations"]["read_logs"]
        evidence["old_first_six"] = [r["id"] for r in timeline[:6]]
        evidence["new_six"] = first["selection"]["selected"]
        record("scope_10",len(timeline)==10 and all(r["frame"]=="714" for r in timeline))
        record("failure_retained","runtime.txt:9" not in evidence["old_first_six"]
               and "runtime.txt:9" in evidence["new_six"] and len(evidence["new_six"])==6)
        record("no_future_or_peer",all(r["id"] not in {"runtime.txt:11","runtime.txt:12","runtime.txt:13"}
                                         for r in timeline))
        record("exact_code_top1",first["observations"]["search_manual"][0]["id"]=="manual.md/DOC-B/1")
        record("early_stop",first["workflow"]["stop"]=="direct_match"
               and first["workflow"]["used"]==2 and "search_history" not in first["observations"])
        if live:
            record("embedding",first["retrieval"].get("dimension")==1024 and "cosine" in first["retrieval"]["method"])
            record("planner",any(s["origin"]=="ollama" for s in first["steps"])
                   and not any(s["origin"]=="fallback" for s in first["steps"]))
            opinion = first["opinion"] or {}
            record("cited_failure",opinion.get("source")=="runtime.txt:9" and
                   "ENOSPC" not in opinion.get("observation","") and
                   any(word in opinion.get("observation","") for word in ("权限","拒绝","EACCES")))
            # One variable changes: the system prompt. Identical evidence and source enum.
            with capture() as trace:
                general = examine(first["query"]["question"],first["model_input"],
                                  sources=first["selection"]["eligible_sources"])
            evidence["prompt_pair"] = dict(general=general,diagnostic=opinion,
                                            general_trace=trace,diagnostic_trace=first["trace"][-1:])
            record("prompt_pair_ran",bool(general and opinion and trace))
            again = diagnose(target,dense=True,cache=args["cache"])
            record("vector_cache",again["retrieval"].get("cached",0)>=4)
        later = root/"later"
        shutil.copytree(target,later)
        for label, sec, expected in (("second",25,"write_ok"), ("third",35,"write_failed")):
            query = {**first["query"],"at":f"2026-06-08 10:00:{sec}"}
            (later/"query.json").write_text(json.dumps(query),encoding="utf8")
            turn = diagnose(later,**args)
            input_report.save(turn,out/label)
            record(label+"_state",turn["workflow"]["outcome"]==expected)
            if label=="second":
                record("memory_followup",turn["workflow"]["stop"]=="verify_readback"
                       and turn["workflow"]["used"]==0 and turn["memory"]["revision"]==2)
            else:
                record("reopened",turn["workflow"]["used"]==2 and turn["memory"]["revision"]==3
                       and "runtime.txt:13" in " ".join(turn["facts"]))
        # Test handoff using only filtered current logs, adding the synthetic engineering rules.
        ctx = out/"first/review_context"
        for name in ("standard.md","design.md","history.md","calls.mmd"):
            shutil.copyfile(DATA/"review/context"/name,ctx/name)
        result = run(before=DATA/"review/before", after=DATA/"review/after", context=ctx,
                     mode=mode, dense=live)
        save(result,out/"review")
        record("static_only",result["tests"]["verdict"]=="external_static_only")
        record("log_handoff",any(row["id"]=="runtime.txt:9" for row in result["evidence"]["logs"]))
        if live:
            record("review_context","runtime.txt:9" in result["log_selection"]["model_input_ids"])
            record("review_dense",result["evidence"]["history"].get("dimension")==1024)
            record("review_llm",result["review"].get("status")=="ok" and
                   "markAvailable" in result["review"].get("reason","") and
                   result["review"].get("risk")=="regression")
    print(f"{sum(checks.values())}/{len(checks)} checks passed. {out.resolve()}")
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path)
    parser.add_argument("--live",action="store_true",help="Use local Ollama; failures do not count as offline passes.")
    args = parser.parse_args()
    out = args.out or ROOT/".local"/"acceptance"/datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    if not all(trial(out,args.live).values()):
        raise SystemExit(1)


if __name__=="__main__":
    main()
