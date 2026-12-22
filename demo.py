"""Smoke test, always offline. Use python demo.py from the repository root."""
from pathlib import Path
from tempfile import TemporaryDirectory

from aftercare.flow import chat
from aftercare.store import Store


def main():
    with TemporaryDirectory() as folder:
        db = Store(Path(folder) / "sample.db")
        sid = None
        for question in ["相机昨天还好，今天黑屏了", "CAM-1001", "还在保修期吗", "申请报修"]:
            out = chat(db, "offline", question, sid)
            sid = out["session_id"]
            print("用户  ", question)
            print("助手  ", out["answer"])
            print("路径  ", " → ".join(out["trace"]), "\n")
        draft = out["draft"]["id"]
        first = db.confirm(sid, draft)
        again = db.confirm(sid, draft)
        assert again["ticket_id"] == first["ticket_id"] and again["replayed"]
        print("确认工单", first)
        print("重复确认", again)


if __name__ == "__main__":
    main()
