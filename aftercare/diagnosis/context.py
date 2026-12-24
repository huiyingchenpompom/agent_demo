"""Select current observations independently of model output or document ranking."""
import json
import re

# Order matters. Prefer an actual failure over a later symptom or a progress update.
ALARM = re.compile(r"FAIL|ERROR|FAULT|DENIED|TIMEOUT|缺纸|异常|失败|报警|拒绝", re.I)
CODE = re.compile(r"\b(?:E[A-Z]{3,15}|[A-Z]{1,6}\d{2,8})\b")


def status(rows, frame):
    if not rows:
        return "no_logs"
    if not frame:
        return "unscoped"
    writes = [r for r in rows if r["event"] in {"WRITE_FAIL","WRITE_OK"}]
    if not writes:
        return "unclassified"
    last = writes[-1]
    if len({r["event"] for r in writes if r["time"] == last["time"]}) > 1:
        return "ambiguous_write"
    return "write_failed" if last["event"] == "WRITE_FAIL" else "write_ok"


def choose_logs(rows, limit=6):
    """Cover distinct events first, prefer their latest instance, then restore chronology."""
    def priority(r):
        if r["event"] == "WRITE_FAIL":
            return 0
        if r["event"] in {"WRITE_OK", "READ_FAIL", "READY"}:
            return 1
        if ALARM.search(r["event"]+" "+r["text"]):
            return 2
        if r["event"] == "FRAME_OK":
            return 3
        return 4

    ordered = sorted(reversed(rows), key=priority)
    first, rest, events = [], [], set()
    for r in ordered:
        (rest if r["event"] in events else first).append(r)
        events.add(r["event"])
    chosen = {r["id"] for r in (first+rest)[:limit]}
    return [r for r in rows if r["id"] in chosen]


def pack(rows, observations, question):
    """The character cap is separate from the model's token limit."""
    selected = choose_logs(rows)
    packet, skipped = [], []
    def add(row):
        if len(json.dumps(dict(question=question,evidence=[*packet,row]), ensure_ascii=False)) > 2900:
            skipped.append(row["id"])
        else:
            packet.append(row)

    for r in selected:
        # Preserve a late error code even when a long diagnostic prefix is present.
        text = r["text"]
        found = CODE.search(text)
        start = max(0, found.start()-48) if found else 0
        add(dict(id=r["id"], time=r["time"], frame=r["frame"][:32], event=r["event"][:64],
                 text=("…" if start else "") + text[start:start+128]))
    # Give each optional source a turn before considering any second result.
    for index in range(2):
        for name in ("search_manual", "read_config", "search_history"):
            hits = observations.get(name, [])
            if index < len(hits):
                item = hits[index]
                add({k:v[:140] if isinstance(v,str) and k != "id" else v for k,v in item.items()
                     if k in {"id","text","time","key","value","event"}})
    return packet, skipped


def current_ids(packet, rows):
    present = {r["id"] for r in rows}
    return [r["id"] for r in packet if r["id"] in present]


def validate(opinion, packet, rows, current):
    """A real ID is necessary, but an absent or conflicting error code remains unsafe."""
    source = opinion["source"]
    if source not in current_ids(packet, rows):
        raise ValueError("未引用本次模型可见的日志")
    cited = next(r for r in packet if r["id"] == source)
    if current in {"write_failed", "write_ok"}:
        latest = next(r for r in reversed(rows) if r["event"] in {"WRITE_FAIL","WRITE_OK"})
        if source != latest["id"]:
            raise ValueError("未引用最后一次写入结果")
    codes = set(CODE.findall(opinion["observation"]))
    expected = set(CODE.findall(cited["text"]))
    if expected and not expected.issubset(codes):
        raise ValueError("缺少引用中的错误码或标识符")
    if codes - set(CODE.findall(cited["event"]+" "+cited["text"])):
        raise ValueError("引用行无法支持该错误码")
    return opinion
