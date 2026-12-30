"""Run 60 real-Meko retrieval tickets without modifying production learnings.

The only provider mutations are required labeled conversation metadata. Payments,
operational data, actions, review queue and negative approval checks are isolated
in temporary databases. No production memory_add, promotion, deletion or snapshots.
"""
import argparse
import asyncio
from contextlib import closing
from datetime import datetime,timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import tempfile
import uuid

from buybuddy.benchmark_contract import manifest,summary,validate
from buybuddy.cases import CASES,learning_for
from buybuddy.customer import CustomerAccounts
from buybuddy.engine import Engine
from buybuddy.gateway import MockGateway,SCENARIOS
from buybuddy.memory import LocalMemory,MekoMemory,get_id
from buybuddy.store import Store
from buybuddy.support_actions import ISSUE_ACTION

CITIES=("Mumbai","Jaipur","Bengaluru","Jodhpur","Delhi","Indore")
class TestFailure(Exception):pass
def check(cond,msg):
    if not cond:raise TestFailure(msg)

class RetrievalOnlyMeko(MekoMemory):
    """Transport-level allowlist. The engine cannot add/promote/delete any memory."""
    def __init__(self,*args):
        super().__init__(*args);self.calls=0
    async def call(self,session,tool,params):
        check(tool in {"conversation_create","memory_search","knowledgebase_search"},"Forbidden provider tool")
        self.calls+=1
        check(self.calls<=540,"Provider-call limit exceeded")
        return await super().call(session,tool,params)
    async def conversation(self,session,agent,session_id):
        result=await self.call(session,"conversation_create",{"agent_id":agent,"session_id":"bb60-"+session_id,"title":"BuyBuddy 60-ticket retrieval benchmark"})
        cid=get_id(result,("conversation_id","id"))
        check(bool(cid),"No provider conversation ID")
        return cid
    async def add(self,*args,**kwargs):raise TestFailure("Production memory write prohibited")
    async def promote(self,*args,**kwargs):raise TestFailure("Production memory promotion prohibited")

def provider_config():
    check(os.getenv("MEKO_FREE_QUOTA_CONFIRMED")=="true","Free Meko/Groq allowance not confirmed; no external call")
    check(os.getenv("MEKO_SNAPSHOT_ENABLED")=="false","Snapshots must be disabled")
    check(all(os.getenv(k,"").strip() for k in ("MEKO_API_KEY","MEKO_DATAPACK_ID","LLM_API_KEY")),"Existing protected credentials missing")
    check(os.getenv("MEKO_URL")=="https://mcp.mekodata.ai/mcp" and os.getenv("LLM_BASE_URL")=="https://api.groq.com/openai/v1","Unexpected provider endpoint")
    return RetrievalOnlyMeko(os.environ["MEKO_URL"],os.environ["MEKO_API_KEY"],os.environ["MEKO_DATAPACK_ID"])

def checkout(engine,s,index):
    customer=CustomerAccounts(engine.operational).register(f"bench60_{index}",None,None)
    gateway=MockGateway(engine.operational,b"isolated-60-test")
    outcome=next(k for k,v in SCENARIOS.items() if v==s.issue or (s.issue==CASES[s.template].issue and v==s.issue))
    city=CITIES[index%len(CITIES)]
    quote=gateway.quote(customer,[{"product_id":f"P-00{1+index%4}","quantity":1}],city,outcome)
    paid=gateway.confirm(customer,quote["payment_token"],("upi","card","netbanking")[index%3])
    again=gateway.confirm(customer,quote["payment_token"],("upi","card","netbanking")[index%3])
    check(again["already_completed"] and again["gateway_reference"]==paid["gateway_reference"] and paid["gateway_status"]==("NOT_CHARGED" if s.issue=="checkout_502" else "CAPTURED"),s.ticket+" gateway idempotency")
    return customer,paid["checkout_id"]

async def run(mode):
    real=mode=="meko"
    if real:provider=provider_config()
    else:os.environ["LLM_API_KEY"]=""
    rows=[];first={};journeys={};group=None
    with tempfile.TemporaryDirectory() as temp:
        for index,s in enumerate(manifest(),1):
            if s.group!=group:
                group=s.group
                store=Store(Path(temp)/f"{group}.sqlite")
                if not real:
                    provider=LocalMemory(store)
                    # Explicit local fixture simulation of an existing datapack:
                    # mix known and unknown families; no external calls.
                    if s.issue not in {"auth_otp","cart_stale","api_timeout_search","sso_saml_error"}:
                        fixture=CASES[s.template]
                        primary="finance" if s.issue in {"payment_order_mismatch","paid_order_unshipped","refund_pending","duplicate_charge","webhook_order_sync"} else fixture.agent
                        store.save_local({**learning_for(fixture,primary,"simulated-"+s.issue),"reviewed_by":"human"})
                engine=Engine(store,provider)
            customer=None
            if s.journey and s.journey in journeys:
                customer,ref=journeys[s.journey]
            elif s.checkout:
                customer,ref=checkout(engine,s,index)
                if s.journey:journeys[s.journey]=(customer,ref)
            else:
                # Original rows retain independently seeded checkout references.
                with closing(engine.operational.connect(True)) as db:
                    refs=[r[0] for r in db.execute("SELECT checkout_id FROM support_tickets WHERE template_id=? AND source='seed' ORDER BY checkout_id",(s.template,))]
                selected=int(s.ticket.rsplit("-",1)[1])-1 if s.phase in {"initial","repeat"} else 0
                check(len(refs)>selected,s.ticket+" distinct seed")
                ref=refs[selected]
            if s.intent=="triple":message="I was charged three times; investigate "+ref
            elif s.intent=="read":message="Only check the status; no changes or action "+ref
            else:message="Please investigate my issue "+ref
            r=await engine.chat(message,category=s.agent,customer_session=customer)
            check(r.get("kind")=="case" and r.get("agent")==s.agent and r["operational"]["valid"],s.ticket+" route/evidence")
            m=r["metrics"];path=r["path"];memory=r.get("memory")
            check(path in {"first_time","memory"} and r["events"][0]["action"]=="Search memory and policies",s.ticket+" retrieval")
            check(m["resolution_state"]==s.outcome and m["resolved"]==(s.outcome in {"verified_action","verified_status"}) and r["decision"]["outcome"]==s.outcome and store.read_investigation(r["ticket_id"])["decision"]==r["decision"],s.ticket+" outcome and trace")
            graph=r["operational"]["graph"];nodes={n["id"] for n in graph["nodes"]}
            check(nodes and all(e["source"] in nodes and e["target"] in nodes for e in graph["edges"]),s.ticket+" ontology graph")
            if path=="memory":
                check(memory and (not real or memory.get("provider_ref")) and m["tokens"]==0 and not m["llm_used"],s.ticket+" real memory provenance")
            elif real:
                check(m["llm_status"]=="ok" and type(m["tokens"]) is int and m["tokens"]>0,s.ticket+" actual LLM metric")
            human=s.outcome=="human_review";check(r["human_required"]==human,s.ticket+" human policy")
            feedback=False
            if human:
                f=await engine.chat("I need a human please",active_case=ref,active_ticket=r["ticket_id"])
                check(f.get("feedback_recorded") and store.read_investigation(r["ticket_id"]).get("customer_feedback"),s.ticket+" escalation feedback")
                feedback=True
            gate=False
            if r["review_pending"]:
                denied=await engine.review(r["ticket_id"],True,False)
                check(not denied["ok"] and denied["status"]=="pending",s.ticket+" unverified approval rejected")
                gate=True
            if s.intent=="triple":check(r["reported_charge_count"]==3 and "only two" in r["reply"] and human,s.ticket+" contradictory claim")
            if s.outcome=="verified_action":
                check(m["action_completed"] and r["corrective_action"]["action_type"]==ISSUE_ACTION[s.issue] and engine.actions.receipt(ref,r["ticket_id"]),s.ticket+" corrective receipt")
            else:check(not m["action_completed"] and not engine.actions.receipt(ref,r["ticket_id"]),s.ticket+" no unauthorized mutation")
            if s.checkout:
                with closing(engine.operational.connect(True)) as db:
                    check(db.execute("SELECT COUNT(*) FROM gateway_transactions WHERE checkout_id=?",(ref,)).fetchone()[0]==1,s.ticket+" single gateway charge")
                if s.issue=="payment_order_mismatch" and s.outcome=="verified_action":
                    o=engine.operational.customer_orders(customer)[0]
                    check(o["order_id"] and len(o["payments"])==1 and o["payments"][0]["status"]=="CAPTURED",s.ticket+" reconciliation")
                if s.issue=="checkout_502" and s.outcome=="verified_action":
                    a=engine.actions.retry_checkout(ref,customer);b=engine.actions.retry_checkout(ref,customer)
                    check(a["order_id"]==b["order_id"] and b["already_completed"],s.ticket+" retry idempotency")
            if s.journey:
                check({p["agent"] for p in r["decision"]["participants"]}=={"finance","technical","logistics"} and r["operational"]["record"]["checkout_id"]==ref,s.ticket+" same-checkout cross-agent evidence")
            check(not store.learning_audit(mode),s.ticket+" no learning writes")
            fp=hashlib.sha256(memory["resolution_id"].encode()).hexdigest()[:12] if memory else None
            source=memory["source_agent"] if memory else None
            first.setdefault(s.group,fp)
            rows.append({"ticket":s.ticket,"phase":s.phase,"cohort":s.cohort,"scenario":s.scenario,"issue":s.issue,"agent":s.agent,
                         "path":path,"intent":s.intent,"source_agent":source,"elapsed_ms":m["elapsed_ms"],"steps":m["steps"],"tokens":m["tokens"],"llm_status":m["llm_status"],
                         "resolution_state":s.outcome,"resolved":m["resolved"],"action_completed":m["action_completed"],"human_required":human,"human_feedback":feedback,
                         "approval_gate":gate,"match_exact":s.phase=="repeat" and fp is not None and fp==first[s.group],
                         "cross_agent":path=="memory" and source!=s.agent,"learning_fingerprint":fp,"journey":s.journey,"journey_verified":bool(s.journey),"evidence_verified":m["evidence_verified"]})
            print(f"PASS {s.ticket} {s.agent} {path} {s.outcome}",flush=True)
    report={"schema":"BuyBuddy/benchmark-60-v1","mode":mode,"scope":"existing_datapack_retrieval_only" if real else "isolated_local_simulation","generated_at":datetime.now(timezone.utc).isoformat(),"source_commit":os.getenv("GITHUB_SHA"),"workflow_run":os.getenv("GITHUB_RUN_ID"),"expected_tickets":60,"complete":len(rows)==60,"architecture_contract":"BuyBuddy/decision-v1","learning_writes":0,"summary":summary(rows),"rows":rows}
    validate(report,actual=real)
    print("SUMMARY "+json.dumps(report["summary"],separators=(",",":")),flush=True)
    return report

if __name__=="__main__":
    logging.disable(logging.CRITICAL)
    p=argparse.ArgumentParser();p.add_argument("--local",action="store_true");p.add_argument("--out",type=Path,required=True);args=p.parse_args()
    try:
        report=asyncio.run(run("local" if args.local else "meko"))
        args.out.parent.mkdir(parents=True,exist_ok=True);args.out.write_text(json.dumps(report,indent=2)+"\n")
    except TestFailure as exc:raise SystemExit("FAIL: "+str(exc)) from None
    except Exception:raise SystemExit("FAIL: benchmark setup or contract error; no external write retry") from None
