from contextlib import asynccontextmanager
import hmac
import os
from pathlib import Path
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Header
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from typing import Literal
from .cases import CASES
from .store import Store
from .memory import LocalMemory, MekoMemory
from .engine import Engine

ROOT=Path(__file__).resolve().parent.parent
load_dotenv(ROOT/".env")
def create_app(store_path=None,memory=None):
    mode=os.getenv("MEMORY_MODE","local").lower()
    if mode not in {"local","meko"}:raise RuntimeError("MEMORY_MODE must be local or meko")
    store=Store(store_path or os.getenv("STATE_DB",str(ROOT/".state/buybuddy.sqlite3")))
    provider=memory or (MekoMemory(os.getenv("MEKO_URL","https://mcp.mekodata.ai/mcp"),os.getenv("MEKO_API_KEY",""),os.getenv("MEKO_DATAPACK_ID","")) if mode=="meko" else LocalMemory(store))
    engine=Engine(store,provider)
    app=FastAPI(title="BuyBuddy",version="1.0.0")
    app.state.engine=engine
    app.mount("/static",StaticFiles(directory=ROOT/"static"),name="static")
    class ChatInput(BaseModel):
        message: str=Field(min_length=1,max_length=500)
        category: Literal["finance","technical","logistics"]|None=None
    class ReviewInput(BaseModel):
        approve: bool
        verified: bool=False
    @app.get("/")
    def index():return FileResponse(ROOT/"static/index.html")
    @app.get("/api/config")
    def config():
        return {"memory_mode":provider.mode,"llm_configured":bool(os.getenv("LLM_API_KEY")),
                "review_token_required":provider.mode=="meko","synthetic_only":True}
    @app.post("/api/check")
    async def check(): return await provider.check()
    @app.get("/api/cases")
    def cases():
        return [{"id":c.id,"issue":c.issue,"agent":c.agent} for c in CASES.values()]
    @app.post("/api/chat")
    async def chat(payload:ChatInput):
        return await engine.chat(payload.message,payload.category)
    @app.post("/api/review/{ticket_id}")
    async def review(ticket_id:str,payload:ReviewInput,x_review_token:str|None=Header(default=None)):
        token=os.getenv("REVIEW_TOKEN","")
        if provider.mode=="meko" and (not token or not x_review_token or not hmac.compare_digest(token,x_review_token)):
            raise HTTPException(403,"Live-mode reviewer token is required.")
        return await engine.review(ticket_id,payload.approve,payload.verified)
    @app.get("/api/investigations")
    def investigations():
        return [row for row in store.investigations() if row["metrics"]["memory_mode"]==provider.mode]
    @app.get("/api/metrics")
    def metrics():return engine.metrics()
    return app
app=create_app()

