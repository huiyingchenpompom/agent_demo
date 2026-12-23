"""Review committed snapshots only. No checkout, hooks, filters or build scripts."""
from pathlib import Path
import os
import re
import subprocess

FIXTURE = Path(__file__).parent / "fixture"
GOOD = "part == activePart && replyGen == activeGen"
BROKEN = "part == activePart"
FIXED = "replyGen == activeGen && part == activePart"
SOURCE = {".cpp", ".cc", ".cxx", ".c", ".hpp", ".h", ".hh", ".hxx", ".inl", ".ipp"}
DOCS = {"review_context/" + name for name in ("design.md", "calls.mmd", "history.md",
                                             "standard.md", "events.jsonl")}


def git(repo, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_TERMINAL_PROMPT"] = "0"
    result = subprocess.run(["git", "-c", "core.hooksPath=NUL" if os.name == "nt" else "core.hooksPath=/dev/null",
                             "-c", "core.quotePath=false", "-C", str(repo), *args],
                            env=env, capture_output=True, timeout=30)
    if result.returncode:
        raise ValueError(f"Git {args[0]} failed; check repository and commit names")
    return result.stdout


def revision(repo, ref):
    return git(repo, "rev-parse", "--verify", "--end-of-options", ref+"^{commit}").decode().strip()


def fixture(root, variant):
    """Construct actual Git commits in a fresh temporary directory."""
    repo = root / "sample"
    repo.mkdir()
    git(repo, "init", "-q")
    for f in FIXTURE.rglob("*"):
        if f.is_file() and f.suffix in (".cpp", ".hpp", ".md", ".mmd", ".jsonl"):
            dest = repo / f.relative_to(FIXTURE)
            dest.parent.mkdir(exist_ok=True, parents=True)
            dest.write_bytes(f.read_bytes().replace(b"\r\n", b"\n"))
    path = repo / "src/gate.cpp"
    original = path.read_text("utf8")
    for name, predicate in [("base", GOOD), ("regression", BROKEN), ("fixed", FIXED)]:
        path.write_bytes(original.replace(GOOD, predicate).encode())
        git(repo, "-c", "core.autocrlf=false", "add", "--", "src", "review_context")
        git(repo, "-c", "user.name=Review Lab", "-c", "user.email=demo@example.invalid",
            "commit", "-q", "--no-gpg-sign", "-m", name)
        if name == variant:
            break
    return repo


def materialize(repo, ref, dest):
    dest.mkdir()
    listing = git(repo, "ls-tree", "-rz", "-l", ref)
    total = 0
    files = {}
    for line in listing.split(b"\0"):
        if not line:
            continue
        meta, raw = line.split(b"\t", 1)
        mode, kind, oid, size = meta.split()
        name = raw.decode("utf8")
        if mode not in (b"100644", b"100755") or (Path(name).suffix.lower() not in SOURCE and name not in DOCS):
            continue
        parts = name.split("/")
        if (any(s in ("", ".", "..") or s.endswith((" ", ".")) for s in parts) or
                "\\" in name or ":" in name or Path(name).is_absolute() or
                any(re.match(r"^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", s, re.I) for s in parts)):
            raise ValueError("Unsupported path")
        total += int(size)
        if len(files) >= 1000 or int(size) > 2_000_000 or total > 24_000_000:
            raise ValueError("Snapshot exceeds the small-project review limit")
        data = git(repo, "cat-file", "blob", oid.decode())
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as f:
            f.write(data)
        files[name] = data.decode("utf-8-sig")
    return files


def compare(repo, base, head, root):
    base, head = revision(repo, base), revision(repo, head)
    if base == head:
        raise ValueError("Choose two different commits")
    old = materialize(repo, base, root / "old")
    new = materialize(repo, head, root / "new")
    changed = sorted(n for n in old.keys() | new.keys()
                     if Path(n).suffix.lower() in SOURCE and old.get(n) != new.get(n))
    if not changed:
        raise ValueError("No C/C++ source or header changes in the selected commits")
    diff = git(repo, "diff", "--no-color", "--no-ext-diff", "--no-textconv", "--no-renames",
               "--unified=3", base, head, "--", *[":(literal)" + n for n in changed]).decode("utf8")
    return dict(base=base, head=head, old=old, new=new, changed=changed, diff=diff)
