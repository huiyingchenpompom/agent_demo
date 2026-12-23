import argparse
from pathlib import Path
from .flow import run
from .report import save


def main():
    p = argparse.ArgumentParser(description="Review two committed revisions or a bundled C++ exercise")
    p.add_argument("--repo",type=Path,help="Trusted local Git repository (static analysis only)")
    p.add_argument("--before",type=Path,help="修改前文件或目录")
    p.add_argument("--after",type=Path,help="修改后文件或目录")
    p.add_argument("--context",type=Path,help="独立的日志与文档目录")
    p.add_argument("--base",default="HEAD^")
    p.add_argument("--head",default="HEAD")
    p.add_argument("--scenario",choices=["regression","fixed"],default="regression")
    p.add_argument("--mode",choices=["offline","ollama"],default="offline")
    p.add_argument("--dense",action="store_true",help="Enable local Ollama embeddings (independent of chat)")
    p.add_argument("--include",action="append",default=[])
    p.add_argument("--define",dest="defines",action="append",default=[])
    p.add_argument("--out",type=Path)
    opts = vars(p.parse_args())
    target = opts.pop("out") or Path(".local/reviews") / ("external" if opts["repo"] or opts["before"] else opts["scenario"])
    target.mkdir(parents=True,exist_ok=True)
    try:
        result = run(**opts,cache=target.parent/"review-vectors.sqlite")
    except (ValueError, OSError) as exc:
        p.error(str(exc))
    save(result,target)
    print(" -> ".join(x["action"]+"("+x["origin"]+")" for x in result["steps"]))
    print(result["tests"]["verdict"],result["review"].get("risk",result["review"]["status"]),result["ms"],"ms")
    for message in result["warnings"]:
        print(message)
    print((target/"report.md").resolve())


if __name__=="__main__":
    main()
