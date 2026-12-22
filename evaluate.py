"""Run python evaluate.py --errors to inspect every miss or unsafe match."""
import argparse
from collections import Counter
import json
from pathlib import Path

from aftercare.retrieval import _rank

INPUT = Path(__file__).parent / "eval" / "cases.jsonl"


def run(cases: list[dict], **options) -> tuple[Counter, list[tuple]]:
    totals = Counter()
    errors = []
    for number, case in enumerate(cases, 1):
        m, v, q, expected = (case[key] for key in ("model", "version", "query", "expected"))
        hits = _rank(m, v, q, **options)
        ids = [h["id"] for h in hits]
        first = ids[0] if ids else None
        if expected is None:
            totals["negatives"] += 1
            totals["rejected"] += not hits
        else:
            totals["positives"] += 1
            totals["hit1"] += first == expected
            totals["hit3"] += expected in ids
        if hits:
            totals["wrong_scope"] += (m, v) != (hits[0]["model"], hits[0]["version"])
        if first != expected:
            errors.append((number, q, expected, ids))
    return totals, errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--errors", action="store_true")
    args = parser.parse_args()
    cases = [json.loads(line) for line in INPUT.read_text(encoding="utf-8").splitlines()]
    for name, options in [
        ("no_scope", {"scoped": False}),
        ("no_expansion", {"expand": False}),
        ("full", {}),
    ]:
        counts, errors = run(cases, **options)
        p, n = counts["positives"], counts["negatives"]
        print(f"{name:14} Hit@1={counts['hit1']}/{p} Hit@3={counts['hit3']}/{p} "
              f"Rejected={counts['rejected']}/{n} WrongScope@1={counts['wrong_scope']} "
              f"Correct={len(cases)-len(errors)}/{len(cases)}")
        if args.errors:
            for number, query, expected, ids in errors:
                print(f"  #{number} {query!r} expected={expected} hits={ids}")
