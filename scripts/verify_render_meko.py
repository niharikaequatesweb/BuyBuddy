"""Protected post-deploy check, only emits bounded status and synthetic checkout ID."""
import json
import os
import re
import sys
from urllib.request import Request, build_opener, HTTPRedirectHandler, HTTPCookieProcessor
from http.cookiejar import CookieJar
from urllib.error import HTTPError
from pathlib import Path
import time
import uuid

BASE="https://buybuddy-niharika-demo.onrender.com"
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def request(method,path,data=None):
    req=Request(BASE+path,method=method,headers={"Content-Type":"application/json",
         "X-Review-Token":os.environ["REVIEW_TOKEN"],"User-Agent":"BuyBuddy-protected-check/1.0"},
         data=json.dumps(data).encode() if data is not None else None)
    try:
        with build_opener(NoRedirect()).open(req,timeout=85) as response:
            return json.loads(response.read())
    except HTTPError as exc:
        raise RuntimeError("Live endpoint returned HTTP "+str(exc.code)) from None
    except Exception:
        raise RuntimeError("Live endpoint connection or response failed") from None

def check(condition,stage):
    if not condition:raise RuntimeError(stage)

def main():
    lines=Path("docs/niharika-render-request.txt").read_text().splitlines()
    mode=lines[0]
    check(bool(os.environ.get("REVIEW_TOKEN")),"Missing protected reviewer secret")
    cfg=request("GET","/api/config")
    check(cfg.get("memory_mode")=="meko" and cfg.get("llm_configured") is True and cfg.get("snapshot_enabled") is True and cfg.get("operational_backend")=="sqlite","Live configuration mismatch")
    print("PASS: live Meko mode, LLM configuration, SQLite and snapshots enabled.")
    if mode=="verify-benchmark-dashboard":
        expected=json.loads(Path("data/benchmarks/meko-benchmark.json").read_text())
        # The workflow can start before Render finishes deploying the verified commit.
        for attempt in range(60):
            try:
                received=request("GET","/api/benchmark")
                if received.get("available") and received.get("report")==expected: break
            except RuntimeError:
                pass
            time.sleep(10)
        else: raise RuntimeError("Exact measured report was not available on the live service")
        s=expected["summary"]
        check(expected["complete"] and expected["mode"]=="meko" and s["tickets"]==36 and s["repeat_exact"]==21 and s["cross_agent"]>0 and s["human_escalations"]>0,"Benchmark evidence mismatch")
        try:
            with build_opener(NoRedirect()).open(Request(BASE+"/api/benchmark",headers={"User-Agent":"BuyBuddy-protected-check/1.0"}),timeout=85):
                raise RuntimeError("Anonymous benchmark access was not blocked")
        except HTTPError as exc:
            check(exc.code==403,"Anonymous benchmark status not 403")
        storage=request("GET","/api/storage")
        check(storage.get("state")=="synced" and bool(storage.get("latest_hash")),"Live Meko storage not verified after deploy")
        print("PASS: exact 36-ticket Meko report served to employee, anonymous access denied, live Meko backup synced.")
        print("PASS: "+str(s["repeat_exact"])+" exact repeats; "+str(s["cross_agent"])+" cross-agent repeats; "+str(s["human_escalations"])+" human escalation cases; benchmark run "+expected["workflow_run"]+".")
        return
    if mode=="verify-customer-city":
        storage=request("GET","/api/storage")
        check(storage.get("state")=="synced" and storage.get("guest_writes_available") is True and storage.get("snapshot_bytes",float("inf"))+9*900000<storage.get("snapshot_budget_bytes",0),"Storage capacity or live backup not verified; no synthetic writes attempted")
        print("PASS: live verified backup and bounded storage capacity.")
        providers=request("POST","/api/check")
        check(providers.get("ok") is True and providers.get("mode")=="meko" and providers.get("llm_status")=="ok","Live provider connection failed")
        print("PASS: actual live Meko and Groq connection.")
        def shopper():
            opener=build_opener(NoRedirect(),HTTPCookieProcessor(CookieJar()))
            def call(method,path,body=None,expected=200):
                req=Request(BASE+path,method=method,headers={"Content-Type":"application/json","User-Agent":"BuyBuddy-city-check/1.0"},data=json.dumps(body).encode() if body is not None else None)
                try:
                    with opener.open(req,timeout=120) as resp:
                        check(resp.status==expected,"Unexpected customer status")
                        return json.loads(resp.read())
                except HTTPError as exc:
                    check(exc.code==expected,"Unexpected customer endpoint HTTP "+str(exc.code))
                    return {}
            check(call("POST","/api/customer/session").get("role")=="guest","Guest session failed")
            return call
        a,b=shopper(),shopper()
        city="Jodhpur"
        cart={"items":[{"product_id":"P-001","quantity":1}],"outcome":"delivery_issue","city":city}
        a("POST","/api/customer/checkout",cart,expected=403)
        groups=a("GET","/api/customer/cities")["groups"]
        check(any(city in x["cities"] and x["tier"]=="Tier 2" for x in groups),"City catalog not deployed")
        username="verify_"+uuid.uuid4().hex[:10]
        created=a("POST","/api/customer/enter",{"username":username})
        check(created.get("role")=="customer" and created.get("backup",{}).get("state")=="verified","Username account creation or backup failed")
        a("POST","/api/customer/checkout",{**cart,"city":"Unsupported"},expected=400)
        purchase=a("POST","/api/customer/checkout",cart)
        ref=purchase["checkout_id"]
        check(purchase.get("backup",{}).get("state")=="verified","Checkout backup failed")
        reply=a("POST","/api/customer/chat",{"checkout_id":ref,"message":"Why hasn't my parcel shipped?"})
        check(reply.get("saved") is True and reply.get("corrective_action",{}).get("type")=="release_dispatch" and city in reply.get("reply",""),"City-aware corrective action failed")
        row=next((x for x in request("GET","/api/investigations") if x["ticket_id"]==reply["ticket_id"]),{})
        check(row.get("agent")=="logistics" and row.get("metrics",{}).get("memory_mode")=="meko" and row.get("path") in ("memory","first_time"),"Live Meko investigation failed")
        check(not b("GET","/api/customer/orders")["orders"],"Guest customer order isolation failed")
        a("POST","/api/customer/logout")
        check(not a("GET","/api/customer/orders")["orders"],"Logout isolation failed")
        check(b("POST","/api/customer/enter",{"username":username}).get("role")=="customer","Returning username sign-in failed")
        order=next((r for r in b("GET","/api/customer/orders")["orders"] if r["checkout_id"]==ref),{})
        check(order.get("destination_city")==city and order.get("destination_tier")=="Tier 2" and order.get("shipment_status")=="IN_TRANSIT" and bool(order.get("shipment_eta")),"Returning customer destination/order history failed")
        check(any(x["ticket_id"]==reply["ticket_id"] for x in b("GET","/api/customer/history")["conversations"]),"Returning customer support history failed")
        check(request("GET","/api/storage").get("state")=="synced","Final verified backup missing")
        print("PASS: guest checkout denied, passwordless customer account restored in second session, city allowlist, Logistics repair, city/ETA and saved order/support history verified.")
        print("PASS: live Meko "+row["path"]+"; verified immediate backups; no learning approval performed.")
        return
    if mode=="verify-support-isolated":
        storage=request("GET","/api/storage")
        count=storage.get("snapshots")
        check(storage.get("state")=="synced" and bool(storage.get("latest_hash")) and type(count) is int,"Live Meko storage not verified")
        print("PASS: live Meko backup synced; snapshots="+str(count)+", guest writes available="+str(storage.get("guest_writes_available"))+".")
        providers=request("POST","/api/check")
        check(providers.get("ok") is True and providers.get("mode")=="meko" and providers.get("llm_status")=="ok","Live Meko or Groq connection failed")
        print("PASS: deployed service has actual Meko read and verified Groq model response.")
        print("PASS: protected read-only live checks completed; corrective-action test runs on isolated data.")
        return
    if mode=="verify-support-actions":
        # Only synthetic user-owned checkouts, never payment/carrier APIs.
        storage=request("GET","/api/storage")
        count=storage.get("snapshots")
        check(type(count) is int and storage.get("guest_writes_available") is True and storage.get("snapshot_bytes",float("inf"))+15*900000<=storage.get("snapshot_budget_bytes",0),"Free demo snapshot capacity insufficient for three synthetic action tests; no writes performed")
        print("PASS: sufficient bounded free snapshot capacity.")
        providers=request("POST","/api/check")
        check(providers.get("ok") is True and providers.get("mode")=="meko" and providers.get("llm_status")=="ok","Live Meko or Groq connection failed")
        print("PASS: actual live Meko read and Groq model call.")
        for scenario,agent,action,question,follow in (
            ("refund_issue","finance","reconcile_refund","I've been waiting for my money back","When will I get my refund?"),
            ("delivery_issue","logistics","release_dispatch","My parcel hasn't shipped yet","When will it arrive?"),
            ("technical_issue","technical","repair_checkout","Checkout keeps giving me a 502 error","Can I try again?")):
            jar=CookieJar();opener=build_opener(NoRedirect(),HTTPCookieProcessor(jar))
            def guest(method,path,body=None):
                req=Request(BASE+path,method=method,headers={"Content-Type":"application/json","User-Agent":"BuyBuddy-support-check/1.0"},data=json.dumps(body).encode() if body is not None else None)
                try:
                    with opener.open(req,timeout=120) as resp:return json.loads(resp.read())
                except HTTPError as exc:raise RuntimeError("Synthetic support endpoint returned HTTP "+str(exc.code)+" for "+agent) from None
            check(guest("POST","/api/customer/session").get("role")=="guest","Guest session failed")
            check(guest("POST","/api/customer/enter",{"username":"verify_"+uuid.uuid4().hex[:10]}).get("role")=="customer","Customer login failed")
            c=guest("POST","/api/customer/checkout",{"items":[{"product_id":"P-001","quantity":1}],"outcome":scenario,"city":"Jaipur"})
            ref=c.get("checkout_id","")
            check(re.fullmatch(r"CHK-[A-F0-9]{12}",ref) and c.get("backup",{}).get("state")=="verified",agent+" checkout backup not verified")
            d=guest("POST","/api/customer/chat",{"checkout_id":ref,"message":question})
            tid=d.get("ticket_id","")
            check(re.fullmatch(r"[a-f0-9]{12}",tid) and d.get("saved") is True and d.get("corrective_action",{}).get("type")==action,agent+" action or durable backup failed")
            row=next((x for x in request("GET","/api/investigations") if x["ticket_id"]==tid),{})
            m=row.get("metrics",{})
            check(row.get("agent")==agent and m.get("memory_mode")=="meko" and m.get("action_completed") is True and row.get("path") in ("memory","first_time"),agent+" Meko investigation not verified")
            if row["path"]=="memory":
                check(m.get("tokens")==0 and bool((row.get("memory") or {}).get("resolution_id")),agent+" memory reuse not verified")
            else:
                check(m.get("llm_status")=="ok",agent+" cold LLM decision was not verified")
            def purchase():
                return next((x for x in guest("GET","/api/customer/orders")["orders"] if x["checkout_id"]==ref),{})
            r=purchase()
            if agent=="finance":check(len(r.get("payments",[]))==1 and r["refunds"][0]["status"]=="COMPLETED" and r["refunds"][0]["settlement"]=="CREDITED","Refund ledger state not verified")
            if agent=="logistics":check(r.get("shipment_status")=="IN_TRANSIT" and bool(r.get("shipment_eta")),"Dispatch or ETA not verified")
            if agent=="technical":check(r.get("retry_ready") is True and not r.get("payments") and not r.get("order_id"),"Checkout health or no-charge guarantee not verified")
            before=request("GET","/api/storage").get("latest_hash")
            f=guest("POST","/api/customer/chat",{"checkout_id":ref,"ticket_id":tid,"message":follow})
            check(f.get("kind")=="followup" and f.get("ticket_id")==tid and request("GET","/api/storage").get("latest_hash")==before,agent+" contextual follow-up created a redundant write")
            if agent=="technical":
                retry=guest("POST","/api/customer/retry-checkout",{"checkout_id":ref})
                r=purchase()
                check(retry.get("backup",{}).get("state")=="verified" and retry.get("order_id")==r.get("order_id") and len(r.get("payments",[]))==1,"Explicit retry or no-double-charge guarantee not verified")
            print("PASS: "+agent+" "+action+"; Meko "+row["path"]+"; tokens="+str(m.get("tokens"))+"; steps="+str(m.get("steps"))+"; elapsed_ms="+str(m.get("elapsed_ms"))+"; verified action, follow-up and snapshot.",flush=True)
        check(request("GET","/api/storage").get("state")=="synced","Final backup not verified")
        print("PASS: all three live agents, actual Meko search, current purchase state, and immediate cloud backups; no automatic learning approvals.")
        return
    if mode=="verify-repair":
        # Read-only verification of the checkout already repaired in the live browser.
        ref=lines[1]
        check(bool(re.fullmatch(r"CHK-[A-F0-9]{12}",ref)),"Invalid synthetic purchase reference")
        row=next((x for x in request("GET","/api/investigations") if x["case_id"]==ref and x.get("corrective_action")),{})
        receipt=row.get("corrective_action",{})
        check(receipt.get("action_type")=="restore_paid_order" and receipt.get("order_id")=="ORD-"+ref[4:],"Persisted repair receipt missing")
        check(row.get("metrics",{}).get("memory_mode")=="meko" and row.get("metrics",{}).get("action_completed") is True,"Live Meko investigation or action missing")
        check(row.get("path") in ("memory","first_time"),"Memory search was not successful")
        if row.get("path")=="memory":
            check(row.get("metrics",{}).get("tokens")==0 and bool(row.get("memory",{}).get("resolution_id")),"Live memory reuse was not verified")
            print("PASS: the repair reused an approved Meko learning with zero model tokens.")
        else:
            print("PASS: live Meko search succeeded before a first-time repair.")
        data=request("GET","/api/orders?q="+ref)
        check(data.get("total")==1 and data["records"][0]["order_id"]==receipt["order_id"],"Current recovered order not found")
        storage=request("GET","/api/storage")
        check(storage.get("state")=="synced" and bool(storage.get("latest_hash")),"Meko backup not verified")
        print("PASS: actual synthetic corrective action, current order and latest Meko snapshot verified; no additional writes.")
        print("Human review state: "+str(row.get("review_state") or "not required"))
        return
    if mode in ("verify-customer","verify-customer-restored"):
        if mode=="verify-customer-restored":
            ref,tid=lines[1:3]
            check(bool(re.fullmatch(r"CHK-[A-F0-9]{12}",ref)) and bool(re.fullmatch(r"[a-f0-9]{12}",tid)),"Invalid recovery references")
            check(request("GET","/api/storage").get("restored") is True,"Startup restore not confirmed")
            data=request("GET","/api/orders?q="+ref)
            check(data.get("total")==1 and data["records"][0]["amount"]==2499,"Guest checkout missing after restore")
            ticket=next((x for x in request("GET","/api/investigations") if x["ticket_id"]==tid),{})
            check(ticket.get("customer_session") and ticket.get("customer_feedback"),"Guest ticket or feedback missing after restore")
            print("PASS: live redeploy recovered guest-owned checkout and support feedback.")
            return
        def guest():
            jar=CookieJar();opener=build_opener(NoRedirect(),HTTPCookieProcessor(jar))
            def call(method,path,body=None,expected=200):
                req=Request(BASE+path,method=method,headers={"Content-Type":"application/json","User-Agent":"BuyBuddy-guest-check/1.0"},data=json.dumps(body).encode() if body is not None else None)
                try:
                    with opener.open(req,timeout=85) as resp:
                        check(resp.status==expected,"Unexpected guest response")
                        return json.loads(resp.read())
                except HTTPError as e:
                    check(e.code==expected,"Unexpected guest HTTP "+str(e.code))
                    return {}
            check(call("POST","/api/customer/session").get("role")=="guest","Guest session unavailable")
            check(any(c.secure and c.has_nonstandard_attr("HttpOnly") for c in jar),"Secure guest cookie not observed")
            return call
        a,b=guest(),guest()
        a("GET","/api/investigations",expected=403)
        a("GET","/api/orders",expected=403)
        a("POST","/api/chat",{"message":"BB-1001"},expected=403)
        print("PASS: guest cannot access employee operations; no reviewer token required for guest session.")
        a("POST","/api/customer/enter",{"username":"verify_"+uuid.uuid4().hex[:10]})
        cart=a("POST","/api/customer/checkout",{"items":[{"product_id":"P-001","quantity":1}],"outcome":"payment_issue","city":"Jaipur"})
        ref=cart.get("checkout_id","")
        check(re.fullmatch(r"CHK-[A-F0-9]{12}",ref) and cart.get("backup",{}).get("state")=="verified","Guest checkout backup not verified")
        check(any(r["checkout_id"]==ref for r in a("GET","/api/customer/orders")["orders"]),"Guest checkout missing")
        check(all(r["checkout_id"]!=ref for r in b("GET","/api/customer/orders")["orders"]),"Cross-guest order exposure")
        b("POST","/api/customer/chat",{"message":"check my order","checkout_id":ref},expected=404)
        print("PASS: guest checkout immediately backed up; order scoped to its owner.")
        result=a("POST","/api/customer/chat",{"message":"Payment deducted but no order","checkout_id":ref})
        tid=result.get("ticket_id","")
        check(bool(re.fullmatch(r"[a-f0-9]{12}",tid)) and result.get("saved") is True and result.get("corrective_action",{}).get("status")=="completed","Guest support response not verified")
        check(not any(k in result for k in ("events","memory","operational","metrics","customer_session")),"Internal fields leaked")
        repaired=next((r for r in a("GET","/api/customer/orders")["orders"] if r["checkout_id"]==ref),{})
        check(repaired.get("order_id")==result["corrective_action"]["order_id"] and len(repaired.get("payments",[]))==1,"No duplicate charge and restored order must be verified")
        row=next((r for r in request("GET","/api/investigations") if r["ticket_id"]==tid),{})
        check(row.get("path")=="memory" and row.get("metrics",{}).get("tokens")==0,"Live guest Meko reuse not verified")
        print("PASS: guest chatbot used live Meko memory and returned only customer-facing details.")
        feedback=a("POST","/api/customer/chat",{"message":"not helpful, human please","checkout_id":ref,"ticket_id":tid})
        check(feedback.get("feedback_recorded") is True and feedback.get("saved") is True,"Guest feedback not verified")
        check(any(r["ticket_id"]==tid for r in a("GET","/api/customer/history")["conversations"]),"Guest history missing")
        check(not b("GET","/api/customer/history")["conversations"],"Guest histories not isolated")
        print("PASS: customer handoff and conversation history persisted; separate guest cannot read them.")
        print("Synthetic checkout reference: "+ref)
        print("Synthetic ticket reference: "+tid)
        return
    if mode in ("verify-immediate","verify-immediate-restored"):
        check(cfg.get("immediate_backups") is True,"Immediate backup mode not active")
        if mode=="verify-immediate-restored":
            ref,tid=lines[1:3]
            check(bool(re.fullmatch(r"CHK-[A-F0-9]{12}",ref)) and bool(re.fullmatch(r"[a-f0-9]{12}",tid)),"Invalid recovery references")
            storage=request("GET","/api/storage")
            check(storage.get("restored") is True,"Live startup did not report restoration")
            order=request("GET","/api/orders?q="+ref)
            check(order.get("total")==1 and order["records"][0]["amount"]==2499,"Restored checkout missing")
            rows=request("GET","/api/investigations")
            row=next((r for r in rows if r["ticket_id"]==tid),{})
            check(row.get("review_state")=="rejected" and bool(row.get("customer_feedback")),"Restored investigation, feedback or review missing")
            print("PASS: live redeploy recovered checkout, investigation, feedback and review without manual sync.")
            return
        latest=request("GET","/api/storage").get("latest_hash")
        def mutation(path,body):
            nonlocal latest
            data=request("POST",path,body)
            check(data.get("backup",{}).get("state")=="verified","Immediate backup was not verified for "+path)
            status=request("GET","/api/storage")
            digest=status.get("latest_hash")
            check(status.get("state")=="synced" and bool(digest) and digest!=latest,"Expected a changed verified cloud backup")
            latest=digest
            return data
        cart=mutation("/api/checkout/simulate",{"items":[{"product_id":"P-001","quantity":1}]})
        ref=cart["checkout_id"]
        check(bool(re.fullmatch(r"CHK-[A-F0-9]{12}",ref)) and cart["amount"]==2499,"Checkout mismatch")
        print("PASS: immediate verified checkout backup, no manual sync.")
        case=mutation("/api/chat",{"message":"BB-6001","category":"finance"})
        tid=case["ticket_id"]
        check(case.get("review_pending") and bool(re.fullmatch(r"[a-f0-9]{12}",tid)),"Expected a synthetic human-review ticket")
        print("PASS: immediate verified investigation and metrics backup.")
        feedback=mutation("/api/chat",{"message":"not helpful, human please","active_case":case["case_id"],"active_ticket":tid,"customer_view":True})
        check(feedback.get("feedback_recorded") is True,"Customer feedback not recorded")
        print("PASS: immediate verified customer feedback backup.")
        review=mutation("/api/review/"+tid,{"approve":False})
        check(review.get("status")=="rejected","Synthetic review rejection not saved")
        print("PASS: immediate verified human review decision backup.")
        print("Synthetic checkout reference: "+ref)
        print("Synthetic ticket reference: "+tid)
        return
    if mode=="verify-restored":
        ref=lines[1]
        check(bool(re.fullmatch(r"CHK-[A-F0-9]{12}",ref)),"Invalid synthetic reference")
        storage=request("GET","/api/storage")
        check(storage.get("restored") is True,"Live startup did not report restoration")
        data=request("GET","/api/orders?q="+ref)
        check(data.get("total")==1 and data["records"][0]["checkout_id"]==ref and data["records"][0]["amount"]==2499,"Restored checkout missing or mismatched")
        print("PASS: live redeploy restored the exact synthetic checkout from Meko.")
        return
    check(mode=="verify","Unexpected verification mode")
    providers=request("POST","/api/check")
    check(providers.get("ok") is True and providers.get("mode")=="meko" and providers.get("llm_status")=="ok","Live Meko or Groq connection failed")
    print("PASS: actual live Meko read and Groq model call.")
    for case,agent in (("BB-1002","technical"),("BB-7002","logistics")):
        result=request("POST","/api/chat",{"message":"synthetic "+case,"category":agent})
        check(result.get("path")=="memory" and result.get("agent")==agent and result.get("memory",{}).get("source_agent")=="finance"
              and result["metrics"]["tokens"]==0 and result["operational"]["valid"],"Live shared memory reuse not verified for "+case)
        print("PASS: "+case+" Finance → "+agent+", current SQL evidence, zero model tokens.")
    cart=request("POST","/api/checkout/simulate",{"items":[{"product_id":"P-001","quantity":1}]})
    ref=cart.get("checkout_id","")
    check(re.fullmatch(r"CHK-[A-F0-9]{12}",ref) and cart.get("amount")==2499,"Live synthetic checkout invalid")
    status=request("POST","/api/storage/sync")
    check(status.get("state")=="synced" and bool(status.get("latest_hash")),"Live snapshot sync not confirmed")
    print("PASS: live synthetic checkout and verified Meko snapshot upload.")
    print("Synthetic checkout reference: "+ref)

if __name__=="__main__":
    try:main()
    except Exception as exc:
        # Only locally generated RuntimeError stage labels, no remote body or traceback.
        raise SystemExit("FAIL: "+str(exc) if type(exc) is RuntimeError else "FAIL: unexpected live verification failure") from None
