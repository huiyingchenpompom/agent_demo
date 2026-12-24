"""Small CPU LoRA comparison. Reject a release when generalization is unproven."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from .train import read_rows

HERE = Path(__file__).resolve().parent
TRAIN = [("carrier","pallet","aisle"),("recipe","lot","revision"),
         ("archive","slot","sequence"),("label","batch","printer")]
CHALLENGE = [("capture","sensor","exposure"),("transport","route","lane")]


def pairs(groups, split):
    """The exact same expression must be judged under two different requirements."""
    for group, left, right in groups:
        both = f"match {left} and {right}"
        one = f"match {left} only"
        short = f"{left}==selected"
        for rule, code, label in ((both,short,"B"),(one,short,"A"),
                                  (both,short+f" && {right}==expected","A"),
                                  (both,short+f" || {right}==expected","B")):
            yield dict(group=group,split=split,rule=rule,code=code,label=label)


def datasets(out):
    original = read_rows(HERE/"cases.jsonl")
    tests = original["test"] + list(pairs(CHALLENGE,"test"))
    paths = {}
    for name,extra in (("original",[]),("contrast",list(pairs(TRAIN,"train")))):
        path = out/(name+".jsonl")
        with path.open("x", encoding="utf8") as f:
            for row in original["train"]+extra+tests:
                f.write(json.dumps(row)+"\n")
        read_rows(path)
        paths[name] = path
    return paths


def compare(runs):
    base = runs["original"]["base"]["test"]
    old = runs["original"]["adapter"]["test"]
    new = runs["contrast"]["adapter"]["test"]
    if base != runs["contrast"]["base"]["test"] or not (old["n"]==new["n"]==base["n"]):
        raise ValueError("Both runs require the same held-out split and initial model.")
    better = new["correct"] > max(old["correct"],base["correct"])
    return dict(test_count=base["n"], base=base["correct"], original=old["correct"],
                contrast=new["correct"], improved_on_fixture=better,
                deployment="lab_only", automatic_promotion=False)


def experiment(out, python=sys.executable):
    out.mkdir(parents=True,exist_ok=False)
    runs = {}
    for name, path in datasets(out).items():
        adapter = out/name
        cmd = [python,str(HERE/"train.py"),"--data",str(path),"--out",str(adapter),"--steps","12"]
        subprocess.run(cmd,check=True)
        trained = json.loads((adapter/"metrics.json").read_text("utf8"))
        result = subprocess.run([*cmd,"--evaluate"],check=True,capture_output=True,text=True)
        replay = json.loads(result.stdout)
        if any(trained[k]!=replay[k] for k in ("base","adapter")):
            raise ValueError(f"{name} reloaded metrics differ")
        runs[name] = dict(**trained,reloaded=replay)
    report = dict(runs=runs, comparison=compare(runs))
    (out/"comparison.json").write_text(json.dumps(report,indent=2),encoding="utf8")
    print(json.dumps(report["comparison"]))
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--out",type=Path,required=True,help="Fresh local experiment directory")
    experiment(p.parse_args().out)
