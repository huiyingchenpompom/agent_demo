"""Read-only data sources. All timestamps refer to one synthetic day."""
import json
from pathlib import Path

from ..retrieval import search
from .pixels import inspect

DATA = json.loads(Path(__file__).with_name("fixtures.json").read_text("utf8"))

# A log event is a clue for retrieval, never a confirmed root cause.
TOPICS = {
    "TRIGGER_GAP": "外部触发无响应",
    "RX_TIMEOUT": "掉帧与传输丢包",
    "FRAME_OK": "黑屏与无图",
    "LINK_DOWN": "不识别与设备离线",
}


def read_snapshot(table, serial, hour):
    return [{"id": r["id"], "text": r["text"],
             **{k: r[k] for k in ("event", "mode", "frame") if k in r}}
            for r in DATA[table] if (r["serial"], r["hour"]) == (serial, hour)]


def search_history(asset, event):
    return [{"id": r["id"], "text": r["text"]} for r in DATA["history"]
            if (r["model"], r["version"], r["event"]) ==
               (asset["model"], asset["version"], event)][:2]


def observe(s, action):
    asset, hour = s["asset"], s["hour"]
    query = ""
    if action in ("read_logs", "read_config"):
        table = "logs" if action == "read_logs" else "configs"
        rows = read_snapshot(table, asset["serial"], hour)
    elif action == "read_frame_stats":
        logs = next(step["rows"] for step in s["steps"] if step["tool"] == "read_logs")
        rows = inspect(asset["serial"], hour, logs[0]["frame"])
    elif action == "search_history":
        rows = search_history(asset, s["event"])
    elif action in ("search_manual", "refine_manual"):
        query = " ".join(s["question"].split()) if action == "search_manual" else TOPICS[s["event"]]
        rows = search(asset["model"], asset["version"], query)
    else:
        raise ValueError("Unknown diagnostic action")
    return {"tool": action, "query": query, "rows": rows}
