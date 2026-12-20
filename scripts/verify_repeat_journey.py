"""Protected synthetic customer journey: three accounts, six purchases, three repeat issue pairs.

Only verified synthetic action receipts are eligible for the scripted reviewer step.
Never promote learning outside the datapack. Do not retry uncertain writes.
No real payment/carrier integration or sensitive customer fields.
"""
import contextlib
import io
import json
import logging
import math
import os
import re
import sys
import tempfile
import time
import uuid
from datetime import date,timedelta
from pathlib import Path
from http.cookiejar import CookieJar
from urllib.request import Request,build_opener,HTTPCookieProcessor
from urllib.error import HTTPError
from scripts.verify_render_meko import BASE,NoRedirect

class CheckFailure(Exception):pass

def check(ok,stage):
    if not ok:raise CheckFailure(stage)

PAIRS=(
    ("finance","refund_issue","reconcile_refund",("A","Mumbai","Tier 1","P-001","I've been waiting for my money back."),("B","Jaipur","Tier 2","P-002","My refund hasn't been credited yet."),"When will it be credited?"),
    ("logistics","delivery_issue","release_dispatch",("B","Delhi","Tier 1","P-003","Why hasn't my paid order shipped?"),("C","Jodhpur","Tier 2","P-004","My parcel is stuck before dispatch."),"When will it arrive?"),
    ("technical","technical_issue","repair_checkout",("C","Bengaluru","Tier 1","P-002","My checkout gives me a 502 error."),("A","Indore","Tier 2","P-003","The promotion checkout page keeps failing."),"Can I retry now?"),
)

def live_client(employee=False):
    opener=build_opener(NoRedirect(),HTTPCookieProcessor(CookieJar()))
    def call(method,path,body=None,expected=200):
        headers={"Content-Type":"application/json","User-Agent":"BuyBuddy-repeat-journey/1.0"}
        if employee:headers["X-Review-Token"]=os.environ["REVIEW_TOKEN"]
        req=Request(BASE+path,method=method,headers=headers,data=json.dumps(body).encode() if body is not None else None)
        try:
            with opener.open(req,timeout=120) as response:
                check(response.status==expected,"Unexpected status for "+path.split("?")[0])
                return json.loads(response.read())
        except HTTPError as exc:
            check(exc.code==expected,"HTTP "+str(exc.code)+" for "+path.split("?")[0].split("/api/review/")[0])
            return {}
        except CheckFailure:raise
        except Exception:raise CheckFailure("Connection or response failed for "+path.split("?")[0]) from None
    return call

def assert_backup(data,durable,stage):
    if durable:check(data.get("backup",{}).get("state")=="verified",stage+" backup not verified")

def sanitize_measure(tr,mode):
    m=tr.get("metrics",{});p=tr.get("path")
    check(p in ("memory","first_time") and m.get("memory_mode")==mode and m.get("action_completed") is True,"Investigation path or action not verified")
    tokens=m.get("tokens");steps=m.get("steps");ms=m.get("elapsed_ms")
    check((tokens is None or type(tokens) is int and tokens>=0) and type(steps) is int and steps>0 and type(ms) in (float,int) and math.isfinite(ms) and ms>=0,"Invalid measured counters")
    if p=="memory":check(tokens==0 and bool((tr.get("memory") or {}).get("resolution_id")),"Memory reuse or token saving not verified")
    elif mode=="meko":check(m.get("llm_status")=="ok" and type(tokens) is int,"First-time actual LLM usage not verified")
    return {"path":p,"tokens":tokens,"steps":steps,"elapsed_ms":round(ms,2)}

def run_suite(new_client,emp,mode,durable):
    # Each customer places two different issue orders. Three independent sessions
    # keep the per-customer / global mutation limits within their existing bounds.
    names={label:"journey_"+label.lower()+"_"+uuid.uuid4().hex[:10] for label in "ABC"}
    customers={};own={label:set() for label in "ABC"};tickets={label:set() for label in "ABC"}
    sample_cart={"items":[{"product_id":"P-001","quantity":1}],"outcome":"refund_issue","city":"Mumbai"}
    for label,name in names.items():
        c=new_client()
        check(c("POST","/api/customer/session").get("role")=="guest","Guest role failed")
        c("POST","/api/customer/checkout",sample_cart,expected=403)
        profile=c("POST","/api/customer/enter",{"username":name})
        check(profile.get("role")=="customer" and profile.get("username")==name,"Username-only account failed")
        assert_backup(profile,durable,"Account")
        check(not c("GET","/api/customer/orders")["orders"],"New customer has unrelated orders")
        customers[label]=c
    print("PASS: three distinct passwordless customers, guests denied checkout, clean isolated order histories.",flush=True)
    def lookup(c,ref):
        r=next((x for x in c("GET","/api/customer/orders")["orders"] if x["checkout_id"]==ref),{})
        check(bool(r),"Scoped purchase missing")
        return r
    def trace(tid):
        return next((x for x in emp("GET","/api/investigations") if x["ticket_id"]==tid),{})
    def purchase(spec,agent,outcome,action,follow):
        label,city,tier,product,message=spec;c=customers[label]
        cart=c("POST","/api/customer/checkout",{"items":[{"product_id":product,"quantity":1}],"outcome":outcome,"city":city})
        ref=cart.get("checkout_id","");check(bool(re.fullmatch(r"CHK-[A-F0-9]{12}",ref)),"Checkout reference invalid")
        assert_backup(cart,durable,"Checkout")
        own[label].add(ref)
        pending=lookup(c,ref)
        check((pending.get("destination_city"),pending.get("destination_tier"))==(city,tier),"Incorrect destination")
        check(pending["items"][0]["product_id"]==product,"Wrong product")
        if agent=="finance":check(pending["refunds"][0]["settlement"]=="PENDING","Refund did not start pending")
        if agent=="logistics":check(pending["shipment_status"]=="NOT_DISPATCHED" and pending["shipment_reason"]=="MANUAL_REVIEW_PENDING","Dispatch did not start held")
        if agent=="technical":check(not pending["payments"] and not pending["order_id"],"Failed checkout incorrectly charged")
        # A different authenticated customer must not access this purchase/chat.
        another=customers[next(x for x in "ABC" if x!=label)]
        another("POST","/api/customer/chat",{"checkout_id":ref,"message":"Check my order"},expected=404)
        d=c("POST","/api/customer/chat",{"checkout_id":ref,"message":message})
        tid=d.get("ticket_id","");check(bool(re.fullmatch(r"[a-f0-9]{12}",tid)),"Ticket reference invalid")
        check(d.get("corrective_action",{}).get("type")==action and d["corrective_action"].get("status")=="completed","Corrective action failed for "+agent)
        if durable:check(d.get("saved") is True,"Support correction backup not verified")
        tickets[label].add(tid)
        tr=trace(tid)
        check(tr.get("agent")==agent and (tr.get("corrective_action") or {}).get("action_type")==action,"Wrong agent or persisted action receipt")
        metrics=sanitize_measure(tr,mode)
        r=lookup(c,ref)
        check(r["destination_city"]==city and r["destination_tier"]==tier,"Destination lost during action")
        if agent=="finance":
            check(len(r["refunds"])==1 and len(r["payments"])==1 and r["refunds"][0]["status"]=="COMPLETED" and r["refunds"][0]["settlement"]=="CREDITED" and r["refunds"][0]["amount"]==r["amount"],"Refund ledger not reconciled")
        if agent=="logistics":
            check(r["shipment_status"]=="IN_TRANSIT" and r["shipment_reason"]=="RELEASED" and city in d["reply"],"Dispatch or city-aware reply failed")
            eta=(date.today()+timedelta(days=3 if tier=="Tier 1" else 5)).isoformat()
            check(r["shipment_eta"]==eta,"Tier-specific delivery ETA failed")
        if agent=="technical":check(r["retry_ready"] and not r["payments"] and not r["order_id"],"Technical repair charged without confirmation")
        f=c("POST","/api/customer/chat",{"checkout_id":ref,"ticket_id":tid,"message":follow})
        check(f.get("kind")=="followup" and f.get("ticket_id")==tid,"Follow-up did not reuse conversation")
        if agent=="logistics":check(city in f.get("reply","") and r["shipment_eta"] in f["reply"],"City-aware tracking follow-up failed")
        if agent=="technical":
            retry=c("POST","/api/customer/retry-checkout",{"checkout_id":ref})
            assert_backup(retry,durable,"Explicit checkout retry")
            again=c("POST","/api/customer/retry-checkout",{"checkout_id":ref})
            assert_backup(again,durable,"Idempotent checkout retry")
            updated=lookup(c,ref)
            check(retry.get("order_id")==again.get("order_id")==updated.get("order_id") and again.get("already_completed") and len(updated["payments"])==1 and updated["destination_city"]==city,"Retry was not idempotent or destination was lost")
        check(set(x["checkout_id"] for x in c("GET","/api/customer/orders")["orders"])==own[label],"Customer history not isolated")
        return tr,metrics
    for agent,outcome,action,first,second,follow in PAIRS:
        tr,cold=purchase(first,agent,outcome,action,follow)
        if tr.get("review_pending"):
            # Exercise the human approval gate with a scripted reviewer, after
            # verification above. A false verification flag must never save a learning.
            denied=emp("POST","/api/review/"+tr["ticket_id"],{"approve":True,"verified":False})
            check(denied.get("ok") is False and denied.get("status")=="pending","Unverified review was incorrectly accepted")
            approved=emp("POST","/api/review/"+tr["ticket_id"],{"approve":True,"verified":True,"promote_shared":False})
            check(approved.get("ok") is True and approved.get("status") in ("approved","approved_existing"),"Verified synthetic review failed for "+agent+"; do not retry uncertain write")
            assert_backup(approved,durable,"Approval")
            learned=approved.get("memory",{})
            status="newly_stored" if approved["status"]=="approved" else "existing_approved"
            if status=="newly_stored":
                audit=emp("GET","/api/memory")["records"]
                check(any(x.get("resolution_id")==learned.get("resolution_id") and x.get("verified_action")==learned.get("verified_action") for x in audit),"Approved learning audit missing")
        else:
            learned=tr.get("memory") or {};status="existing_approved"
        check(bool(learned.get("resolution_id")) and bool(learned.get("verified_action")) and learned.get("validation")=="approved","Approved action learning missing")
        if mode=="meko":check(bool(learned.get("provider_ref")),"Meko provider reference missing")
        # The saved learning contains a generic verified repair, never a
        # username, selected city or purchase-specific reference.
        encoded=json.dumps(learned)
        check(all(name not in encoded for name in names.values()) and first[1] not in encoded and second[1] not in encoded and tr["case_id"] not in encoded,"Customer-specific data leaked into shared learning")
        print("PASS: "+agent+" first customer "+first[0]+" / "+first[1]+"; "+json.dumps(cold,separators=(",",":"))+"; learning="+status+"; generalized verified outcome.",flush=True)
        # Allow indexing to settle without repeating any mutation. The next
        # independent customer must retrieve the exact approved outcome.
        if mode=="meko" and status=="newly_stored":time.sleep(4)
        repeated,warm=purchase(second,agent,outcome,action,follow)
        hit=repeated.get("memory") or {}
        check(warm["path"]=="memory" and warm["tokens"]==0 and hit.get("resolution_id")==learned["resolution_id"] and hit.get("verified_action")==learned["verified_action"],"Exact approved repair was not reused for "+agent)
        check(not repeated.get("review_pending"),"Repeat incorrectly queued duplicate learning")
        if mode=="meko":check(bool(hit.get("provider_ref")),"Repeat provider provenance missing")
        print("PASS: "+agent+" repeat customer "+second[0]+" / "+second[1]+"; "+json.dumps(warm,separators=(",",":"))+"; exact_resolution_reused=true; duplicate_learning=false.",flush=True)
    for label,name in names.items():
        c=customers[label]
        c("POST","/api/customer/logout")
        check(not c("GET","/api/customer/orders")["orders"],"Logout still exposes previous customer history")
        returning=new_client()
        returning("POST","/api/customer/session")
        check(returning("POST","/api/customer/enter",{"username":name}).get("role")=="customer","Returning login failed")
        check(set(x["checkout_id"] for x in returning("GET","/api/customer/orders")["orders"])==own[label],"Cross-session purchase history lost")
        check(tickets[label]<=set(x["ticket_id"] for x in returning("GET","/api/customer/history")["conversations"]),"Cross-session support history lost")
    if durable:check(emp("GET","/api/storage").get("state")=="synced","Final immediate backup not verified")
    print("PASS: all six journeys, different cities/products/customers, exact approved learning reuse, three returning histories and no cross-account exposure.",flush=True)

def live():
    check(bool(os.getenv("REVIEW_TOKEN")),"Protected reviewer credential missing")
    emp=live_client(True)
    cfg=emp("GET","/api/config")
    check(cfg.get("memory_mode")=="meko" and cfg.get("snapshot_enabled") and cfg.get("llm_configured"),"Live provider config mismatch")
    storage=emp("GET","/api/storage")
    count=storage.get("snapshots");used=storage.get("snapshot_bytes");budget=storage.get("snapshot_budget_bytes")
    check(type(count) is int and type(used) is int and type(budget) is int and storage.get("state")=="synced","Live backup unavailable")
    print(f"PASS: storage preflight snapshots={count}, bytes={used}, budget={budget}.",flush=True)
    # At most 23 changed snapshots, plus six maximum-size slots of headroom.
    # Keep previous backups and the employee/recovery reserve intact.
    if not storage.get("guest_writes_available") or used+29*900000>budget or count+29>storage["snapshot_limit"]:
        print("SKIP LIVE WRITES: insufficient conservative storage headroom; running same journey in isolated SQL with actual Meko instead.",flush=True)
        if os.getenv("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"],"a") as f:f.write("fallback=true\n")
        return
    p=emp("POST","/api/check")
    check(p.get("ok") is True and p.get("mode")=="meko" and p.get("llm_status")=="ok","Live Meko and Groq verification failed")
    run_suite(live_client,emp,"meko",True)
    if os.getenv("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"],"a") as f:f.write("fallback=false\n")

def isolated(mode):
    check(os.getenv("MEMORY_MODE")==mode and os.getenv("MEKO_SNAPSHOT_ENABLED")=="false","Unsafe isolated test configuration")
    if mode=="meko":check(all(os.getenv(k) for k in ("MEKO_API_KEY","MEKO_DATAPACK_ID","LLM_API_KEY","REVIEW_TOKEN")),"Protected Meko credentials missing")
    logging.disable(logging.CRITICAL)
    from fastapi.testclient import TestClient
    from buybuddy.app import create_app
    with tempfile.TemporaryDirectory() as tmp,contextlib.ExitStack() as stack:
        app=create_app(Path(tmp)/"customer-journey.sqlite")
        def client(employee=False):
            c=stack.enter_context(TestClient(app))
            def call(method,path,body=None,expected=200):
                r=c.request(method,path,json=body,headers={"X-Review-Token":os.environ["REVIEW_TOKEN"]} if employee else {})
                check(r.status_code==expected,"HTTP "+str(r.status_code)+" for "+path.split("/api/review/")[0])
                return r.json()
            return call
        if mode=="meko":
            p=client(True)("POST","/api/check")
            check(p.get("ok") is True and p.get("llm_status")=="ok","Isolated actual provider check failed")
        run_suite(client,client(True),mode,False)

if __name__=="__main__":
    try:
        if "--isolated" in sys.argv:isolated("meko")
        elif "--local" in sys.argv:isolated("local")
        else:live()
    except CheckFailure as exc:raise SystemExit("FAIL: "+str(exc)) from None
    except Exception:raise SystemExit("FAIL: unexpected journey verification failure; no automatic mutation retry.") from None
