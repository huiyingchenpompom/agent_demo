"""A bounded, evidence-driven C++ change review."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from typing import TypedDict
import httpx
from langgraph.graph import StateGraph, START, END
from aftercare.planner import PlanError
from local_ai.trace import capture
from . import knowledge, model, analysis, repository, runner


class State(TypedDict, total=False):
    snap: dict
    graph: dict
    evidence: dict
    steps: list
    warnings: list
    action: str
    review: dict
    tests: dict
    source: str


def short(state):
    evidence = dict(state["evidence"])
    if "history" in evidence:
        evidence["history"] = [{k:hit[k] for k in ("id","text")} for hit in evidence["history"]["hits"]]
        for hit in evidence["history"]:
            hit["text"] = hit["text"][:220]
    if "logs" in evidence:
        evidence["logs"] = evidence["logs"][:3]
    if "design" in evidence:
        evidence["design"] = {k:v[:5] for k,v in evidence["design"].items()}
    graph = state["graph"]
    return dict(diff=state["snap"]["diff"][:1700], paths=[p[:4] for p in graph["paths"][:3]],
                errors=graph["errors"][:2], evidence=evidence)


def reconcile(review, tests):
    verdict = tests["verdict"]
    if verdict=="regression":
        action = "investigate_regression"
    elif verdict in {"fixed_cases","tested_cases_pass"}:
        action = "review_passed_cases"
    else:
        action = "manual_review"
    expected = {"regression":"regression","fixed_cases":"no_clear_regression"}.get(verdict)
    discrepancy = bool(expected and review.get("status")=="ok" and review.get("risk")!=expected)
    return dict(action="manual_review" if discrepancy else action,discrepancy=discrepancy)


def run(*, repo=None, base="HEAD^", head="HEAD", scenario="regression", mode="offline",
        dense=False, cache=":memory:", include=(), defines=()):
    if mode not in {"ollama","offline"} or scenario not in {"regression","fixed"}:
        raise ValueError("Invalid review options")
    start = monotonic()
    demo = repo is None
    with TemporaryDirectory(prefix="review-") as temp, capture() as trace:
        root = Path(temp)

        def collect(s):
            path = repository.fixture(root,scenario) if demo else Path(repo).resolve(strict=True)
            snap = repository.compare(path,base,head,root)
            graph = analysis.analyze(root,snap,include,defines)
            warnings = list(graph["errors"])
            if len(snap["diff"]) > 1700:
                warnings.append("模型只读取 diff 前 1700 个字符，请人工检查完整补丁。")
            if len(graph["paths"]) > 3 or any(len(p)>4 for p in graph["paths"]):
                warnings.append("模型只读取前 3 条路径的前 4 个节点，完整结果见 JSON。")
            return dict(snap=snap,graph=graph,warnings=warnings)

        def plan(s):
            menu = [n for n in model.TOOLS if n not in s["evidence"]]
            warnings = s["warnings"]
            origin = "forced" if len(menu)==1 else mode
            try:
                name = menu[0] if len(menu)==1 else model.choose(menu,short(s),mode)
                if name not in menu:
                    raise PlanError
            except PlanError:
                name,origin = menu[0],"fallback"
                warnings = [*warnings,"规划输出无效或超时，按固定顺序继续只读取证。"]
            step = dict(menu=menu,action=name,origin=origin)
            return dict(action=name,steps=[*s["steps"],step],warnings=warnings)

        def observe(s):
            name,graph,files = s["action"],s["graph"],s["snap"]["new"]
            warnings = s["warnings"]
            if name=="logs":
                data = analysis.match_logs(files.get("review_context/events.jsonl",""),graph["symbols"])
            elif name=="design":
                data = analysis.design_check(files.get("review_context/calls.mmd",""),graph["edges"])
            elif name=="history":
                diff = s["snap"]["diff"]
                query = " ".join(graph["symbols"][:15]) + " " + diff[:650]
                try:
                    data = knowledge.retrieve(files,query,dense,cache)
                except (httpx.HTTPError,StopIteration,KeyError,TypeError,ValueError) as exc:
                    if not dense:
                        raise
                    warnings = [*warnings,f"向量链路不可用，降级关键词检索 ({type(exc).__name__})。"]
                    data = knowledge.retrieve(files,query)
            else:
                raise ValueError("Unknown action")
            return dict(evidence={**s["evidence"],name:data},warnings=warnings)

        def evaluate(s):
            if mode=="offline":
                return dict(review=dict(status="disabled"))
            packet = short(s)
            ev = packet["evidence"]
            allowed = ["diff",*[h["id"] for h in ev["history"]],
                       *[r["id"] for r in ev["logs"] if isinstance(r.get("id"),str)]]
            try:
                decision = model.assess(packet,allowed,demo)
                return dict(review=dict(status="ok",**decision))
            except (httpx.HTTPError,ValueError,KeyError,TypeError,IndexError) as exc:
                return dict(review=dict(status="unavailable"),
                            warnings=[*s["warnings"],f"模型评审未通过校验 ({type(exc).__name__})。"])

        def verify(s):
            if not demo:
                return dict(tests=dict(verdict="external_static_only",cases=[],runs={}),source="")
            tests,source = runner.verify(root,s["evidence"]["logs"],s["review"].get("case"))
            return dict(tests=tests,source=source)

        flow = StateGraph(State)
        for name,fn in (("collect",collect),("plan",plan),("observe",observe),
                        ("evaluate",evaluate),("verify",verify)):
            flow.add_node(name,fn)
        flow.add_edge(START,"collect")
        flow.add_edge("collect","plan")
        flow.add_edge("plan","observe")
        flow.add_conditional_edges("observe",lambda s: "evaluate" if len(s["evidence"])==len(model.TOOLS)
                                   else "plan",["evaluate","plan"])
        flow.add_edge("evaluate","verify")
        flow.add_edge("verify",END)
        s = flow.compile().invoke(dict(evidence={},steps=[]),config={"recursion_limit":14})
        snap = s.pop("snap")
        s.pop("action")
        s.update({k:snap[k] for k in ("base","head","changed","diff")})
        return dict(**s, check=reconcile(s["review"],s["tests"]),
                    scenario=scenario if demo else "external", mode=mode, trace=trace,
                    ms=round(1000*(monotonic()-start)))
