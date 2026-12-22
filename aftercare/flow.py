"""One graph invocation per user message. Device and draft state live in SQLite."""
import json
import re
import time
from typing import TypedDict
from uuid import uuid4

from langgraph.graph import END, START, StateGraph

from . import planner
from .catalog import lookup, warranty
from .diagnosis.engine import INTENT, investigate
from .retrieval import search

SERIAL = re.compile(r"(?<![a-z0-9])cam-[a-z0-9]+(?![a-z0-9])", re.I)


class State(TypedDict, total=False):
    prior: dict
    text: str
    mode: str
    asset: dict
    question: str
    memory: dict
    action: str
    messages: list
    hits: list
    answer: str
    evidence: list
    trace: list
    diagnosis: dict


def identify(s):
    # A new turn always invalidates an unconfirmed draft on successful save.
    old = s["prior"]
    ids = {x.upper() for x in SERIAL.findall(s["text"])}
    q = SERIAL.sub(" ", s["text"]).strip(" ，。？,?!！")
    if ids and re.fullmatch(r"(?:设备|相机)?(?:序列号|编号|SN)?(?:为|是)?[：:]?", q, re.I):
        q = ""
    if len(ids) > 1:
        return dict(memory={}, answer="检测到多个编号。请一次只提供一台相机及其故障。", trace=["ambiguous"])
    serial = next(iter(ids), old.get("serial"))
    if not serial:
        return dict(memory={"pending": q}, answer="请提供设备编号，例如 CAM-1001，以核对型号和固件。",
                    trace=["ask_serial"])
    asset = lookup(serial)
    if not asset:
        return dict(memory={}, answer="没有查到这台设备。请核对编号并重新描述问题。", trace=["unknown"])
    memory = {"serial": serial}
    if old.get("serial") == serial and old.get("issue"):
        memory["issue"] = old["issue"]
    if not q:
        q = old.get("pending", "")
    if not q:
        return dict(memory=memory, asset=asset, answer="设备已定位，请描述故障或提出保修问题。",
                    trace=["lookup", "ask_issue"])
    # Resolve only the two explicit choices offered for this device.
    if old.get("serial") == serial and old.get("ask_mode") and q in ("外部触发", "普通预览"):
        query = "外部触发无响应" if q == "外部触发" else "黑屏与无图"
        return dict(asset=asset, question=query, memory=memory, trace=["lookup", "confirmed_mode"])
    if re.search(r"(显示器|显示屏|电脑屏幕)(?:是|出现|一直)?黑屏", q):
        return dict(memory={"serial": serial}, asset=asset, trace=["lookup", "check_subject"],
                    answer="请先区分显示器和相机预览窗口。若其他窗口也无法显示，请联系显示设备支持。")
    return dict(asset=asset, question=q, memory=memory, trace=["lookup"])


def route(s):
    # Do not send serial numbers, session IDs or draft IDs to the planner.
    prompt = {"model": s["asset"]["model"], "firmware": s["asset"]["version"],
              "question": s["question"]}
    msgs = [{"role": "user", "content": json.dumps(prompt, ensure_ascii=False)}]
    name, _ = planner.select(msgs, planner.READ, (planner.offline(s["question"]), {}), s["mode"])
    return dict(action=name, messages=msgs, trace=s["trace"] + [name])


def retrieve(s):
    asset = s["asset"]
    q = s["question"]
    hits = search(asset["model"], asset["version"], q)
    issue = q
    if "confirmed_mode" in s["trace"]:
        issue = s["prior"]["issue"] + "（已确认：" + q + "）"
    return dict(hits=hits, memory={**s["memory"], "issue": issue})


def cite(s):
    hits = s["hits"]
    if "confirmed_mode" in s["trace"]:
        key = next((h["id"] for h in hits if h["title"] == s["question"]), None)
    else:
        key = planner.choose_evidence(s["messages"], hits, s["mode"]) if hits else None
    if key is None:
        return dict(answer="当前型号与固件下缺少可靠依据。请补充现场现象，或申请报修转人工。",
                    trace=s["trace"] + ["no_evidence"])
    doc = next(row for row in hits if row["id"] == key)
    # The model can cite a valid but too generic passage. Ask, don't silently
    # replace its diagnosis. Store the issue; re-read the manual on confirmation.
    if (doc["title"] == "黑屏与无图" and re.search("脉冲|触发", s["question"])
            and any(h["title"] == "外部触发无响应" for h in hits)):
        return dict(answer="两类现象都可能无图。请确认采集方式，回复「外部触发」或「普通预览」。",
                    memory={**s["memory"], "ask_mode": True},
                    trace=s["trace"] + ["check_mode"])
    return dict(answer=f"依据 [{key}] {doc['title']}。{doc['text']}",
                evidence=[doc], trace=s["trace"] + ["cite:" + key])


def handle(s):
    if s["action"] == "lookup_warranty":
        w = warranty(s["asset"]["serial"])
        return dict(answer=f"模拟台账截至 {w['as_of']} 显示{w['status']}，到期日为"
                           f"{w['until'] or '未知'}。具体维修范围需售后核实。")
    if s["action"] == "draft_ticket":
        q = s["question"]
        if re.search("不要|不用|取消|暂不|别报", q):
            return dict(answer="未提交工单。")
        issue = s["memory"].get("issue")
        if not issue:
            return dict(answer="请先描述具体故障，核对后再申请报修。")
        draft = dict(id=uuid4().hex, serial=s["asset"]["serial"],
                     issue=issue, expires=int(time.time()) + 600)
        return dict(memory={**s["memory"], "draft": draft},
                    answer=f"报修草稿已生成，设备 {draft['serial']}，故障为「{issue}」。"
                           "请在 10 分钟内核对并单独确认。继续对话会撤销这份草稿。")
    return dict(answer="请说明相机的具体故障，或咨询本机保修状态。")


def compile_flow():
    graph = StateGraph(State)
    for node in (identify, route, retrieve, cite, handle, investigate):
        graph.add_node(node.__name__, node)
    graph.add_edge(START, "identify")
    def after_id(s):
        if s.get("answer"):
            return END
        if "confirmed_mode" in s["trace"]:
            return "retrieve"
        return "investigate" if INTENT.search(s["question"]) else "route"

    graph.add_conditional_edges("identify", after_id, ["route", "retrieve", "investigate", END])
    graph.add_edge("investigate", END)
    graph.add_conditional_edges("route", lambda s: "retrieve" if s["action"] == "search_manual"
                                else "handle", ["retrieve", "handle"])
    graph.add_edge("retrieve", "cite")
    graph.add_edge("cite", END)
    graph.add_edge("handle", END)
    return graph.compile()


FLOW = compile_flow()


def chat(store, mode: str, message: str, session_id=None):
    sid, rev, prior = store.read(session_id)
    out = FLOW.invoke(dict(prior=prior, text=message, mode=mode))
    store.save(sid, rev, out["memory"])
    return {"session_id": sid, "mode": mode, "asset": out.get("asset"),
            "answer": out["answer"], "evidence": out.get("evidence", []),
            "draft": out["memory"].get("draft"), "trace": out["trace"],
            **({"diagnosis": out["diagnosis"]} if "diagnosis" in out else {})}
