"""One-release protected Render deploy; existing free service and env only.
No credentials, request bodies, snapshot digests, or provider response bodies logged.
"""
import json
import os
import re
import time
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError

REPO="niharikaequatesweb/BuyBuddy"
BRANCH="integration/hackathon-unified"
SERVICE="srv-dcj34t0n74is73ageq00"
WORKSPACE="tea-d268k6fdiees738q3l9g"
API="https://api.render.com/v1/services/"+SERVICE
SITE="https://buybuddy-niharika-demo.onrender.com"
OLD_BRANCH="feature_niharika"

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

opener=build_opener(NoRedirect())
def call(base,path,method="GET",body=None,headers=None,expected=(200,),timeout=45,parse=True):
    req=Request(base+path,method=method,headers={"Accept":"application/json","User-Agent":"BuyBuddy-Unified-Release/1.0",**(headers or {}),**({"Content-Type":"application/json"} if body is not None else {})},data=json.dumps(body).encode() if body is not None else None)
    try:
        with opener.open(req,timeout=timeout) as response:
            if response.status not in expected:raise RuntimeError("Unexpected HTTP "+str(response.status))
            data=response.read()
            return json.loads(data) if parse else data
    except HTTPError as exc:
        raise RuntimeError("HTTP "+str(exc.code)+" on "+path) from None
    except (OSError,ValueError):
        raise RuntimeError("Connection or response error on "+path) from None

def require(condition,message):
    if not condition:raise RuntimeError(message)

def api(path="",method="GET",body=None,expected=(200,)):
    return call(API,path,method,body,{"Authorization":"Bearer "+os.environ["RENDER_API_KEY"]},expected)

def public(path,method="GET",protected=False,body=None,parse=True,timeout=60):
    return call(SITE,path,method,body,{"X-Review-Token":os.environ["REVIEW_TOKEN"]} if protected else {},timeout=timeout,parse=parse)

def check_identity(s,branches):
    require(s.get("id")==SERVICE and s.get("ownerId")==WORKSPACE and s.get("name")=="buybuddy-niharika-demo" and s.get("repo")=="https://github.com/"+REPO and s.get("branch") in branches and s.get("serviceDetails",{}).get("plan")=="free" and s.get("serviceDetails",{}).get("runtime")=="docker" and s.get("autoDeployTrigger")=="off","Wrong service/branch/plan or automatic deployment enabled")

def ready_config():
    for i in range(6):
        try:
            c=public("/api/config",timeout=45)
            require(c.get("memory_mode")=="meko" and c.get("snapshot_enabled") and c.get("immediate_backups") and c.get("llm_configured"),"Live storage or LLM configuration is not active")
            return c
        except RuntimeError:
            if i==5:raise
            time.sleep(15)

def verified_storage():
    for i in range(8):
        s=public("/api/storage",protected=True)
        if s.get("state")=="synced" and s.get("latest_hash") and s.get("namespace")=="buybuddy-niharika":return s
        if i==0:print("Awaiting verified Meko backup (no reset or deletion).",flush=True)
        time.sleep(10)
    raise RuntimeError("Meko backup not verified; stop without replacing state.")

def main():
    require(os.getenv("GITHUB_REPOSITORY")==REPO and os.getenv("GITHUB_REF")=="refs/heads/"+BRANCH,"Wrong GitHub source")
    sha=os.getenv("GITHUB_SHA","")
    require(bool(re.fullmatch(r"[0-9a-f]{40}",sha)),"Missing exact commit")
    require(bool(os.getenv("RENDER_API_KEY","").strip() and os.getenv("REVIEW_TOKEN","").strip()),"Missing protected Render or reviewer credential; no settings changed")
    service=api()
    check_identity(service,{OLD_BRANCH,BRANCH})
    prior_branch=service["branch"]
    deploys=api("/deploys?limit=10")
    require(isinstance(deploys,list),"Could not read deploy history")
    previous=next((x.get("deploy",x) for x in deploys if x.get("deploy",x).get("status")=="live"),None)
    require(bool(previous),"No known live deployment; no settings changed")
    print("PASS existing free Docker service and live revision verified.",flush=True)
    ready_config()
    storage=verified_storage()
    # A fresh checkpoint is required before the ephemeral instance is replaced.
    synced=public("/api/storage/sync",method="POST",protected=True,timeout=90)
    require(synced.get("state")=="synced" and synced.get("latest_hash"),"Fresh snapshot did not verify. No deploy.")
    print("PASS existing Meko snapshot verified; no credentials/settings changed.",flush=True)
    changed=prior_branch!=BRANCH
    if changed:
        updated=api("",method="PATCH",body={"branch":BRANCH,"autoDeployTrigger":"off"})
        check_identity(updated,{BRANCH})
    try:
        deployment=api("/deploys",method="POST",body={"commitId":sha,"clearCache":"do_not_clear"},expected=(201,202))
    except RuntimeError:
        # A transport failure may mean a deploy was accepted. Don't issue another.
        print("Render trigger outcome uncertain; inspect deploy history before retrying.",flush=True)
        raise
    deploy_id=deployment.get("id")
    require(isinstance(deploy_id,str) and deploy_id.startswith("dep-"),"No valid deploy ID; inspect Render")
    print("Render accepted deployment "+deploy_id,flush=True)
    for _ in range(80):
        d=api("/deploys/"+deploy_id)
        state=d.get("status")
        if state=="live":
            require(d.get("commit",{}).get("id")==sha,"Wrong deployed revision")
            break
        if state in {"build_failed","update_failed","pre_deploy_failed","canceled","deactivated","failed"}:
            if changed:
                restored=api("",method="PATCH",body={"branch":prior_branch,"autoDeployTrigger":"off"})
                check_identity(restored,{prior_branch})
            raise RuntimeError("Render deployment ended "+state+"; no data rollback attempted")
        time.sleep(10)
    else:raise RuntimeError("Deployment still pending; inspect Render before retrying")
    ready_config()
    for path in ("/","/employee","/logistics"):
        require(bool(public(path,parse=False)),"Empty UI route "+path)
    require(bool(public("/api/products")),"Catalog unavailable")
    summary=public("/api/logistics/summary",protected=True)
    require(summary.get("simulated") and type(summary.get("total")) is int,"Logistics summary unavailable")
    report=public("/api/benchmark",protected=True)
    require(report.get("available") is True,"Historical benchmark report unavailable")
    try:public("/api/logistics/summary")
    except RuntimeError as exc:require("HTTP 403" in str(exc),"Unexpected anonymous response")
    else:raise RuntimeError("Employee endpoint unexpectedly public")
    verified_storage()
    print("PASS exact unified commit live; storefront, employee workspace, logistics, catalog, benchmark and Meko snapshot verified.",flush=True)
    check=public("/api/check",method="POST",protected=True,timeout=90)
    print("Live provider check: memory mode "+str(check.get("mode","unknown"))+", LLM status "+str(check.get("llm_status","unknown")),flush=True)
    require(check.get("llm_status")=="ok","Live LLM verification did not pass; inspect service")

if __name__=="__main__":
    try:main()
    except RuntimeError as exc:raise SystemExit(str(exc)) from None
