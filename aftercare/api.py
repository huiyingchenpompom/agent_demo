"""Local FastAPI application. Mount only on loopback with synthetic data."""
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, StringConstraints

from .flow import chat
from .planner import PlanError
from .store import Conflict, Store, UnknownSession

Identifier = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]
Message = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=360)]


class Ask(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: Message
    session_id: Identifier | None = None


class Approval(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: Identifier
    draft_id: Identifier


def create_app(path="aftercare.db", mode="offline"):
    if mode not in {"offline", "deepseek", "ollama"}:
        raise ValueError("AFTERCARE_MODE must be offline, deepseek or ollama")

    @asynccontextmanager
    async def lifespan(app):
        app.state.store = Store(path)
        yield

    api = FastAPI(title="工业相机售后助手", lifespan=lifespan)

    @api.exception_handler(UnknownSession)
    async def missing(_, exc):
        return JSONResponse({"detail": "会话不存在，请重新开始。"}, status_code=404)

    @api.exception_handler(Conflict)
    async def stale(_, exc):
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @api.get("/", response_class=HTMLResponse, include_in_schema=False)
    def home():
        return Path(__file__).with_name("index.html").read_text("utf8").replace("{{mode}}", mode)

    @api.post("/chat")
    def ask(payload: Ask):
        try:
            return chat(api.state.store, mode, payload.message, payload.session_id)
        except PlanError:
            raise HTTPException(503, f"{mode} 模型不可用或选择无效，本轮未保存。请检查服务和配置。") from None

    @api.post("/confirm")
    def confirm(payload: Approval):
        return api.state.store.confirm(payload.session_id, payload.draft_id)

    return api


app = create_app(os.getenv("AFTERCARE_DB", "aftercare.db"), os.getenv("AFTERCARE_MODE", "offline"))
