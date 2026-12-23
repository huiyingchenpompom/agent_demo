"""One local worker; the demo API deliberately accepts neither paths nor commands."""
import asyncio
from contextlib import asynccontextmanager, closing
import json
from pathlib import Path
import sqlite3
from time import time
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict

from .flow import run
from .report import save


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    scenario: Literal["regression","fixed"] = "regression"
    mode: Literal["offline","ollama"] = "offline"
    dense: bool = False


def create_app(root=Path(".local/review-api")):
    db = root / "jobs.sqlite"

    def sql(stmt,*args):
        with closing(sqlite3.connect(db,timeout=5)) as con, con:
            return con.execute(stmt,args).fetchone()

    def execute(job,request):
        sql("UPDATE jobs SET status='running',started=? WHERE id=?",time(),job)
        try:
            result = run(**request.model_dump(),cache=root/"vectors.sqlite")
            save(result,root/job)
            summary = dict(ms=result["ms"],verdict=result["tests"]["verdict"],
                           review=result["review"],check=result["check"],warnings=result["warnings"])
            sql("UPDATE jobs SET status='done',summary=?,finished=? WHERE id=?",
                json.dumps(summary),time(),job)
        except Exception as exc:
            sql("UPDATE jobs SET status='failed',summary=?,finished=? WHERE id=?",
                json.dumps(dict(error=type(exc).__name__)),time(),job)

    @asynccontextmanager
    async def lifespan(app):
        root.mkdir(exist_ok=True,parents=True)
        sql("CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,status TEXT,queued REAL,"
            "started REAL,finished REAL,summary TEXT)")
        sql("UPDATE jobs SET status='interrupted',finished=? WHERE status IN ('queued','running')",time())
        queue = app.state.queue = asyncio.Queue(maxsize=4)

        async def worker():
            while True:
                item = await queue.get()
                try:
                    if item is None:
                        return
                    await asyncio.to_thread(execute,*item)
                finally:
                    queue.task_done()
        task = asyncio.create_task(worker())
        try:
            yield
        finally:
            await queue.put(None)
            await task

    app = FastAPI(lifespan=lifespan)

    @app.post("/reviews",status_code=202)
    async def submit(body:Request):
        job = uuid4().hex
        await asyncio.to_thread(sql,"INSERT INTO jobs(id,status,queued) VALUES(?,'queued',?)",job,time())
        try:
            app.state.queue.put_nowait((job,body))
        except asyncio.QueueFull:
            await asyncio.to_thread(sql,"UPDATE jobs SET status='rejected',finished=? WHERE id=?",time(),job)
            raise HTTPException(429,"Review queue full")
        return dict(job=job)

    @app.get("/reviews/{job}")
    def status(job:str):
        row = sql("SELECT status,queued,started,finished,summary FROM jobs WHERE id=?",job)
        if not row:
            raise HTTPException(404,"Unknown review")
        state,q,s,f,z = row
        return dict(job=job,status=state,wait_ms=round((s-q)*1000) if s else None,
                    run_ms=round((f-s)*1000) if f and s else None,result=json.loads(z) if z else None)
    return app


app = create_app()
