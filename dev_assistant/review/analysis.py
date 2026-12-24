"""Cross-translation-unit direct calls, bounded change impact and trace correlation."""
from collections import defaultdict, deque
import json
from pathlib import Path
import re

from clang.cindex import Index, CursorKind as K, Diagnostic
from .evidence import excerpt, select_logs

FUNCTIONS = {K.FUNCTION_DECL, K.CXX_METHOD, K.CONSTRUCTOR, K.DESTRUCTOR, K.FUNCTION_TEMPLATE}
UNITS = {".cpp", ".cc", ".cxx", ".c"}
HEADERS = {".hpp", ".h", ".hh", ".hxx", ".inl", ".ipp"}


def graph(root, files, include=(), defines=()):
    index = Index.create()
    functions, edges, errors = {}, set(), []
    includes = [root, root / "include", root / "src"]
    for entry in include:
        directory = (root / entry).resolve()
        if not directory.is_relative_to(root.resolve()):
            raise ValueError("Include directories must be inside the snapshot")
        includes.append(directory)
    if any(not re.fullmatch(r"[A-Za-z_]\w*(?:=[\w.]+)?", val) for val in defines):
        raise ValueError("Unsupported macro")
    args = ["-I" + str(d) for d in includes] + ["-D" + d for d in defines]
    units = [n for n in files if Path(n).suffix.lower() in UNITS]
    if not units:
        units = [n for n in files if Path(n).suffix.lower() in HEADERS]
    if len(units) > 160:
        raise ValueError("Demo supports up to 160 translation units per revision")
    for name in sorted(units):
        lang = ["-xc", "-std=c17"] if name.endswith(".c") else ["-xc++", "-std=c++17"]
        unit = index.parse(str(root / name), args=lang + args)
        for d in unit.diagnostics:
            if d.severity >= Diagnostic.Error:
                errors.append(f"{name}:{d.location.line} {d.spelling}"[:220])

        def walk(node, parent=None):
            loc = node.location.file
            if loc:
                try:
                    path = Path(loc.name).relative_to(root).as_posix()
                except ValueError:
                    return
                if path not in files:
                    return
                if node.kind in FUNCTIONS and node.is_definition() and node.get_usr():
                    parent = node.get_usr()
                    start, end = node.extent.start.line, node.extent.end.line
                    funcs = files[path].splitlines()
                    functions[parent] = dict(name=node.spelling, signature=node.displayname,
                                             file=path, line=start, end=end,
                                             text="\n".join(funcs[start-1:end]))
                if parent and node.kind == K.CALL_EXPR and node.referenced:
                    dest = node.referenced.get_usr()
                    if dest:
                        edges.add((parent, dest))
            for child in node.get_children():
                walk(child, parent)
        walk(unit.cursor)
    return functions, {e for e in edges if e[0] in functions and e[1] in functions}, sorted(set(errors))


def analyze(root, snapshot, include=(), defines=()):
    old, old_edges, a = graph(root / "old", snapshot["old"], include, defines)
    new, new_edges, b = graph(root / "new", snapshot["new"], include, defines)
    combined = {**old, **new}
    changed = {key for key in combined if key not in old or key not in new or
               old[key]["text"] != new[key]["text"] or old[key]["file"] != new[key]["file"]}
    # A changed header may alter behavior via macros or inline code as well.
    reverse = defaultdict(set)
    for source, dest in old_edges | new_edges:
        reverse[dest].add(source)
    paths = {key: [key] for key in sorted(changed)}
    queue = deque(paths)
    while queue:
        current = queue.popleft()
        for caller in sorted(reverse[current]):
            if caller not in paths:
                paths[caller] = [caller, *paths[current]]
                queue.append(caller)
    def label(key):
        f = combined[key]
        return f"{f['file']}:{f['line']} {f['signature']}"
    functions = sorted({combined[k]["name"] for k in paths})
    # Downstream operations can fail even when their own source is unchanged.
    callees = {combined[y]["name"] for x,y in old_edges | new_edges if x in changed}
    log_symbols = sorted(set(functions) | callees)
    changes = [dict(label=label(k), before=old.get(k, {}).get("text", "")[:5000],
                    after=new.get(k, {}).get("text", "")[:5000]) for k in sorted(changed)]
    cautions = sorted(set(a+b))[:20]
    if any(Path(n).suffix in HEADERS for n in snapshot["changed"]):
        cautions.append("头文件变更可能经宏或模板传播，需用完整构建复核。")
    if not changed:
        cautions.append("没有定位到变化的函数，不能据此排除风险。")
    return dict(changes=changes, symbols=functions, log_symbols=log_symbols, errors=cautions,
                affected_files=sorted({combined[k]["file"] for k in paths}),
                paths=[[label(k) for k in path] for path in paths.values()],
                nodes=len(new), calls=len(new_edges),
                edges=sorted((new[x]["name"], new[y]["name"]) for x,y in new_edges),
                full_edges=sorted((label(x), label(y)) for x,y in new_edges),
                removed=sorted((label(x), label(y)) for x,y in old_edges-new_edges))


def match_logs(lines, symbols):
    return match_log_evidence(lines, symbols)[0]


def match_log_evidence(lines, symbols):
    hits = []
    names = set(symbols)
    for index, line in enumerate(lines.splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        message = row.get("text") or row.get("message") or ""
        message = message if isinstance(message, str) else ""
        symbol = row.get("symbol")
        if isinstance(symbol, str) and symbol:
            name = symbol.split("(")[0].split("::")[-1].strip()
        else:
            name = next((w for w in re.findall(r"[A-Za-z_][A-Za-z_0-9]*", message) if w in names), None)
        if name not in names:
            continue
        record = {k: row[k] for k in ("id","symbol","part","activePart","replyGen","activeGen","painted","ms")
                  if k in row and isinstance(row[k], (str, int, bool))}
        record.setdefault("symbol", name)
        record["_input_line"] = index
        for field in ("level", "event", "time"):
            if isinstance(row.get(field), str):
                record[field] = row[field][:60]
        if message:
            record["text"] = excerpt(message)
        if not isinstance(record.get("id"), str) or not 0 < len(record["id"]) <= 100:
            record["id"] = f"events.jsonl:{index}"
        if row.get("painted") is True and all(type(row.get(k)) is int for k in
                                              ("part","activePart","replyGen","activeGen")):
            record["conflict"] = row["part"] != row["activePart"] or row["replyGen"] != row["activeGen"]
        hits.append(record)
    return select_logs(hits)


def design_check(text, edges):
    declared = re.findall(r"(?m)^\s*(\w+)\s*-->\s*(\w+)\s*;?\s*$", text)
    current = set(map(tuple, edges))
    return dict(declared=declared, missing=[pair for pair in declared if pair not in current],
                matched=[pair for pair in declared if pair in current])
