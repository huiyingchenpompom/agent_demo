"""Walk through synthetic decisions with visible evidence. No chain-of-thought."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from aftercare.flow import chat
from aftercare.planner import PlanError
from aftercare.store import Store
from dev_assistant.__main__ import CASES, triage
from dev_assistant.incident import investigate
from local_ai.trace import capture

LABEL = {
    "read_frame_stats": "跨采集、转换和预览核对同一帧",
    "read_logs": "读取故障时段日志", "read_config": "核对同期配置",
    "search_history": "查同型号、固件和事件的案例", "search_manual": "按原问题翻手册",
    "refine_manual": "按事件主题重新检索", "finish": "结束取证",
    "queries": "查请求与响应代次", "paints": "查实际绘制代次", "frames": "查工件与相机周期",
    "inspect_join": "核对接口与目标记录", "inspect_paint": "核对最后一次绘制",
    "target": "取指定检测的缺陷", "history": "按 SN 查历史", "api": "读取模拟响应",
}


def show(index, action, information, calls):
    picked = next((c for c in calls if c["action"] == action), None)
    by = "模型选择" if picked else "程序规则"
    print(f"\n{index}. {by} · {LABEL[action]} ({action})")
    if picked:
        print("   当轮可选", " / ".join(picked["menu"]))
        print("   输入 / 输出 token", picked["tokens_in"], "/", picked["tokens_out"],
              " 耗时", picked["ms"], "ms")
    print("   证据", information or "无记录")


def camera(case, mode, calls):
    serial, hour = case.split("-")
    question = f"主动诊断 CAM-{serial} {hour}点 黑屏"
    print(question)
    with TemporaryDirectory() as folder:
        out = chat(Store(Path(folder) / "demo.db"), mode, question)
    data = out["diagnosis"]
    for n, step in enumerate(data["steps"], 1):
        detail = "；".join(f"{r['id']} {r['text']}" for r in step["rows"])
        show(n, step["tool"], detail, calls)
        if step["query"]:
            print("   实际检索词", step["query"])
    if any(c["action"] == "finish" for c in calls):
        show(len(data["steps"]) + 1, "finish", "已满足退出条件", calls)
    print("\n退出原因", data["stop"], "\n", out["answer"])
    print("源码目录 aftercare/  入口 flow.py  决策 diagnosis/engine.py  读取 diagnosis/sources.py  检索 retrieval.py")


def developer(case, mode, calls):
    print(CASES[case]["failure"])
    out = triage(CASES[case], mode)
    for n, (action, rows) in enumerate(out["observations"].items(), 1):
        show(n, action, rows, calls)
    print("\n结论", out["code"], out["note"], "\n回归", out["test"])
    print("源码  dev_assistant/__main__.py → candidates / triage / check")


def detail(case, mode, calls):
    out = investigate(case, mode)
    print("回查初检时缺陷不对。程序整理的观察", out["observation"])
    for n, (action, refs) in enumerate(out["reads"], 1):
        show(n, action, refs, calls)
    print("期望缺陷", out["target_defects"], "接口返回", out["response_defects"])
    if out["render_trace"] is not None:
        print("绘制编号 / 任务 / 请求代次 / 当前代次", out["render_trace"])
    print("结论", out["result"], "  源码  dev_assistant/incident.py → investigate")


def main():
    cases = {k: (camera, k) for k in ("1001-10", "1001-14", "1001-16", "1001-23")}
    cases.update({f"1002-{hour}": (camera, f"1002-{hour}") for hour in range(10, 16)})
    cases.update({k: (developer, k) for k in CASES})
    cases.update({"sn-" + k: (detail, k) for k in ("ui", "backend", "aligned", "missing")})
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("case", choices=cases, default="1001-14", nargs="?")
    cli.add_argument("--mode", default="offline", choices=["offline", "ollama"])
    args = cli.parse_args()
    fn, key = cases[args.case]
    print("当前模式", args.mode, "· 只读合成数据")
    with capture() as calls:
        try:
            fn(key, args.mode, calls)
        except PlanError:
            cli.error("模型不可用或动作无效，本次未切换到云端。")
    print("本轮模型请求次数", len(calls))


if __name__ == "__main__":
    main()
