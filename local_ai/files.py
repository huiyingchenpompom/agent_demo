"""Small local, user-selected text inputs. No network or model access."""
from pathlib import Path


def check_path(path):
    path = Path(path)
    if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
        raise ValueError(f"请使用实际目录或文件，不使用链接或目录联接：{path}")
    return path


def read(path, limit=2_000_000):
    path = check_path(path)
    if not path.is_file():
        raise ValueError(f"缺少输入文件：{path}")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit or b"\x00" in data:
        raise ValueError(f"请提供不超过 {limit} 字节的文本文件：{path}")
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return data.decode(encoding).replace("\r\n", "\n").replace("\r", "\n")
        except UnicodeDecodeError:
            pass
    raise ValueError(f"无法读取文本，请另存为 UTF-8：{path}")


def folder(path):
    path = check_path(path)
    if not path.is_dir():
        raise ValueError(f"找不到目录：{path}")
    return path.resolve()
