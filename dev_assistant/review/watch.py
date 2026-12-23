"""Opt-in, foreground first-parent polling. No hooks or modifications to the target."""
import argparse
from pathlib import Path
import time
from .flow import run
from .report import save
from .repository import git, revision, SOURCE


def poll(repo, out, previous=None, mode="offline", dense=False):
    current = revision(repo,"HEAD")
    if previous == current:
        return current
    history = git(repo,"rev-list","--max-count=101","--first-parent",current).decode().splitlines()
    if previous is None:
        heads = [current]
    elif previous in history:
        heads = history[:history.index(previous)][::-1]
    else:
        print("History changed or >100 commits since last poll. Only reviewing HEAD.",flush=True)
        heads = [current]
    out.mkdir(exist_ok=True,parents=True)
    for head in heads:
        pos = history.index(head)
        if pos+1 == len(history):
            print("No parent for",head,flush=True)
            continue
        base = history[pos+1]
        names = git(repo,"diff","--name-only","--no-renames","-z",base,head).decode().split("\0")
        if not any(Path(n).suffix.lower() in SOURCE for n in names):
            print("No C/C++ changes in",head[:12],flush=True)
            continue
        result = run(repo=repo,base=base,head=head,mode=mode,dense=dense,cache=out/"vectors.sqlite")
        save(result,out/head)
        print(head[:12],result["review"].get("risk",result["review"]["status"]),
              (out/head/"report.md").resolve(),flush=True)
    return current


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--repo",required=True,type=Path)
    p.add_argument("--out",type=Path,default=Path(".local/watch"))
    p.add_argument("--mode",choices=["offline","ollama"],default="offline")
    p.add_argument("--dense",action="store_true")
    p.add_argument("--once",action="store_true")
    p.add_argument("--interval",type=int,default=15)
    args = p.parse_args()
    cursor = None
    try:
        while True:
            cursor = poll(args.repo,args.out,cursor,args.mode,args.dense)
            if args.once:
                break
            time.sleep(max(5,args.interval))
    except KeyboardInterrupt:
        pass
