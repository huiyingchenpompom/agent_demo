"""Run the same chat path as the web UI without creating a permanent database."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from ..flow import chat
from ..planner import PlanError
from ..store import Store


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("question", nargs="?", default="CAM-1001 10点 有脉冲但没有图像")
    cli.add_argument("--mode", choices=["offline", "ollama", "deepseek"], default="offline")
    args = cli.parse_args()
    with TemporaryDirectory() as folder:
        try:
            result = chat(Store(Path(folder) / "lab.db"), args.mode, "主动诊断 " + args.question)
        except PlanError:
            cli.error("未得到有效工具调用。请检查模型服务和配置。未切换到其他服务。")
    print("模式", args.mode)
    for i, step in enumerate(result.get("diagnosis", {}).get("steps", []), 1):
        print(i, step["tool"], step["query"], ", ".join(r["id"] for r in step["rows"]) or "无记录")
    print(result["answer"])
    print("路径", " → ".join(result["trace"]))


if __name__ == "__main__":
    main()
