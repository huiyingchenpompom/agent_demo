"""Offline regression oracle. Does not score the quality of a language model."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from aftercare.flow import chat
from aftercare.store import Store


def run(store):
    cases = Path(__file__).with_name("eval").joinpath("diagnosis.jsonl")
    for line in cases.read_text("utf8").splitlines():
        case = json.loads(line)
        result = chat(store, "offline", case["q"])
        detail = result["diagnosis"]
        actual = dict(steps=" ".join(s["tool"] for s in detail["steps"]), stop=detail["stop"],
                      ids=" ".join(row["id"] for row in result["evidence"]))
        errors = {k: (case[k], v) for k, v in actual.items() if case[k] != v}
        yield case["q"], actual["stop"], errors


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        rows = list(run(Store(Path(folder) / "trial.db")))
    for query, stop, errors in rows:
        print("FAIL" if errors else "PASS", query, stop, errors or "")
    ok = sum(not r[2] for r in rows)
    print(f"offline exact paths + stops + citations: {ok}/{len(rows)}")
    raise SystemExit(0 if rows and ok == len(rows) else 1)
