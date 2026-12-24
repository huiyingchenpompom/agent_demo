"""Choose a bounded, auditable set of log excerpts before building a review prompt."""
from collections import Counter
from datetime import datetime
import re

MODEL_LIMIT = 3
REPORT_LIMIT = 10
# These labels are evidence selection hints, not findings about root cause.
ERROR = re.compile(r"(?<![A-Za-z0-9])(?:fail(?:ed|ure)?|fatal|error|exception|timeout|"
                   r"ENOSPC|EACCES|EIO|ETIMEDOUT|ENOENT|crash|assert)(?![A-Za-z0-9])"
                   r"|失败|错误|故障|超时|异常|崩溃|空间不足", re.I)
WARN = re.compile(r"(?<![A-Za-z0-9])(?:warn(?:ing)?|retry|dropped)(?![A-Za-z0-9])|警告|重试|丢帧", re.I)
TIMESTAMP = re.compile(r"\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)?")


def excerpt(message):
    """Leave room for a signal even when a long structured prefix comes first."""
    if len(message) <= 260:
        return message
    hit = ERROR.search(message) or WARN.search(message)
    start = max(0, hit.start() - 112) if hit and hit.end() > 259 else 0
    return ("…" if start else "") + message[start:start+258] + ("…" if start+258 < len(message) else "")


def _severity(row):
    if row.get("conflict"):
        return 3, "已绘制的工件或代次不一致"
    text = " ".join(row.get(key, "") for key in ("level", "event", "text"))
    for weight, tag, pattern in ((2, "异常", ERROR), (1, "警告", WARN)):
        hit = pattern.search(text)
        if hit:
            return weight, f"{tag}关键词 {hit[0]}"
    return 0, "关联函数的背景记录"


def _time(row):
    match = TIMESTAMP.search(row.get("time") or row.get("text", ""))
    if match:
        try:
            return datetime.fromisoformat(match[0].replace("Z", "+00:00"))
        except ValueError:
            pass
    return None


def _template(row):
    text = TIMESTAMP.sub("", row.get("text", "")).lower()
    return (row.get("symbol"), row.get("event"), re.sub(r"\d+", "#", text))


def select_logs(hits):
    """Rank the full set before truncation, then replay each subset in event order."""
    counts = Counter(row["id"] for row in hits)
    for i, row in enumerate(hits, 1):
        line = row.pop("_input_line", i)
        # A citation must identify exactly one row and cannot shadow other evidence.
        rid = row["id"]
        if counts[rid] > 1 or rid == "diff" or rid.startswith(("design/", "history/", "standard/", "log-row/")):
            row["id"] = f"log-row/{line}"
    stamps = [_time(row) for row in hits]
    timed = bool(hits) and all(stamps) and len({t.tzinfo is None for t in stamps}) == 1
    order = sorted(range(len(hits)), key=stamps.__getitem__) if timed else range(len(hits))
    ranked, seen = [], set()
    for pos, index in enumerate(order):
        row = hits[index]
        weight, reason = _severity(row)
        key = (weight, _template(row))
        repeated = key in seen
        seen.add(key)
        ranked.append((repeated, -weight, pos, row, reason))
    best = sorted(ranked)[:REPORT_LIMIT]
    chosen = sorted(best[:MODEL_LIMIT], key=lambda item:item[2])
    report = sorted(best, key=lambda item:item[2])
    selected = [item[3]["id"] for item in chosen]
    return [item[3] for item in report], dict(
        matched=len(hits), selected_ids=selected, model_input_ids=[],
        model_limit=MODEL_LIMIT, report_limit=REPORT_LIMIT,
        model_omitted=len(hits)-len(chosen), report_omitted=len(hits)-len(report),
        ordering="time" if timed else "source",
        reasons={row["id"]:reason + ("（同类补充）" if duplicate else "")
                 for duplicate, _, _, row, reason in chosen})
