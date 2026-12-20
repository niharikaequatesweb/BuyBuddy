"""Protected post-deploy check, only emits bounded status and synthetic checkout ID."""
import json
import os
import re
import sys
from urllib.request import Request, build_opener, HTTPRedirectHandler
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
