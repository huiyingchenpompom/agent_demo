"""Opt-in recording of tool selections. Do not log prompts, credentials or model reasoning."""
from contextlib import contextmanager
from contextvars import ContextVar
from time import monotonic

_sink = ContextVar("local_tool_calls", default=None)


@contextmanager
def capture():
    records = []
    token = _sink.set(records)
    try:
        yield records
    finally:
        _sink.reset(token)


@contextmanager
def record(model, tools):
    entry = {"model": model, "menu": list(tools), "action": None}
    start = monotonic()
    try:
        yield entry
    finally:
        sink = _sink.get()
        if sink is not None:
            entry["ms"] = round((monotonic() - start) * 1000)
            sink.append(entry)
