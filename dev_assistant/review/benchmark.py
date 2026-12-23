"""Tiny, fixed gold set for evidence retrieval only."""
from argparse import ArgumentParser
import json
from pathlib import Path
from .knowledge import retrieve
from .repository import FIXTURE

GOLD = [
    ("同一工件重复查询后，较早的回复把新显示冲掉了", "history/BUG-17/1"),
    ("换到另一个工件，序号相同却出现了上一个的内容", "history/BUG-23/1"),
    ("采集掉帧，应不应该查看交换机计数？", "history/NET-08/1"),
    ("canApply 对异步回调有哪些校验规范？","standard/RULE-3/1"),
    ("界面控件应该在哪条线程更新？","design/UI-9/1"),
    ("升级后运行库和插件的发布版本", "history/BUILD-01/1"),
    ("Which thread can modify widgets?", "design/UI-9/1"),
    ("Where to check for camera packet loss?", "history/NET-08/1"),
    ("Does an event in the log alone establish causality?", "standard/RULE-8/1"),
    ("previous response overwrites the more recent inspection", "history/BUG-17/1")
]


def evaluate(dense=False,cache=":memory:"):
    files = {p.relative_to(FIXTURE).as_posix():p.read_text("utf8")
             for p in (FIXTURE/"review_context").glob("*.md")}
    ranks = []
    for query,target in GOLD:
        result = retrieve(files,query,dense,cache,top=3)
        ids = [row["id"] for row in result["hits"]]
        ranks.append(ids.index(target)+1 if target in ids else 0)
    return dict(method=result["method"],ranks=ranks,hit1=ranks.count(1),hit3=sum(bool(x) for x in ranks),
                total=len(GOLD),mrr3=round(sum(1/r for r in ranks if r)/len(GOLD),4))


if __name__=="__main__":
    p = ArgumentParser()
    p.add_argument("--dense",action="store_true")
    args = p.parse_args()
    Path(".local").mkdir(exist_ok=True)
    print(json.dumps(evaluate()))
    if args.dense:
        print(json.dumps(evaluate(True,".local/bench.sqlite")))
