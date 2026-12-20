"""Exercise the deployed support code with real Meko/Groq and isolated SQL.

Never approve or write a learning; never upload a production/demo snapshot.
Only emit fixed stage labels and bounded numeric measurements.
"""
import contextlib
import io
import logging
import os
from pathlib import Path
import tempfile

class CheckFailure(Exception):pass

def require(condition, stage):
    if not condition:raise CheckFailure(stage)

def verify():
    require(all(os.getenv(k) for k in ("MEKO_API_KEY","MEKO_DATAPACK_ID","LLM_API_KEY","REVIEW_TOKEN")),"Protected credentials missing")
    require(os.getenv("MEMORY_MODE")=="meko" and os.getenv("MEKO_SNAPSHOT_ENABLED")=="false","Unsafe test configuration")
    logging.disable(logging.CRITICAL)
    from fastapi.testclient import TestClient
    from buybuddy.app import create_app
    result=[]
    with tempfile.TemporaryDirectory() as tmp:
        app=create_app(Path(tmp)/"isolated.sqlite")
        require(app.state.engine.memory.mode=="meko","Real Meko adapter was not configured")
        headers={"X-Review-Token":os.environ["REVIEW_TOKEN"]}
        for outcome,agent,action,message,follow in (
            ("refund_issue","finance","reconcile_refund","I've been waiting for my money back","When will I get my refund?"),
            ("delivery_issue","logistics","release_dispatch","My parcel hasn't shipped yet","When will it arrive?"),
            ("technical_issue","technical","repair_checkout","Checkout keeps giving me a 502 error","Can I try again?")):
            with TestClient(app) as c:
                def call(method,url,body=None,employee=False):
                    r=c.request(method,url,json=body,headers=headers if employee else {})
                    require(r.status_code==200,agent+" endpoint failed: "+str(r.status_code))
                    return r.json()
                require(call("POST","/api/customer/session")["role"]=="guest","Guest session missing")
                require(call("POST","/api/customer/enter",{"username":"isolated_"+agent})["role"]=="customer","Customer login failed")
                cart=call("POST","/api/customer/checkout",{"items":[{"product_id":"P-001","quantity":1}],"outcome":outcome,"city":"Jaipur"})
                ref=cart["checkout_id"]
                reply=call("POST","/api/customer/chat",{"checkout_id":ref,"message":message})
                require(reply.get("corrective_action",{}).get("type")==action,agent+" corrective action not verified")
                tid=reply["ticket_id"]
                trace=next((x for x in call("GET","/api/investigations",employee=True) if x["ticket_id"]==tid),{})
                m=trace.get("metrics",{})
                require(trace.get("agent")==agent and m.get("memory_mode")=="meko" and m.get("action_completed") is True and trace.get("path") in ("first_time","memory"),agent+" actual Meko search or action not verified")
                if trace["path"]=="memory":
                    require(m.get("tokens")==0 and bool((trace.get("memory") or {}).get("resolution_id")),agent+" warm reuse not verified")
                else:
                    require(m.get("llm_status")=="ok",agent+" real Groq decision not verified")
                def order():return next(x for x in call("GET","/api/customer/orders")["orders"] if x["checkout_id"]==ref)
                r=order()
                if agent=="finance":require(len(r["payments"])==1 and r["refunds"][0]["status"]=="COMPLETED" and r["refunds"][0]["settlement"]=="CREDITED","Finance refund state failed")
                if agent=="logistics":require(r["shipment_status"]=="IN_TRANSIT" and bool(r.get("shipment_eta")),"Logistics dispatch state failed")
                if agent=="technical":require(r["retry_ready"] and not r["payments"] and not r["order_id"],"Technical no-charge state failed")
                f=call("POST","/api/customer/chat",{"checkout_id":ref,"ticket_id":tid,"message":follow})
                require(f.get("kind")=="followup" and f.get("ticket_id")==tid,"Contextual follow-up did not reuse investigation")
                if agent=="technical":
                    retry=call("POST","/api/customer/retry-checkout",{"checkout_id":ref})
                    again=call("POST","/api/customer/retry-checkout",{"checkout_id":ref})
                    require(retry["order_id"]==again["order_id"]==order()["order_id"] and again["already_completed"] and len(order()["payments"])==1,"Technical retry idempotency failed")
                tokens=m.get("tokens");steps=m.get("steps");ms=m.get("elapsed_ms")
                require((tokens is None or type(tokens) is int and tokens>=0) and type(steps) is int and steps>0 and type(ms) in (float,int) and 0<=ms<1000000,"Invalid trace measurements")
                result.append(f"PASS: {agent} {action}; real Meko {trace['path']}; tokens={tokens}; steps={steps}; elapsed_ms={ms}; verified database action and follow-up.")
    return result

if __name__=="__main__":
    try:
        # Suppress dependency logs and any provider payloads; no exception traceback.
        with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            report=verify()
        for row in report:print(row)
        print("PASS: all three agents with actual Meko and Groq in isolated customer data; no live snapshot uploads or learning approvals.")
    except CheckFailure as exc:
        # Only our own stage labels are emitted; generic third-party exceptions are suppressed.
        print("FAIL: "+str(exc))
        raise SystemExit(1) from None
    except Exception:
        raise SystemExit("FAIL: unexpected isolated verification error.") from None
