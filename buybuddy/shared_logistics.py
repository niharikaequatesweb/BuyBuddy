"""Restricted internal logistics API. No generic SQL or customer PII."""
import os, hmac, hashlib, json, uuid, asyncio
from datetime import datetime, timezone
from contextlib import closing
from fastapi import HTTPException, Header, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from .database import connect
from .logistics_workspace import eligible

class Action(BaseModel):
    model_config=ConfigDict(extra="forbid")
    action: str
    expected_status: str=Field(min_length=1,max_length=40)
    idempotency_key: str=Field(min_length=1,max_length=128)

def identity(token):
    if not token or not token.startswith("Bearer "):
        raise HTTPException(401,"Service credential required")
    supplied=token[7:]
    keys={role:os.getenv("SHARED_"+role.upper()+"_TOKEN","") for role in ("finance","technical","logistics")}
    matches=[role for role,key in keys.items() if key and hmac.compare_digest(key.encode(),supplied.encode())]
    if len(matches)!=1: raise HTTPException(401,"Invalid service credential")
    return matches[0]

def register(app,target,durable_write):
    def reader(authorization:str|None=Header(default=None)):
        return identity(authorization)
    def writer(role=Depends(reader)):
        if role!="logistics": raise HTTPException(403,"Logistics write permission required")
        return role
    prefix="/api/internal/logistics"
    select="""SELECT o.order_id,o.status AS order_status,s.shipment_id,s.status,s.carrier,s.estimated_date,s.reason,d.city AS destination_city
    FROM orders o JOIN shipments s ON s.order_id=o.order_id LEFT JOIN checkout_destinations d ON d.checkout_id=o.checkout_id"""
    def get(db,oid):
        row=db.execute(select+" WHERE o.order_id=?",(oid,)).fetchone()
        if row is None: raise HTTPException(404,"Shipment not found")
        return dict(row)
    @app.get(prefix+"/health")
    def health(role=Depends(reader)):
        with closing(connect(target,readonly=True)) as db:
            db.execute("SELECT shipment_id FROM shipments LIMIT 1").fetchone()
        return {"ok":True}
    @app.get(prefix+"/orders")
    def orders(limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0,le=100000),role=Depends(reader)):
        with closing(connect(target,readonly=True,named=True)) as db:
            return [dict(r) for r in db.execute(select+" ORDER BY o.order_id LIMIT ? OFFSET ?",(limit,offset)).fetchall()]
    @app.get(prefix+"/orders/{oid}")
    def order(oid:str,role=Depends(reader)):
        with closing(connect(target,readonly=True,named=True)) as db: return get(db,oid)
    @app.get(prefix+"/orders/{oid}/events")
    def events(oid:str,role=Depends(reader)):
        with closing(connect(target,readonly=True,named=True)) as db:
            row=get(db,oid)
            return [dict(r) for r in db.execute("SELECT event_id,status,event_at FROM shipment_events WHERE shipment_id=? ORDER BY event_at,event_id",(row["shipment_id"],)).fetchall()]
    def apply(oid,payload,role):
        fingerprint=hashlib.sha256(json.dumps([oid,payload.action,payload.expected_status]).encode()).hexdigest()
        with closing(connect(target,named=True)) as db:
            with db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("""CREATE TABLE IF NOT EXISTS shared_logistics_audit (
                    actor TEXT NOT NULL, request_key TEXT NOT NULL, fingerprint TEXT NOT NULL,
                    order_id TEXT NOT NULL, before_json TEXT NOT NULL, after_json TEXT NOT NULL,
                    created_at TEXT NOT NULL, PRIMARY KEY(actor,request_key))""")
                prior=db.execute("SELECT fingerprint,after_json FROM shared_logistics_audit WHERE actor=? AND request_key=?",(role,payload.idempotency_key)).fetchone()
                if prior:
                    if prior["fingerprint"]!=fingerprint: raise HTTPException(409,"Idempotency key conflict")
                    return json.loads(prior["after_json"])
                before=get(db,oid)
                try: eligible(db,oid)
                except ValueError as exc: raise HTTPException(409,str(exc)) from None
                old=before["status"]
                if old!=payload.expected_status: raise HTTPException(409,"Shipment status changed")
                transitions={"pack":({"NOT_DISPATCHED","BOOKED"},"PACKED"),"ship":({"PACKED"},"IN_TRANSIT"),"deliver":({"IN_TRANSIT"},"DELIVERED")}
                if payload.action not in transitions: raise HTTPException(409,"Unsupported action; no changes made")
                allowed,new=transitions[payload.action]
                if old not in allowed: raise HTTPException(409,"Invalid shipment transition")
                changed=db.execute("UPDATE shipments SET status=? WHERE shipment_id=? AND status=?",(new,before["shipment_id"],old))
                if changed.rowcount!=1: raise HTTPException(409,"Concurrent shipment update")
                now=datetime.now(timezone.utc).isoformat()
                db.execute("INSERT INTO shipment_events(event_id,shipment_id,status,event_at) VALUES (?,?,?,?)",("SHARED-"+uuid.uuid4().hex,before["shipment_id"],new,now))
                after=get(db,oid)
                db.execute("INSERT INTO shared_logistics_audit VALUES (?,?,?,?,?,?,?)",(role,payload.idempotency_key,fingerprint,oid,json.dumps(before),json.dumps(after),now))
                return after
    @app.post(prefix+"/orders/{oid}/actions")
    async def action(oid:str,payload:Action,role=Depends(writer)):
        return await durable_write(lambda: asyncio.to_thread(apply,oid,payload,role))
