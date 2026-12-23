"""Local event reader for private diagnostics, independent of fixtures."""
import csv
from datetime import datetime, timedelta
from io import StringIO
import json
import re

from local_ai.files import read

LOG = re.compile(r"^\[?(\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d(?:\.\d{1,6})?)\]?\s+"
                 r"\[([^\]]+)\]\s+\[([^\]]+)\]\s+(.*)$")
HEADERS = {"时间":"time", "设备号":"device", "事件":"event", "内容":"text", "帧号":"frame",
           "配置项":"key", "配置值":"value"}


def stamp(value, source):
    try:
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d(?:\.\d{1,6})?", value):
            raise ValueError
        return datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{source} 请用本地时间 YYYY-MM-DD HH:MM:SS，可带小数秒。") from exc


def request(root):
    data = json.loads(read(root/"query.json", 16000))
    if not isinstance(data, dict):
        raise ValueError("query.json 需要一个 JSON 对象。")
    extra = set(data) - {"device", "at", "minutes", "question", "frame", "columns"}
    if extra:
        raise ValueError(f"query.json 未知参数：{sorted(extra)}")
    stamp(data.get("at"), "query.json 的 at")
    for key in ("device", "question"):
        if not isinstance(data.get(key), str) or not data[key].strip() or len(data[key]) > 500:
            raise ValueError(f"query.json 请填写 {key}，不超过 500 字。")
    minutes = data.setdefault("minutes", 5)
    if type(minutes) is not int or not 1 <= minutes <= 1440:
        raise ValueError("minutes 需要 1 到 1440 之间的整数。")
    if not isinstance(data.get("frame", ""), (str, int)):
        raise ValueError("frame 需要帧号或空字符串。")
    data["frame"] = str(data.get("frame", "")).strip()
    columns = data.get("columns", {})
    if not isinstance(columns, dict) or any(k not in {"time","device","frame","event","text"}
                                           or not isinstance(v, str) or not v for k,v in columns.items()):
        raise ValueError("columns 里按标准字段名填写原 CSV 表头，例如 device 对应相机编号。")
    return data


def table(path, required, columns=None):
    names = {**HEADERS, **{value:key for key,value in (columns or {}).items()}}
    reader = csv.reader(StringIO(read(path)), strict=True)
    headers = [names.get(k.strip(), k.strip()) for k in next(reader, [])]
    missing = set(required.split()) - set(headers)
    if missing or len(set(headers)) != len(headers):
        raise ValueError(f"{path.name} 缺少 {sorted(missing)} 或表头重复，实际读到 {headers}。")
    for values in reader:
        if not values:
            continue
        label = f"{path.name}:{reader.line_num}"
        if len(values) != len(headers):
            raise ValueError(f"{label} 列数与表头不一致，带逗号的内容需要双引号。")
        row = dict(zip(headers, (v.strip() for v in values)))
        if any(not row[k] for k in required.split()):
            raise ValueError(f"{label} 有空的必填字段。")
        yield label, row


def log_rows(path, columns):
    if path.suffix == ".csv":
        yield from table(path, "time device event text", columns)
        return
    for i, line in enumerate(read(path).splitlines(), 1):
        if not line.strip():
            continue
        match = LOG.fullmatch(line)
        label = f"{path.name}:{i}"
        if not match:
            raise ValueError(f"{label} 格式不符。应为 时间 [设备号] [事件] 内容，或使用 logs.csv。")
        t, device, event, text = match.groups()
        yield label, dict(time=t, device=device, event=event, text=text)


def logs(root, q):
    candidates = [root/n for n in ("runtime.txt", "runtime.log", "logs.csv") if (root/n).exists()]
    if len(candidates) != 1:
        raise ValueError("设备目录中需要且只能有一份日志：runtime.txt、runtime.log 或 logs.csv。")
    end = stamp(q["at"], "at")
    start = end - timedelta(minutes=q["minutes"])
    kept = []
    counts = dict(total=0, other_device=0, outside_window=0, other_frame=0)
    for label, row in log_rows(candidates[0], q.get("columns")):
        counts["total"] += 1
        time = stamp(row["time"], label)
        match = re.search(r"(?i)(?:\bframe(?:id)?|帧号)\s*[:=：]\s*([\w.-]+)", row["text"])
        frame = row.get("frame") or (match[1] if match else "")
        if row["device"] != q["device"]:
            counts["other_device"] += 1
        elif not start <= time <= end:
            counts["outside_window"] += 1
        elif q["frame"] and frame != q["frame"]:
            counts["other_frame"] += 1
        else:
            kept.append(dict(id=label, time=time.isoformat(sep=" "), frame=frame, event=row["event"],
                             text=row["text"][:500]))
    if len(kept) > 100:
        raise ValueError(f"命中 {len(kept)} 条，请缩小 minutes 或指定 frame，单次最多分析 100 条。")
    return sorted(kept, key=lambda r:r["time"]), counts


def config(path, device, at):
    latest = {}
    for label, row in table(path, "time device key value"):
        when = stamp(row["time"], label)
        if row["device"] != device or when > at:
            continue
        key = row["key"]
        if key in latest:
            previous = latest[key]
            if previous["time"] == when.isoformat(sep=" ") and previous["value"] != row["value"]:
                raise ValueError(f"{label} 同设备同一时刻配置 {key} 存在冲突。")
            if previous["time"] >= when.isoformat(sep=" "):
                continue
        latest[key] = dict(id=label, time=when.isoformat(sep=" "), key=key, value=row["value"][:300])
    return list(latest.values())


def history(path, device, events, start):
    rows = []
    for label, row in table(path, "time device event text"):
        when = stamp(row["time"], label)
        if row["device"] == device and row["event"] in events and when < start:
            rows.append(dict(id=label, time=when.isoformat(sep=" "), event=row["event"], text=row["text"][:400]))
    return sorted(rows, key=lambda r:r["time"], reverse=True)[:5]
