"""Guided local lab. Run with python -m local_ai.workspace or the Windows launcher."""
import argparse
import csv
from datetime import datetime
import json
import sqlite3
from pathlib import Path
from time import monotonic

import httpx
from aftercare.diagnosis.local import diagnose
from aftercare.diagnosis.local_data import request
from aftercare.diagnosis.memory import CaseMemory
from dev_assistant.review import flow, report
from . import input_report
from .files import read
from .reading import examine
from .trace import capture

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT/".local"/"我的数据"
EXAMPLE = ROOT/"examples"/"line7"
REPORTS = ROOT/".local"/"运行报告"
CASES = ROOT/".local"/"diagnostic-cases.sqlite"


def init(path):
    path = Path(path)
    for sub in ("review/before", "review/after", "review/context", "device", "llm"):
        (path/sub).mkdir(parents=True, exist_ok=True)
    # Never repopulate input folders with example records or overwrite user edits.
    template = dict(device="", at="", minutes=5, frame="", question="")
    for dest, text in [(path/"device/query.json", json.dumps(template, ensure_ascii=False, indent=2)),
                       (path/"从这里开始.md", GUIDE)]:
        if not dest.exists():
            with dest.open("x", encoding="utf-8") as f:
                f.write(text+"\n")
    return path


GUIDE = """# 只放经过授权和脱敏的文件

本目录初始不放模拟日志和源码。运行前先选择一个任务即可。

- 看设备故障。在 device/query.json 填设备号、时间（如 2026-05-11 00:00:10）和问题。
  将截取的日志保存成 device/runtime.txt，每行格式为 时间 [设备号] [事件] 内容。
  也可以改用 device/logs.csv，表头为 时间,设备号,事件,内容,帧号。两种格式只放一种。
  需要查配置、历史、手册时再加 config.csv、history.csv、manual.md。
- 看代码改动。在 review/before 和 review/after 分别放修改前、后的同名 .cpp，
  可一起放依赖的头文件和调用它的代码。review/context/runtime.txt 可直接贴带函数名的日志。
  也可以先留空。评审不会运行外部项目。
- 只问本机模型。在 llm/input.txt 放几行日志、代码或需求，输入自己的问题。
  程序自动给每行编号，模型只能引用这份文件，不查其他资料。

回到项目根目录，双击「用我的数据.cmd」。完整步骤见 docs/换成自己的代码和日志.md。
请勿把输入和运行报告发到公共仓库。"""


def ask(file, question):
    if not question.strip() or len(question) > 500:
        raise ValueError("请输入 1 至 500 字的问题。")
    start = monotonic()
    rows = [dict(id=f"L{i}",text=line) for i,line in enumerate(read(file).splitlines(),1) if line.strip()]
    if not rows or len(rows) > 30:
        raise ValueError("请选 1 到 30 行文字，内容太长时先截取关键几行。")
    with capture() as trace:
        opinion = examine(question, rows)
    return dict(query=dict(question=question), path=str(Path(file).resolve()), warnings=[], mode="ollama",
                model_input=rows, opinion=opinion, trace=trace, ms=round((monotonic()-start)*1000))


def run(task, path, *, mode="offline", question="", out=None, dense=False, case_id=None, budget=3):
    path = Path(path)
    if (case_id is not None or budget != 3) and task not in {"diagnose","forget"}:
        raise ValueError("案件记忆和补充查询预算仅适用于设备排查。")
    if task == "forget":
        if not case_id:
            raise ValueError("清除案件摘要需要 --case-id。")
        query = request(path)
        count = CaseMemory(CASES).forget(case_id, query["device"], query["frame"])
        print(f"已清除 {count} 份摘要。绑定标识与版本保留，历史报告不变。")
        return count
    if task == "init":
        print("个人输入目录（已存在的文件保持原样）", init(path))
        return
    if task == "ask":
        mode = "ollama"
    if dense and task not in {"review","diagnose"}:
        raise ValueError("--dense 仅适用于设备与代码评审的资料检索。")
    dest = Path(out) if out else REPORTS/(datetime.now().strftime("%Y%m%d-%H%M%S-%f")+"-"+task)
    if dest.exists() and (not dest.is_dir() or any(dest.iterdir())):
        raise ValueError("为避免覆盖旧报告，请使用空的输出目录或省略 --out。")
    hint = "本机模型可能需要几分钟。" if mode == "ollama" or dense else "仅用程序分析，不调用模型。"
    print(f"正在处理 {path.resolve()}　模式 {mode}。{hint}", flush=True)
    if task == "review":
        context = path/"context"
        result = flow.run(before=path/"before", after=path/"after", context=context if context.exists() else None,
                          mode=mode, dense=dense)
        report.save(result, dest)
        print("改动文件", "、".join(result["changed"]))
        print("可能受影响", "、".join(result["graph"]["symbols"]) or "未定位到变化的函数")
        print("关联日志",len(result["evidence"]["logs"]),"条。只做静态分析，未运行这些代码。")
        if mode == "ollama":
            print(result["review"].get("reason", "本次没有可用的模型意见。"))
    else:
        if task == "diagnose":
            result = diagnose(path, mode, dense=dense, case_id=case_id, budget=budget,
                              memory_path=CASES if case_id is not None else None)
            print("本次停止原因",result["workflow"]["stop"],"补充取证次数",result["workflow"]["used"])
        else:
            result = ask(path, question)
        input_report.save(result, dest)
        for line in result.get("facts", []):
            print(line)
        if result["opinion"]:
            print("模型观察（需核实）", result["opinion"]["source"], result["opinion"]["observation"])
            print("建议再查",result["opinion"]["next_check"])
    for warning in result["warnings"]:
        print("提示", warning)
    print("报告", (dest/"report.md").resolve())
    return result


def menu():
    init(PRIVATE)
    print("本机实验室　不调用云端接口。只使用有权处理、已脱敏的资料。")
    print("我的文件放在", PRIVATE, "\n操作说明", PRIVATE/"从这里开始.md")
    print("\n          内置练习     我的数据\n直接问模型     1           4\n查设备日志     2           5\n审 C++ 改动    3           6")
    print("新练习　7 逐步排查第 714 帧（离线，答对后继续）")
    choice = input("输入 1 到 7，回车退出：").strip()
    if choice == "7":
        from .coach import teach
        return teach()
    if not choice:
        return
    if choice not in list("123456"):
        raise ValueError("请输入 1 到 7。")
    own = int(choice) > 3
    base = PRIVATE if own else EXAMPLE
    task = ("ask", "diagnose", "review")[(int(choice)-1)%3]
    mode, question = "ollama", ""
    if task == "ask":
        path = base/"llm/input.txt" if own else base/"device/runtime.txt"
        question = input("输入问题，回车使用练习题：" if not own else "你想问这份文件什么？").strip()
        if not question and not own:
            question = "截至 2026-05-11 00:00:10，CAM-A 第 428 帧为何提示可用却打不开？"
    else:
        path = base/("device" if task=="diagnose" else "review")
        option = input("回车先看程序查到什么，输入 1 再回车让本机 Qwen 参与：").strip()
        if option not in {"", "1"}:
            raise ValueError("请输入 1 或直接回车。")
        mode = "ollama" if option else "offline"
    run(task, path, mode=mode, question=question)


def main():
    p = argparse.ArgumentParser(description="本地读文件、查设备和评审 C++。不填参数进入菜单。")
    p.add_argument("task", nargs="?", choices=["init","ask","diagnose","review","forget"])
    p.add_argument("--input",type=Path)
    p.add_argument("--out",type=Path)
    p.add_argument("--mode",choices=["offline","ollama"])
    p.add_argument("--question",default="")
    p.add_argument("--dense", action="store_true")
    p.add_argument("--case-id", help="可选，给同设备同帧的后续复查指定案件编号")
    p.add_argument("--budget", type=int, default=3, choices=range(4), help="最多补查几类资料")
    args = p.parse_args()
    try:
        if not args.task:
            return menu()
        if args.task == "ask" and args.mode == "offline":
            p.error("ask 需要本机 Ollama 模型。")
        if args.question and args.task != "ask":
            p.error("--question 只用于 ask。设备问题在 query.json 中填写。")
        default = {"init":"", "ask":"llm/input.txt", "diagnose":"device", "review":"review", "forget":"device"}
        run(args.task, args.input or PRIVATE/default[args.task], mode=args.mode or "offline",
            question=args.question, out=args.out, dense=args.dense,case_id=args.case_id,budget=args.budget)
    except httpx.HTTPError as exc:
        p.error(f"本机 Ollama 请求失败（{type(exc).__name__}），请检查服务是否启动及 ollama list 中是否有 Qwen3。")
    except (ValueError, OSError, csv.Error, KeyError, TypeError, sqlite3.Error) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
