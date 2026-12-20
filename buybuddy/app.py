from contextlib import asynccontextmanager
import asyncio
import hmac
import os
import re
import secrets
from pathlib import Path
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Header, Query, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ConfigDict
from typing import Literal
from .cases import CASES, TECH_METADATA
from .store import Store
from .memory import LocalMemory, MekoMemory
from .engine import Engine
from .llm import investigate
from .snapshots import MekoArtifacts, SnapshotManager, SnapshotError
from .database import is_postgres
from .customer import GuestSessions, CustomerAccounts, SAMPLE_CASES, REFS, safe_result

ROOT=Path(__file__).resolve().parent.parent
load_dotenv(ROOT/".env")
def create_app(store_path=None,memory=None,snapshot_manager=None):
    mode=os.getenv("MEMORY_MODE","local").lower()
    if mode not in {"local","meko"}:raise RuntimeError("MEMORY_MODE must be local or meko")
    target=store_path or os.getenv("DATABASE_URL") or os.getenv("STATE_DB",str(ROOT/".state/buybuddy.sqlite3"))
    snapshots=snapshot_manager
    snapshot_requested=(mode=="meko" and os.getenv("MEKO_SNAPSHOT_ENABLED","true").lower()=="true")
    snapshot_credentials=all(os.getenv(k,"").strip() for k in ("MEKO_API_KEY","MEKO_DATAPACK_ID","REVIEW_TOKEN"))
    if snapshots is None and store_path is None and snapshot_requested and snapshot_credentials:
        if is_postgres(target):
            raise RuntimeError("Meko SQLite snapshots require STATE_DB, not DATABASE_URL")
        snapshots=SnapshotManager(target,MekoArtifacts(os.environ["MEKO_API_KEY"],os.environ["MEKO_DATAPACK_ID"]),
                                  os.getenv("MEKO_SNAPSHOT_NAMESPACE","buybuddy-niharika"),os.getenv("MEKO_SNAPSHOT_SIGNING_KEY") or os.environ["REVIEW_TOKEN"])
    if snapshots:
        # An unavailable/corrupt newest backup must not turn into a fresh seed.
        snapshots.initialize()
    store=Store(target)
    provider=memory or (MekoMemory(os.getenv("MEKO_URL","https://mcp.mekodata.ai/mcp"),os.getenv("MEKO_API_KEY",""),os.getenv("MEKO_DATAPACK_ID","")) if mode=="meko" else LocalMemory(store))
    # Serialize logical write requests with periodic/manual snapshots. Commit SQLite
    # first, then verify cloud durability before acknowledging the operation.
    write_lock=asyncio.Lock()
    async def flush_now():
        return await asyncio.to_thread(snapshots.sync,True)
    async def checkpoint():
        return not snapshots or (await flush_now())["state"]=="synced"
    engine=Engine(store,provider,review_checkpoint=checkpoint if snapshots else None)
    async def durable_write(operation):
        if not snapshots:
            return await operation()
        async with write_lock:
            try:
                result=await operation()
            finally:
                # Even a partially successful operation that raises needs a backup.
                status=await flush_now()
            return {**result,"backup":{"state":"verified" if status["state"]=="synced" else "pending",
                        "verified_at":status["last_verified_at"] if status["state"]=="synced" else None,
                        "message":"Meko backup verified." if status["state"]=="synced" else
                        "Saved locally; Meko backup is not confirmed. Use Sync now; do not repeat the operation."}}
    async def auto_sync():
        while True:
            async with write_lock:
                await asyncio.to_thread(snapshots.sync)
            await asyncio.sleep(snapshots.interval)
    @asynccontextmanager
    async def lifespan(app):
        task=asyncio.create_task(auto_sync()) if snapshots else None
        try:
            yield
        finally:
            if task:
                task.cancel()
                try: await task
                except asyncio.CancelledError: pass
                # Best-effort flush on graceful shutdown; crashes can still lose unflushed changes.
                await asyncio.to_thread(snapshots.sync,True)
    app=FastAPI(title="BuyBuddy",version="1.0.0",lifespan=lifespan)
    app.state.engine=engine
    app.state.snapshots=snapshots
    app.mount("/static",StaticFiles(directory=ROOT/"static"),name="static")
    class ChatInput(BaseModel):
        message: str=Field(min_length=1,max_length=500)
        category: Literal["finance","technical","logistics"]|None=None
        active_case: str|None=Field(default=None,max_length=24)
        active_ticket: str|None=Field(default=None,max_length=12)
        customer_view: bool=False
    class CartItem(BaseModel):
        model_config=ConfigDict(extra="forbid")
        product_id: str=Field(min_length=1,max_length=20)
        quantity: int=Field(ge=1,le=10,strict=True)
    class CheckoutInput(BaseModel):
        model_config=ConfigDict(extra="forbid")
        items: list[CartItem]=Field(min_length=1,max_length=10)
    class ReviewInput(BaseModel):
        approve: bool
        verified: bool=False
        next_step: int|None=None
        review_note: str|None=Field(default=None,max_length=240)
        promote_shared: bool=False
    def requires_token():
        return provider.mode=="meko" or bool(os.getenv("REVIEW_TOKEN","")) or bool(os.getenv("LLM_API_KEY","").strip())
    def authorized(token):
        secret=os.getenv("REVIEW_TOKEN","")
        return bool(secret and token and hmac.compare_digest(secret,token))
    def protect(token):
        if requires_token() and not authorized(token):
            raise HTTPException(403,"Employee reviewer token is required.")
    guests=GuestSessions(os.getenv("GUEST_SIGNING_KEY") or os.getenv("REVIEW_TOKEN"))
    accounts=CustomerAccounts(engine.operational,os.getenv("GUEST_SIGNING_KEY") or os.getenv("REVIEW_TOKEN") or "")
    @app.get("/")
    def index():return FileResponse(ROOT/"static/index.html")
    @app.get("/employee")
    def employee():return FileResponse(ROOT/"static/employee.html")
    @app.get("/api/config")
    def config():
        return {"memory_mode":provider.mode,"llm_configured":bool(os.getenv("LLM_API_KEY")),
                "review_token_required":requires_token(),"synthetic_only":True,
                "snapshot_enabled":bool(snapshots),"immediate_backups":bool(snapshots),"operational_backend":store.backend,"meko_credentials_configured":bool(os.getenv("MEKO_API_KEY") and os.getenv("MEKO_DATAPACK_ID"))}
    @app.post("/api/check")
    async def check(x_review_token:str|None=Header(default=None)):
        protect(x_review_token)
        memory_status=await provider.check()
        if not os.getenv("LLM_API_KEY","").strip():
            return {**memory_status,"llm_status":"not_configured","message":memory_status["message"]+" LLM key is not configured."}
        case,evidence=engine.operational.grounded_case("BB-1001",CASES["BB-1001"])
        result=await investigate(case) if case and evidence["valid"] else {"status":"evidence_unavailable"}
        status=result["status"]
        return {**memory_status,"llm_status":status,"llm_diagnostic":result.get("diagnostic"),
                "message":memory_status["message"]+(" LLM response verified." if status=="ok" else " LLM verification failed: "+result.get("diagnostic",status)+".")}
    @app.get("/api/cases")
    def cases(x_review_token:str|None=Header(default=None)):
        protect(x_review_token)
        return [{"id":c.id,"issue":c.issue,"agent":c.agent, **TECH_METADATA.get(c.id,{"title":c.issue.replace("_"," ").title(),"priority":"standard","variant":"example","example":c.issue.replace("_"," ")})} for c in CASES.values()]
    @app.get("/api/products")
    def products():
        return engine.operational.catalog()
    @app.get("/api/operations/counts")
    def operational_counts(x_review_token:str|None=Header(default=None)):
        protect(x_review_token)
        return engine.operational.counts()
    @app.get("/api/orders")
    def orders(q:str=Query(default="",max_length=40),limit:int=Query(default=20,ge=1,le=50),offset:int=Query(default=0,ge=0,le=100000),x_review_token:str|None=Header(default=None)):
        protect(x_review_token)
        return engine.operational.order_list(q,limit,offset)
    @app.post("/api/checkout/simulate")
    async def simulate_checkout(payload:CheckoutInput,x_review_token:str|None=Header(default=None)):
        # Live mode keeps server-side demo writes behind the existing token.
        protect(x_review_token)
        try:
            return await durable_write(lambda: asyncio.to_thread(engine.operational.simulate,[item.model_dump() for item in payload.items]))
        except ValueError as exc:
            raise HTTPException(400,str(exc)) from None
    @app.post("/api/chat")
    async def chat(payload:ChatInput,x_review_token:str|None=Header(default=None)):
        protect(x_review_token)
        result=await durable_write(lambda: engine.chat(payload.message,payload.category,payload.active_case,payload.active_ticket))
        if payload.customer_view or (requires_token() and not authorized(x_review_token)):
            return {k:v for k,v in result.items() if k in {"kind","ticket_id","case_id","path","reply","human_required","followup","synthetic","feedback_recorded","backup"}}
        return result
    class GuestCheckout(CheckoutInput):
        outcome: Literal["normal","payment_issue"]="normal"
    class GuestChat(BaseModel):
        model_config=ConfigDict(extra="forbid")
        message: str=Field(min_length=1,max_length=500)
        checkout_id: str|None=Field(default=None,max_length=24)
        ticket_id: str|None=Field(default=None,max_length=12)
    class AccountInput(BaseModel):
        model_config=ConfigDict(extra="forbid")
        username:str=Field(min_length=3,max_length=24)
        password:str=Field(min_length=8,max_length=128)
    def secure_cookie(request):
        return request.url.scheme=="https" or os.getenv("RENDER")=="true"
    def account_name(payload):
        name=payload.username.strip().lower()
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{2,23}",name):
            raise HTTPException(400,"Use a 3–24 character demo username with letters, numbers, hyphens or underscores.")
        return name
    @app.post("/api/customer/session")
    def guest_session(request:Request,response:Response):
        identity=guests.issue(request,response,secure_cookie(request))
        return accounts.profile(identity)
    @app.post("/api/customer/register")
    async def register(payload:AccountInput,request:Request,response:Response):
        username=account_name(payload)
        guests.auth_attempt(username)
        current=guests.read(request)
        if current and current.startswith("A-"):
            raise HTTPException(409,"Sign out before creating another account.")
        guests.consume(current or "registration",snapshots)
        async def run():
            guests.ensure_capacity(snapshots)
            identity=await asyncio.to_thread(accounts.register,username,payload.password,current)
            guests.issue(request,response,secure_cookie(request),identity)
            return accounts.profile(identity)
        return await durable_write(run)
    @app.post("/api/customer/login")
    async def login(payload:AccountInput,request:Request,response:Response):
        username=account_name(payload)
        guests.auth_attempt(username)
        identity=await asyncio.to_thread(accounts.authenticate,username,payload.password)
        guests.issue(request,response,secure_cookie(request),identity)
        return accounts.profile(identity)
    @app.post("/api/customer/logout")
    def logout(request:Request,response:Response):
        guests.issue(request,response,secure_cookie(request),"G-"+secrets.token_hex(12))
        return {"role":"guest","synthetic":True}
    @app.get("/api/customer/orders")
    def guest_orders(request:Request):
        identity=guests.require(request)
        rows=engine.operational.customer_orders(identity,SAMPLE_CASES)
        return {"orders":[r for r in rows if not r["sample"]],"samples":[r for r in rows if r["sample"]]}
    @app.get("/api/customer/history")
    def guest_history(request:Request):
        identity=guests.require(request)
        rows=[safe_result(r) for r in store.investigations() if r.get("customer_session")==identity]
        return {"conversations":rows[:10]}
    @app.post("/api/customer/checkout")
    async def guest_checkout(payload:GuestCheckout,request:Request):
        identity=guests.require(request)
        guests.consume(identity,snapshots)
        try:
            issue="existing_order" if payload.outcome=="normal" else "payment_order_mismatch"
            async def run():
                guests.ensure_capacity(snapshots)
                return await asyncio.to_thread(engine.operational.simulate,[i.model_dump() for i in payload.items],identity,issue)
            result=await durable_write(run)
            return {k:result[k] for k in ("checkout_id","amount","currency","order_id","synthetic","backup") if k in result}
        except ValueError as exc:
            raise HTTPException(400,str(exc)) from None
    @app.post("/api/customer/chat")
    async def guest_chat(payload:GuestChat,request:Request):
        identity=guests.require(request)
        if not payload.checkout_id:
            return {"kind":"select_order","reply":"I can help with payments, deliveries, refunds or checkout problems. Choose the relevant purchase below. If no order was created, choose the payment issue example."}
        rows=engine.operational.customer_orders(identity,SAMPLE_CASES)
        record=next((r for r in rows if r["checkout_id"]==payload.checkout_id),None)
        if not record:raise HTTPException(404,"This purchase is not available in your demo session.")
        ref=record["checkout_id"]
        if any(m.upper()!=ref for m in REFS.findall(payload.message)):
            raise HTTPException(400,"Please select one purchase at a time.")
        message=REFS.sub("",payload.message).strip() or "Check this purchase"
        if payload.ticket_id:
            previous=store.read_investigation(payload.ticket_id)
            if not previous or previous.get("customer_session")!=identity or previous["case_id"]!=ref:
                raise HTTPException(404,"This conversation is not available in your demo session.")
        guests.consume(identity,snapshots)
        async def run():
            guests.ensure_capacity(snapshots)
            # Explicit scoped reference for initial investigation; follow-ups retain context.
            result=await engine.chat(message if payload.ticket_id else message+" "+ref,active_case=ref if payload.ticket_id else None,
                                     active_ticket=payload.ticket_id,customer_session=identity)
            return result
        return safe_result(await durable_write(run))
    @app.post("/api/review/{ticket_id}")
    async def review(ticket_id:str,payload:ReviewInput,x_review_token:str|None=Header(default=None)):
        protect(x_review_token)
        return await durable_write(lambda: engine.review(ticket_id,payload.approve,payload.verified,payload.next_step,payload.review_note,payload.promote_shared))
    @app.get("/api/storage")
    def storage(x_review_token:str|None=Header(default=None)):
        protect(x_review_token)
        if snapshots:return snapshots.status()
        return {"enabled":False,"state":"not_configured" if snapshot_requested else "disabled",
                "message":"Meko backups are not enabled. SQLite is local and may reset on free Render.",
                "operational_backend":store.backend}
    @app.post("/api/storage/sync")
    async def sync_storage(x_review_token:str|None=Header(default=None)):
        protect(x_review_token)
        if snapshots is None:raise HTTPException(409,"Meko snapshot storage is not enabled.")
        async with write_lock:
            return await flush_now()
    @app.get("/api/investigations")
    def investigations(x_review_token:str|None=Header(default=None)):
        protect(x_review_token)
        return [row for row in store.investigations() if row["metrics"]["memory_mode"]==provider.mode]
    @app.get("/api/metrics")
    def metrics(x_review_token:str|None=Header(default=None)):
        protect(x_review_token)
        return engine.metrics()
    @app.get("/api/memory")
    def memory_records(x_review_token:str|None=Header(default=None)):
        protect(x_review_token)
        records=store.learning_audit(provider.mode)
        if provider.mode=="local":
            known={r["resolution_id"] for r in records}
            records += [r for r in store.local_memories() if r["resolution_id"] not in known]
        return {"mode":provider.mode,"records":records,"scope":"Confirmed application writes; not a full provider inventory."}
    return app
app=create_app()

