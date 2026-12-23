"""Run bounded, synthetic local-model checks and export redacted decisions."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from aftercare.flow import chat
from aftercare.planner import PlanError
from aftercare.store import Store
from dev_assistant.__main__ import CASES, triage
from dev_assistant.incident import investigate
from .trace import capture


def diagnosis(serial, hour):
    with TemporaryDirectory() as folder:
        data = chat(Store(Path(folder) / "test.db"), "ollama",
                    f"主动诊断 {serial} {hour}点 黑屏")["diagnosis"]
    return {"result": data["stop"], "reads": [
        [s["tool"], [r["id"] for r in s["rows"]]] for s in data["steps"]]}


def dev(case):
    data = triage(CASES[case], "ollama")
    return {"result": data["code"], "reads": [
        [k, [row["id"] for row in rows]] for k, rows in data["observations"].items()]}


def cases():
    for hour, stop, refs in [(10, "complete", ["L10", "C10", "G2-04"]),
                             (14, "complete", ["L14", "H14", "G2-02"]),
                             (16, "conflict", ["L16", "C16"]),
                             (23, "no_logs", [])]:
        yield f"camera-{hour}", lambda h=hour: diagnosis("CAM-1001", h), stop, refs
    for case, code, refs in [("late", "stale", ["Q1", "V2"]),
                             ("aligned", "aligned", ["Q2", "V1"]),
                             ("camera", "frame_mismatch", ["F10", "F11"]),
                             ("missing", "missing", [])]:
        yield "qt-" + case, lambda k=case: dev(k), code, refs
    for case, code, refs in [("backend", "wrong_response", ["D1", "T2"]),
                             ("ui", "stale_ui", ["V3"]),
                             ("aligned", "aligned", ["V2"]),
                             ("missing", "insufficient", [])]:
        yield "sn-" + case, lambda k=case: investigate(k, "ollama"), code, refs


def run(name, fn, expected, refs):
    start = monotonic()
    with capture() as calls:
        try:
            result = fn()
        except PlanError as e:
            result = {"result": "invalid", "error": type(e.__cause__).__name__, "reads": []}
    found = {ref for _, rows in result["reads"] for ref in rows}
    valid = (result["result"] == expected and set(refs) <= found and
             (len(calls) == 0 if expected == "no_logs" else bool(calls)) and
             all(c["action"] in c["menu"] for c in calls))
    if name in {"qt-late", "qt-aligned"}:
        valid = (valid and len(calls) == 1 and
                 {action for action, _ in result["reads"]} == {"queries", "paints"})
    if name.startswith("sn-"):
        valid = (valid and result.get("target_defects") == ["D1"] and
                 result.get("response_defects") == ([] if name == "sn-backend" else ["D1"]) and
                 result.get("first") == ("inspect_join" if name == "sn-backend" else "inspect_paint"))
    return dict(case=name, passed=valid, expected=expected, required=refs,
                ms=round((monotonic() - start) * 1000), calls=calls, **result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--case", action="append", choices=[c[0] for c in cases()])
    args = parser.parse_args()
    results = []
    for spec in cases():
        if args.case and spec[0] not in args.case:
            continue
        row = run(*spec)
        results.append(row)
        print(row["case"], row["passed"], row["result"], row["ms"], row["reads"],
              "Qwen:", [c["action"] for c in row["calls"]], flush=True)
        if args.output:
            args.output.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", "utf8")
    raise SystemExit(0 if all(row["passed"] for row in results) else 1)


if __name__ == "__main__":
    main()
