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
        cart=a("POST","/api/customer/checkout",{"items":[{"product_id":"P-001","quantity":1}],"outcome":"payment_issue"})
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
