"""Trace a synthetic defect mismatch across SQL, a response and the UI."""
import argparse
import json
import sqlite3
from contextlib import closing

from aftercare.planner import PlanError, select, tool

SAMPLES = ("backend", "ui", "missing", "aligned")
ISSUE = "复检合格下料后回查 09:00 初检，缺陷疑似不对。先查哪一层？"
TOOLS = {
    "inspect_join": tool("inspect_join", "核对服务端查询范围和关联条件。接口返回了别次数据时优先。"),
    "inspect_paint": tool("inspect_paint", "核对界面刷新顺序。接口返回正确时优先。"),
}
RULE = "比较目标检测与接口返回的任务号。不同优先查服务端关联，相同优先查界面刷新。只查证据。"


def seed(db):
    # Different runs of one physical part have independent work and task numbers.
    db.executescript("""
        CREATE TABLE work(sn TEXT, stamp TEXT, task TEXT, part TEXT, drawing TEXT, status TEXT,
                          PRIMARY KEY(task,part,drawing));
        CREATE TABLE defect(id TEXT PRIMARY KEY, task TEXT, part TEXT, drawing TEXT);
        CREATE INDEX work_history ON work(sn,stamp);
        CREATE INDEX defect_scope ON defect(task,part,drawing);
        INSERT INTO work VALUES
        ('S7','09:00','T1','P1','A','NG'), ('S7','09:05','T2','P2','A','OK'),
        ('S8','09:00','T1','P8','A','NG');
        INSERT INTO defect VALUES
        ('D1','T1','P1','A'), ('D8','T1','P8','A');
    """)
    db.execute("PRAGMA query_only = ON")


def history(db, sn):
    return db.execute("SELECT stamp,task,part,drawing,status FROM work WHERE sn=? ORDER BY stamp,task",
                      (sn,)).fetchall()


def defects(db, row):
    return [r[0] for r in db.execute(
        "SELECT id FROM defect WHERE task=? AND part=? AND drawing=? ORDER BY id", row[1:4])]


def investigate(case, mode="offline", *, raw=False):
    if case not in SAMPLES or mode not in ("offline", "ollama"):
        raise ValueError("Unsupported case or mode")
    with closing(sqlite3.connect(":memory:")) as db:
        seed(db)
        rows = history(db, "S7")
        target = next(r for r in rows if r[0] == "09:00")
        # Deliberate regression: selecting latest by SN on a historical detail page.
        returned = rows[-1] if case == "backend" else target
        shown = [("V2", returned[1], 8, 8)]
        if case == "ui":
            shown.append(("V3", "T2", 7, 8))
        if case == "missing":
            shown = []
        wrong = target[1:4] != returned[1:4]
        obs = {"目标任务号": target[1], "接口返回任务号": returned[1]}
        if not raw:
            status = "错误" if wrong else "正确"
            obs = f"接口返回{status}，目标是 {target[1]}，实际返回 {returned[1]}。"
        prompt = json.dumps({"问题": ISSUE, "观察": obs}, ensure_ascii=False)
        preferred = "inspect_join" if wrong else "inspect_paint"
        first, _ = select([{"role": "user", "content": prompt}], TOOLS, (preferred, {}),
                          mode, system=RULE)
        if first not in TOOLS:
            raise PlanError
        reads = [["history", [r[1] for r in rows]], ["target", defects(db, target)],
                 ["api", [returned[1]]]]
        # Never infer a cause from the model label. Check the actual trace.
        for action in [first] + [a for a in TOOLS if a != first]:
            if action == "inspect_join":
                reads.append([action, [returned[1], *defects(db, returned)]])
                if wrong:
                    code = "wrong_response"
                    break
            else:
                reads.append([action, [v[0] for v in shown]])
                if not wrong and shown:
                    code = "stale_ui" if shown[-1][2] < shown[-1][3] else "aligned"
                    break
        else:
            code = "insufficient"
        return {"result": code, "first": first, "reads": reads, "observation": obs,
                "target_defects": defects(db, target), "response_defects": defects(db, returned),
                "render_trace": shown if any(a == "inspect_paint" for a, _ in reads) else None}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("case", choices=SAMPLES)
    cli.add_argument("--mode", choices=["offline", "ollama"], default="offline")
    cli.add_argument("--raw", action="store_true", help="Only show the two IDs to the planner")
    args = cli.parse_args()
    try:
        print(json.dumps(investigate(args.case, args.mode, raw=args.raw), ensure_ascii=False, indent=2))
    except PlanError:
        cli.error("本地模型未返回有效动作。未调用云端服务。")
