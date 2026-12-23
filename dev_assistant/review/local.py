"""Read two trusted C++ snapshots and optional independent evidence."""
from difflib import unified_diff
import json
from pathlib import Path

from local_ai.files import check_path, folder, read
from .repository import DOCS, SOURCE

SKIP = {"build", "out", "node_modules", "debug", "release", "cmakefiles"}


def sources(path, target, single):
    files = {}
    size = 0

    def visit(current, depth=0):
        nonlocal size
        check_path(current)
        if depth > 32:
            raise ValueError("目录层级过深，请只选相关模块。")
        if current.is_dir():
            for child in sorted(current.iterdir()):
                if child.name.startswith(".") or child.name.lower() in SKIP:
                    continue
                visit(child, depth + 1)
        elif current.suffix.lower() in SOURCE:
            name = single or current.relative_to(path).as_posix()
            text = read(current)
            data = text.encode("utf8")
            size += len(data)
            if size > 24_000_000 or len(files) >= 1000:
                raise ValueError("每个版本最多 1000 个文件、24 MB。")
            dest = target / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as stream:
                stream.write(data)
            files[name] = text

    visit(path)
    if not files:
        raise ValueError(f"没有 C/C++ 源文件或头文件：{path}")
    return files


def compare(before, after, root):
    before, after = check_path(before), check_path(after)
    if not (before.is_file() and after.is_file() or before.is_dir() and after.is_dir()):
        raise ValueError("修改前、修改后必须是两个已有的源码目录或两个已有的源码文件。")
    single = after.name if after.is_file() else None
    old = sources(before, root / "old", single)
    new = sources(after, root / "new", single)
    changed = sorted(n for n in old.keys() | new.keys() if old.get(n) != new.get(n))
    if not changed:
        raise ValueError("代码没有差异，请检查是否选错版本。")
    diff = []
    for n in changed:
        patch = unified_diff(old.get(n, "").splitlines(True), new.get(n, "").splitlines(True),
                             "a/" + n if n in old else "/dev/null", "b/" + n if n in new else "/dev/null")
        diff.extend(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n" for line in patch)
    return dict(base="before", head="after", old=old, new=new, changed=changed, diff="".join(diff))


def attach(snap, context):
    """An explicit context replaces the repository context instead of merging."""
    context = folder(context)
    files = snap["new"]
    for key in sorted(DOCS):
        files.pop(key, None)
        path = context / Path(key).name
        if path.exists():
            files[key] = read(path)
    key = "review_context/events.jsonl"
    logs = [context / n for n in ("runtime.log", "runtime.txt", "events.jsonl") if (context / n).exists()]
    if len(logs) > 1:
        raise ValueError("runtime.log、runtime.txt 和 events.jsonl 请只提供一种。")
    if logs and logs[0].suffix != ".jsonl":
        events = []
        for i, line in enumerate(read(logs[0]).splitlines(), 1):
            if line.strip():
                events.append(json.dumps(dict(id=f"{logs[0].name}:{i}", text=line), ensure_ascii=False))
        files[key] = "\n".join(events)
    elif key in files:
        for i, line in enumerate(files[key].splitlines(), 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError as exc:
                raise ValueError(f"events.jsonl 第 {i} 行不是有效 JSON。") from exc
            if not isinstance(row, dict):
                raise ValueError(f"events.jsonl 第 {i} 行需要一个对象。")
    return sorted(logs[0].name if n == key else Path(n).name for n in DOCS if n in files)
