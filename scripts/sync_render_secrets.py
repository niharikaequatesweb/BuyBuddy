"""One-time protected GitHub-to-Render sync. Never print request/response bodies."""
import json
import os
from urllib.error import HTTPError
from urllib.request import Request, build_opener, HTTPRedirectHandler

SERVICE="srv-dcj34t0n74is73ageq00"
BASE="https://api.render.com/v1/services/"+SERVICE
EXPECTED={"name":"buybuddy-niharika-demo","branch":"feature_niharika","repo":"https://github.com/niharikaequatesweb/BuyBuddy"}
SECRET_NAMES=("MEKO_API_KEY","MEKO_DATAPACK_ID","LLM_API_KEY","REVIEW_TOKEN")
CONFIG={"MEMORY_MODE":"meko","MEKO_URL":"https://mcp.mekodata.ai/mcp",
        "LLM_BASE_URL":"https://api.groq.com/openai/v1","LLM_MODEL":"openai/gpt-oss-120b",
        "STATE_DB":".state/meko-private.sqlite3","PORT":"3000",
        "MEKO_SNAPSHOT_ENABLED":"true","MEKO_SNAPSHOT_NAMESPACE":"buybuddy-niharika"}

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

def call(method,path,body=None):
    req=Request(BASE+path,method=method,headers={"Authorization":"Bearer "+os.environ["RENDER_API_KEY"],
         "Content-Type":"application/json","Accept":"application/json","User-Agent":"BuyBuddy-protected-sync/1.0"},
         data=json.dumps(body).encode() if body is not None else None)
    try:
        with build_opener(NoRedirect()).open(req,timeout=25) as result:
            return json.loads(result.read()) if method=="GET" else None
    except HTTPError as exc:
        raise RuntimeError("Render HTTP "+str(exc.code)) from None
    except Exception:
        raise RuntimeError("Render network/response failure") from None

def main():
    if os.getenv("GITHUB_REPOSITORY")!="niharikaequatesweb/BuyBuddy" or os.getenv("GITHUB_REF")!="refs/heads/feature_niharika":
        raise SystemExit("Wrong GitHub repository or branch; no updates made.")
    missing=[key for key in ("RENDER_API_KEY",*SECRET_NAMES) if os.getenv(key,"").strip() in ("","value")]
    if missing:raise SystemExit("Missing protected secret names: "+", ".join(missing))
    try:
        service=call("GET","")
    except RuntimeError as exc:
        raise SystemExit("Service preflight failed: "+str(exc)) from None
    if not isinstance(service,dict) or any(service.get(k)!=v for k,v in EXPECTED.items()) or service.get("id")!=SERVICE or service.get("serviceDetails",{}).get("plan")!="free":
        raise SystemExit("Service identity or free-plan preflight failed; no updates made.")
    print("PASS: exact BuyBuddy Render service, feature_niharika, free plan.")
    # Use per-key PUT rather than replacing the service environment.
    # Mode is set last, after all private credentials are present.
    values={**{k:os.environ[k] for k in SECRET_NAMES},**{k:v for k,v in CONFIG.items() if k!="MEMORY_MODE"},"MEMORY_MODE":"meko"}
    for key,value in values.items():
        try:call("PUT","/env-vars/"+key,{"value":value})
        except RuntimeError as exc:
            raise SystemExit("Failed updating "+key+": "+str(exc)+". Earlier keys may already be saved.") from None
        print("Saved key: "+key)
    print("PASS: protected secret sync completed; no hosting plan or service settings changed.")

if __name__=="__main__":
    main()
