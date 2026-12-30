"""Protected release of verified architecture SHA to the existing free service.

No new resources, plan changes, credential changes, data deletion or reset.
Require exact actual-Meko report and compare verified SQLite snapshot rows before
and after rollout. Never log credentials, hashes, rows, or raw provider responses.
"""
import hashlib
import json
import os
import re
import sqlite3
import tempfile
import time
from collections import Counter
from contextlib import closing
from pathlib import Path
from buybuddy.snapshots import MekoArtifacts, SnapshotManager
from scripts import deploy_unified as render

BRANCH="architecture/ontology-driven-agents"
PRIOR="integration/hackathon-unified"
NAMESPACE="buybuddy-niharika"

def require(condition,message):
    if not condition: raise RuntimeError(message)

def assert_report(report,sha,run_id):
    require(report.get("mode")=="meko" and report.get("scope")=="dedicated_test_datapack"
            and report.get("architecture_contract")=="BuyBuddy/decision-v1"
            and report.get("source_commit")==sha and report.get("workflow_run")==run_id
            and report.get("complete") is True,"Actual Meko report is missing or not for this exact run and SHA")
    rows=report.get("rows",[])
    cold=[r for r in rows if r.get("phase")=="initial"]
    warm=[r for r in rows if r.get("phase")=="repeat"]
    s=report.get("summary",{})
    require(len(rows)==36 and len({r.get("ticket") for r in rows})==36
            and len(cold)==15 and len(warm)==21
            and all(r.get("path")=="first_time" and r.get("llm_status")=="ok"
                    and type(r.get("tokens")) is int and r.get("learning_state")=="newly_stored" for r in cold)
            and all(r.get("path")=="memory" and r.get("match_exact") is True and r.get("tokens")==0 for r in warm)
            and sum(r.get("action_completed") is True for r in rows)==12
            and sum(r.get("cross_agent") is True for r in warm)>0
            and s.get("initial_memory_hits")==0 and s.get("new_learnings")==15,
            "Controlled Meko report fails release acceptance criteria")

def row_manifest(path):
    """One-way in-memory fingerprints of every row in each pre-existing table."""
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro",uri=True)) as db:
        tables=[r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        result={}
        for table in tables:
            require(bool(re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*",table)),"Unexpected snapshot table name")
            def encode(row):
                # Include type tags so NULL, integers, strings and bytes cannot collide.
                vals=[(type(v).__name__,v.hex() if isinstance(v,bytes) else v) for v in row]
                return hashlib.sha256(json.dumps(vals,ensure_ascii=False,separators=(",",":")).encode()).digest()
            result[table]=Counter(encode(r) for r in db.execute('SELECT * FROM "'+table+'"'))
        return result

def snapshot_manifest(status,client,signing_key):
    require(status.get("state")=="synced" and status.get("namespace")==NAMESPACE
            and bool(status.get("latest_hash")),"No verified production snapshot")
    with tempfile.TemporaryDirectory() as folder:
        p=Path(folder)/"snapshot.sqlite"
        manager=SnapshotManager(p,client,NAMESPACE,signing_key)
        raw=manager._decode(client.get(status["latest_hash"]))
        p.write_bytes(raw)
        manager._validate(p)
        return row_manifest(p)

def contains_baseline(before,after):
    return all(table in after and all(after[table][row]>=n for row,n in counts.items())
               for table,counts in before.items())

def main():
    require(os.getenv("RENDER_FREE_BUILD_CONFIRMED")=="true","Render free build and bandwidth allowance not confirmed; no live settings changed")
    require(os.getenv("GITHUB_REPOSITORY")==render.REPO and os.getenv("GITHUB_REF")=="refs/heads/"+BRANCH,"Wrong GitHub source")
    sha=os.getenv("GITHUB_SHA","");run_id=os.getenv("GITHUB_RUN_ID","")
    require(bool(re.fullmatch(r"[0-9a-f]{40}",sha)) and bool(run_id),"Missing exact workflow revision")
    assert_report(json.loads(Path(".state/release/architecture-meko.json").read_text()),sha,run_id)
    require(all(os.getenv(k,"").strip() for k in ("RENDER_API_KEY","REVIEW_TOKEN","MEKO_API_KEY","MEKO_PRODUCTION_DATAPACK_ID")),
            "Missing protected release secrets; no live settings changed")
    service=render.api()
    render.check_identity(service,{PRIOR,BRANCH})
    history=[d.get("deploy",d) for d in render.api("/deploys?limit=10")]
    require(not any(d.get("status") in {"created","queued","build_in_progress","update_in_progress","pre_deploy_in_progress"} for d in history),
            "Another deployment is running; inspect before releasing")
    previous=next((d for d in history if d.get("status")=="live"),None)
    require(bool(previous),"No known live deployment")
    require(service["branch"]==PRIOR,"Unexpected existing branch; inspect deployment before retrying")
    render.ready_config()
    render.verified_storage()
    # Acquire a fresh verified backup while preserving the live namespace.
    checkpoint=render.public("/api/storage/sync",method="POST",protected=True,timeout=90)
    client=MekoArtifacts(os.environ["MEKO_API_KEY"],os.environ["MEKO_PRODUCTION_DATAPACK_ID"])
    signing=os.getenv("MEKO_SNAPSHOT_SIGNING_KEY") or os.environ["REVIEW_TOKEN"]
    baseline=snapshot_manifest(checkpoint,client,signing)
    # Verify another read sees the same snapshot. Abort rather than race a write.
    current=render.public("/api/storage",protected=True)
    require(current.get("state")=="synced" and current.get("latest_hash")==checkpoint["latest_hash"],
            "Production snapshot changed during preflight; postpone rollout")
    print("PASS exact verified Meko report, existing free service, signed production backup and complete baseline manifest.",flush=True)
    updated=render.api("",method="PATCH",body={"branch":BRANCH,"autoDeployTrigger":"off"})
    render.check_identity(updated,{BRANCH})
    try:
        d=render.api("/deploys",method="POST",body={"commitId":sha,"clearCache":"do_not_clear"},expected=(201,202))
    except RuntimeError:
        print("Trigger outcome uncertain: inspect deploy history, do not retry blindly.",flush=True)
        raise
    deploy_id=d.get("id")
    require(isinstance(deploy_id,str) and deploy_id.startswith("dep-"),"No valid deploy ID")
    print("Render accepted deploy "+deploy_id,flush=True)
    for _ in range(80):
        state=render.api("/deploys/"+deploy_id)
        if state.get("status")=="live":
            require(state.get("commit",{}).get("id")==sha,"Unexpected live revision")
            break
        if state.get("status") in {"build_failed","update_failed","pre_deploy_failed","canceled","deactivated","failed"}:
            restored=render.api("",method="PATCH",body={"branch":PRIOR,"autoDeployTrigger":"off"})
            render.check_identity(restored,{PRIOR})
            raise RuntimeError("Deploy failed; previous branch restored, backup retained. Inspect live deploy.")
        time.sleep(10)
    else:raise RuntimeError("Deploy still pending; inspect history before any retry")
    render.check_identity(render.api(),{BRANCH})
    render.ready_config()
    for path in ("/","/employee","/logistics"):
        require(bool(render.public(path,parse=False)),"UI route unavailable")
    require(bool(render.public("/api/products")),"Catalog unavailable")
    require(render.public("/api/logistics/summary",protected=True).get("simulated") is True,"Logistics unavailable")
    require(render.public("/api/architecture-benchmark",protected=True).get("available") is True,"New dashboard unavailable")
    require(render.public("/api/benchmark",protected=True).get("available") is True,"Historical dashboard unavailable")
    try:render.public("/api/architecture-benchmark")
    except RuntimeError as exc:require("HTTP 403" in str(exc),"Unexpected anonymous API response")
    else:raise RuntimeError("Employee dashboard API unexpectedly public")
    live=render.public("/api/storage/sync",method="POST",protected=True,timeout=90)
    after=snapshot_manifest(live,client,signing)
    require(contains_baseline(baseline,after),"Old snapshot rows changed or missing: preserve both backups, inspect before further writes/deployment")
    check=render.public("/api/check",method="POST",protected=True,timeout=90)
    require(check.get("ok") is True and check.get("mode")=="meko" and check.get("llm_status")=="ok",
            "Live Meko/LLM verification failed")
    print("PASS exact architecture commit live, free plan, protected dashboard, all prior snapshot rows retained, actual provider verified.",flush=True)

if __name__=="__main__":
    try:main()
    except RuntimeError as exc:raise SystemExit(str(exc)) from None
    except Exception:raise SystemExit("Release check failed; inspect service and existing backups. No automatic retry.") from None
