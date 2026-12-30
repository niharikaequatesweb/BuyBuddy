"""Run the original 36-ticket suite against the evidence-first architecture.

Actual Meko mode is fail-closed: require a distinct, empty private test datapack,
explicit entitlement confirmation and snapshots disabled. Never clear any datapack,
use the production DB, expose provider IDs, or retry uncertain writes.
"""
import argparse
import asyncio
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import statistics
from collections import Counter
import tempfile
import uuid

from buybuddy.cases import CASES
from buybuddy.customer import CustomerAccounts
from buybuddy.engine import Engine
from buybuddy.gateway import MockGateway, SCENARIOS
from buybuddy.memory import LocalMemory, MekoMemory
from buybuddy.store import Store
from buybuddy.support_actions import ISSUE_ACTION, ACTION_INFO

# Fifteen issue families, 36 new ticket instances. Cross-team roles are eligible
# specialists for each fixture, not arbitrary relabeling of the same trace.
GROUPS = [
    ("BB-1001", "finance", ["technical", "finance"], True),
    ("BB-7002", "finance", ["logistics", "technical"], True),
    ("BB-4001", "finance", ["finance", "finance"], True),
    ("BB-8007", "technical", ["technical", "technical"], True),
    ("BB-8001", "finance", ["technical", "finance"], False),
    ("BB-8021", "technical", ["logistics", "technical"], False),
    ("BB-8029", "finance", ["technical"], False),
    ("BB-6001", "finance", ["finance"], False),
    ("BB-8031", "technical", ["technical"], False),
    ("BB-3001", "logistics", ["logistics"], False),
    ("BB-5001", "finance", ["finance"], False),
    ("BB-1003", "technical", ["technical"], False),
    ("BB-8012", "technical", ["technical"], False),
    ("BB-8017", "technical", ["technical"], False),
    ("BB-8025", "technical", ["technical"], False),
]
CITIES = ("Mumbai", "Jaipur", "Bengaluru", "Jodhpur", "Delhi", "Indore")
HUMAN_ISSUES = {"duplicate_charge", "payment_dispute", "webhook_order_sync", "sso_saml_error", "delivery_delay"}
STATUS_ISSUES = {"existing_order", "failed_payment"}
# Specific fixture contract, independent of the engine's outcome classifier.
def expected_outcome(issue, store_case):
    if store_case: return "verified_action"
    if issue in HUMAN_ISSUES: return "human_review"
    if issue in STATUS_ISSUES: return "verified_status"
    return "diagnosed"

def test_datapack():
    live=os.getenv("MEKO_PRODUCTION_DATAPACK_ID","").strip()
    test=os.getenv("MEKO_TEST_DATAPACK_ID","").strip()
    check(bool(live and test and live != test),"Dedicated test datapack missing or equals live datapack; no provider call")
    check(os.getenv("MEKO_TEST_FREE_QUOTA_CONFIRMED")=="true","Free test quota not confirmed; no provider call")
    check(os.getenv("MEKO_SNAPSHOT_ENABLED")=="false","Snapshots must be disabled")
    check(all(os.getenv(k) for k in ("MEKO_API_KEY","LLM_API_KEY","MEKO_URL")),"Protected test credentials missing")
    check(os.getenv("MEKO_URL")=="https://mcp.mekodata.ai/mcp" and os.getenv("LLM_BASE_URL")=="https://api.groq.com/openai/v1","Unexpected provider endpoint")
    return test

class Failure(Exception):
    pass

def check(condition, message):
    if not condition:
        raise Failure(message)

def fingerprint(record):
    return hashlib.sha256(record["resolution_id"].encode()).hexdigest()[:12]

def summarize(rows):
    def bucket(path):
        cohort = [r for r in rows if r["path"] == path]
        measured = [r["tokens"] for r in cohort if r["tokens"] is not None]
        med = lambda k: round(statistics.median(r[k] for r in cohort), 2) if cohort else None
        return {"count":len(cohort), "median_ms":med("elapsed_ms"), "median_steps":med("steps"),
                "median_tokens":round(statistics.median(measured),2) if measured else None,
                "token_samples":len(measured)}
    return {"first_time":bucket("first_time"), "memory":bucket("memory"),
            "tickets":len(rows), "issue_families":len({r["issue"] for r in rows}),
            "initial_memory_hits":sum(r["phase"]=="initial" and r["path"]=="memory" for r in rows),
            "repeat_exact":sum(r["phase"]=="repeat" and r["match_exact"] for r in rows),
            "cross_agent":sum(r["phase"]=="repeat" and r["cross_agent"] for r in rows),
            "human_escalations":sum(r["human_required"] for r in rows),
            "human_feedback":sum(r["human_feedback"] for r in rows),
            "gateway_journeys":sum(r["dataset"]=="customer checkout" for r in rows),
            "new_learnings":sum(r["learning_state"]=="newly_stored" for r in rows),
            "verified_actions":sum(r["action_completed"] for r in rows),
            "approval_gate_checks":sum(r["approval_gate"] for r in rows),
            "outcomes":dict(Counter(r["resolution_state"] for r in rows))}

async def run_group(spec, number, mode, root, datapack):
    template, primary, recipients, store_case = spec
    fixture = CASES[template]
    issue = fixture.issue
    store = Store(root / f"group-{number}.sqlite")
    provider = (MekoMemory(os.environ["MEKO_URL"],os.environ["MEKO_API_KEY"],datapack)
                if mode=="meko" else LocalMemory(store))
    engine = Engine(store, provider)
    accounts = CustomerAccounts(engine.operational)
    gateway=MockGateway(engine.operational,b"isolated-benchmark-signing-key")
    with closing(engine.operational.connect(True)) as db:
        refs = [r[0] for r in db.execute("SELECT checkout_id FROM support_tickets WHERE template_id=? AND source='seed' ORDER BY checkout_id",(template,))]
    rows = []
    learned = None
    for ix, agent in enumerate([primary,*recipients]):
        stage=f"G{number:02d}-{ix+1}"
        customer = None
        city = None
        if store_case:
            city = CITIES[(number+ix)%len(CITIES)]
            customer = accounts.register(f"benchmark_{number}_{ix}",None,None)
            outcome=next(k for k,v in SCENARIOS.items() if v==issue)
            quote=gateway.quote(customer,[{"product_id":f"P-00{1+(number+ix)%4}","quantity":1}],city,outcome)
            method=("upi","card","netbanking")[ix%3]
            paid=gateway.confirm(customer,quote["payment_token"],method)
            duplicate=gateway.confirm(customer,quote["payment_token"],method)
            ref=paid["checkout_id"]
            check(paid["gateway_status"]==("NOT_CHARGED" if issue=="checkout_502" else "CAPTURED") and duplicate["already_completed"] and duplicate["gateway_reference"]==paid["gateway_reference"],stage+" independent gateway and idempotent confirmation")
            if issue=="payment_order_mismatch":
                order=engine.operational.customer_orders(customer)[0]
                check(order["payments"][0]["status"]=="FAILED" and not order["order_id"],stage+" gateway/store mismatch reproduced")
        else:
            ref=refs[ix]
        r=await engine.chat("Please investigate my issue "+ref,category=agent,customer_session=customer)
        check(r.get("kind")=="case" and r.get("agent")==agent and r["operational"]["valid"],stage+" route or current evidence")
        m=r["metrics"]
        check(r["events"][0]["action"]=="Search memory and policies" and r["path"] in {"first_time","memory"},stage+" search before solving")
        check(r["path"]==("first_time" if ix==0 else "memory"),stage+" uncontrolled cold/warm phase")
        check(m["evidence_verified"] and r["decision"]["outcome"]==m["resolution_state"]
              and store.read_investigation(r["ticket_id"])["decision"]==r["decision"],stage+" persisted evidence trace")
        graph=r["operational"]["graph"]
        nodes={n["id"] for n in graph["nodes"]}
        check(bool(nodes) and all(edge["source"] in nodes and edge["target"] in nodes for edge in graph["edges"]),stage+" ontology graph integrity")
        check(type(m["elapsed_ms"]) in (int,float) and math.isfinite(m["elapsed_ms"]) and m["steps"]>0,stage+" timing counters")
        if mode=="meko" and r["path"]=="first_time":
            check(m["llm_status"]=="ok" and type(m["tokens"]) is int,stage+" LLM token measurement")
        if r["path"]=="memory":
            check(m["tokens"]==0 and (mode=="local" or r["memory"].get("provider_ref")),stage+" memory provenance and skipped LLM")
        human=issue in HUMAN_ISSUES
        outcome=expected_outcome(issue,store_case)
        check(r["human_required"]==human and m["resolution_state"]==outcome
              and m["resolved"]==(outcome in {"verified_action","verified_status"}),stage+" escalation or resolution state")
        feedback=False
        if human:
            f=await engine.chat("I need a human please",active_case=ref,active_ticket=r["ticket_id"])
            check(f.get("feedback_recorded") and store.read_investigation(r["ticket_id"]).get("customer_feedback"),stage+" escalation recorded")
            feedback=True
        if store_case:
            action=ISSUE_ACTION[issue]
            check(m["action_completed"] and r["corrective_action"]["action_type"]==action and engine.actions.receipt(ref,r["ticket_id"]),stage+" verified corrective action receipt")
            if issue=="payment_order_mismatch":
                order=engine.operational.customer_orders(customer)[0]
                check(order["order_id"] and len(order["payments"])==1 and order["payments"][0]["status"]=="CAPTURED",stage+" merchant payment and order corrected")
                with closing(engine.operational.connect(True)) as db:
                    check(db.execute("SELECT COUNT(*) FROM gateway_transactions WHERE checkout_id=? AND status='CAPTURED'",(ref,)).fetchone()[0]==1,stage+" no second gateway charge")
        memory=r.get("memory")
        gate=False
        status="reused"
        if ix==0:
            if r["review_pending"]:
                denied=await engine.review(r["ticket_id"],True,False)
                check(not denied["ok"] and denied["status"]=="pending",stage+" unverified approval rejection")
                gate=True
                # An escalation is not a completed fix: save only the approved
                # procedure for seeking human review, never a false completion.
                note="Verified synthetic escalation procedure. Keep unresolved issues with a human specialist." if human and r["path"]=="first_time" else None
                accepted=await engine.review(r["ticket_id"],True,True,review_note=note)
                check(accepted["ok"] and accepted["status"] in {"approved","approved_existing"},stage+" approval failed; no write retry")
                learned=accepted["memory"]
                status="newly_stored" if accepted["status"]=="approved" else "existing_approved"
                if status=="newly_stored":
                    check(any(x["resolution_id"]==learned["resolution_id"] for x in store.learning_audit(mode)),stage+" approval audit")
            else:
                learned=memory
                status="existing_approved"
            check(learned and learned.get("validation")=="approved" and (mode=="local" or learned.get("provider_ref")),stage+" approved provider learning")
            check(status=="newly_stored" and learned.get("governance_version")==1 and learned.get("valid_until"),stage+" new versioned approval")
            if store_case:
                check(learned.get("verified_action")==ACTION_INFO[ISSUE_ACTION[issue]][2],stage+" verified action learning")
            encoded=json.dumps(learned)
            check(ref not in encoded and (not city or city not in encoded) and (not customer or customer not in encoded),stage+" generalized learning")
            if mode=="meko" and status=="newly_stored":
                # Poll only reads, not uncertain writes. Exclude indexing time
                # from resolution metrics. Verify from the recipient's context.
                for attempt in range(12):
                    hit=await provider.search(issue,recipients[0],f"benchmark-read-{uuid.uuid4().hex}")
                    if hit.status=="ok" and any(x.get("resolution_id")==learned["resolution_id"] and x.get("provider_ref") for x in hit.records):
                        break
                    await asyncio.sleep(3)
                else:
                    raise Failure(stage+" approved learning not read back")
        else:
            check(r["path"]=="memory" and memory and memory["resolution_id"]==learned["resolution_id"],stage+" did not retrieve exact approved resolution")
            check(r["review_pending"]==human,stage+" unexpected repeat approval requirement")
            if human:
                # A repeated escalation is still a new case needing a human;
                # approving its reusable guidance must not duplicate memory.
                approved=await engine.review(r["ticket_id"],True,True)
                check(approved["ok"] and approved["status"]=="approved_existing",stage+" escalation guidance duplicated")
        if store_case and issue=="checkout_502":
            first=engine.actions.retry_checkout(ref,customer)
            repeat=engine.actions.retry_checkout(ref,customer)
            check(first["order_id"]==repeat["order_id"] and repeat["already_completed"],stage+" retry idempotency")
            with closing(engine.operational.connect(True)) as db:
                check(db.execute("SELECT COUNT(*) FROM payments WHERE checkout_id=?",(ref,)).fetchone()[0]==1,stage+" duplicate payment")
        if customer:
            check(accounts.authenticate(f"benchmark_{number}_{ix}",None)==customer,stage+" returning customer")
            with closing(engine.operational.connect(True)) as db:
                check(db.execute("SELECT city FROM checkout_destinations WHERE checkout_id=?",(ref,)).fetchone()[0]==city,stage+" destination preserved")
        source=(memory or learned)["source_agent"]
        row={"ticket":stage,"issue":issue,"phase":"initial" if ix==0 else "repeat",
             "agent":agent,"source_agent":source,"path":r["path"],"elapsed_ms":m["elapsed_ms"],
             "tokens":m["tokens"],"steps":m["steps"],"llm_status":m["llm_status"],
             "action_completed":m["action_completed"],"resolved":m["resolved"],"resolution_state":m["resolution_state"],
             "human_required":human,"human_feedback":feedback,"approval_gate":gate,
             "learning_state":status,"match_exact":ix>0,"cross_agent":source!=agent and r["path"]=="memory",
             "learning_fingerprint":fingerprint(learned),"dataset":"customer checkout" if store_case else "operational fixture"}
        rows.append(row)
        print("PASS "+stage+" "+issue+" "+agent+" "+r["path"]+" "+status,flush=True)
    return rows

async def run(mode):
    check(os.environ.get("MEKO_SNAPSHOT_ENABLED")=="false","Disable snapshots for isolated benchmark")
    datapack=test_datapack() if mode=="meko" else None
    if mode=="local":
        os.environ["LLM_API_KEY"]=""
    else:
        # Preflight all primary issue queries before any learning write.
        # A prior match is not a cold case. No deletion or artificial filtering.
        provider=MekoMemory(os.environ["MEKO_URL"],os.environ["MEKO_API_KEY"],datapack)
        for number,(template,primary,_,_) in enumerate(GROUPS,1):
            hit=await provider.search(CASES[template].issue,primary,f"architecture-preflight-{number}-{uuid.uuid4().hex}")
            check(hit.status=="ok",f"Test datapack read failed for family {number}; no learning write")
            check(not hit.records,f"Test datapack contains BuyBuddy learning for family {number}; no learning write")
        print("PASS: dedicated test datapack distinct from live and no prior learning retrieved for 15 initial queries.",flush=True)
    rows=[]
    # Process one family at a time: conservative provider load, stop after first failure.
    with tempfile.TemporaryDirectory() as directory:
        for i,spec in enumerate(GROUPS,1):
            rows.extend(await run_group(spec,i,mode,Path(directory),datapack))
    report={"schema":1,"architecture_contract":"BuyBuddy/decision-v1","mode":mode,
            "scope":"dedicated_test_datapack" if mode=="meko" else "local",
            "generated_at":datetime.now(timezone.utc).isoformat(),
            "expected_tickets":36,"scripted_reviewer":True,"complete":len(rows)==36,
            "workflow_run":os.getenv("GITHUB_RUN_ID"),"source_commit":os.getenv("GITHUB_SHA"),
            "summary":summarize(rows),"rows":rows}
    summary=report["summary"]
    check(report["complete"] and summary["first_time"]["count"]==15 and summary["memory"]["count"]==21
          and summary["new_learnings"]==15 and summary["repeat_exact"]==21 and summary["cross_agent"]>0
          and summary["verified_actions"]==12 and summary["human_escalations"]>0,"Incomplete controlled benchmark")
    print("BENCHMARK_REPORT="+json.dumps(report,separators=(",",":")),flush=True)
    return report

if __name__=="__main__":
    logging.disable(logging.CRITICAL)
    p=argparse.ArgumentParser()
    p.add_argument("--local",action="store_true")
    p.add_argument("--out",type=Path)
    args=p.parse_args()
    try:
        report=asyncio.run(run("local" if args.local else "meko"))
        if args.out:
            args.out.parent.mkdir(parents=True,exist_ok=True)
            args.out.write_text(json.dumps(report,indent=2)+"\n")
    except Failure as e:
        raise SystemExit("FAIL: "+str(e)) from None
    except Exception:
        raise SystemExit("FAIL: benchmark setup error; no uncertain write retry") from None
