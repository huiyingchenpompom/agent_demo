"""Compile only the bundled exercise. Model output is data, never source code."""
from pathlib import Path
import os
import shutil
import subprocess


def generate(logs, candidate):
    cases = []

    def add(source, args):
        if (not isinstance(args, list) or len(args) != 4 or
                any(type(x) is not int or not 0 <= x <= 9999 for x in args)):
            return
        for case in cases:
            if case["args"] == args:
                case["source"] += "+" + source
                return
        cases.append(dict(source=source, args=args, expected=args[0]==args[1] and args[2]==args[3]))

    add("current", [42,42,8,8])
    add("different_part", [41,42,8,8])
    add("future", [42,42,9,8])
    for row in logs:
        if row.get("conflict"):
            add("log", [row.get(k) for k in ("part","activePart","replyGen","activeGen")])
            break
    add("stale", [42,42,7,8])
    add("model", candidate)
    lines = ['#include "contract.hpp"', 'int main() {', '    int failures = 0;']
    for index, case in enumerate(cases):
        args = ", ".join(map(str,case["args"]))
        expected = str(case["expected"]).lower()
        lines.append(f"    if (preview::onReply({args}) != {expected}) failures |= {1<<index};")
    return cases, "\n".join([*lines,"    return failures;","}",""])


def run_one(folder, source, count):
    (folder / "unit.cpp").write_bytes(source.encode())
    exe = folder / ("unit.exe" if os.name=="nt" else "unit")
    files = ["src/gate.cpp","src/paint.cpp","src/controller.cpp","unit.cpp"]
    if os.name=="nt" and shutil.which("cl.exe"):
        cmd = ["cl.exe","/nologo","/std:c++17","/GS-","/Zl","/Od","/GR-","/Isrc",*files,
               "/link","/entry:main","/nodefaultlib","/subsystem:console","/out:unit.exe"]
    elif cc := (shutil.which("g++") or shutil.which("clang++")):
        cmd = [cc,"-std=c++17","-Isrc",*files,"-o",str(exe)]
    else:
        return dict(status="compiler_missing")
    try:
        build = subprocess.run(cmd, cwd=folder, capture_output=True, timeout=45)
        if build.returncode:
            return dict(status="build_failed", diagnostic=(build.stdout+build.stderr).decode(
                errors="replace")[-500:].replace(str(folder),"<snapshot>"))
        code = subprocess.run([str(exe)], cwd=folder, capture_output=True, timeout=10).returncode
        if not 0 <= code < 2**count:
            return dict(status="run_error", code=code)
        return dict(status="completed", compiler=Path(cmd[0]).name, mask=code,
                    passed=[not bool(code & (1<<i)) for i in range(count)])
    except (OSError,subprocess.TimeoutExpired) as exc:
        return dict(status=type(exc).__name__)


def verify(root, logs, candidate):
    cases, source = generate(logs,candidate)
    runs = {key:run_one(root/key,source,len(cases)) for key in ("old","new")}
    result = "unverified"
    if all(r["status"]=="completed" for r in runs.values()):
        for i,case in enumerate(cases):
            for name in runs:
                case[name] = runs[name]["passed"][i]
        if any(c["old"] and not c["new"] for c in cases):
            result = "regression"
        elif runs["new"]["mask"]:
            result = "failures_remain"
        else:
            result = "fixed_cases" if runs["old"]["mask"] else "tested_cases_pass"
    return dict(cases=cases, verdict=result, runs=runs), source
