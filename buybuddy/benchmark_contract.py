"""60-ticket benchmark manifest and sanitized report acceptance contract."""
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
import hashlib
import hmac
import json
import math
import re
import statistics

from .cases import CASES
from .support_actions import ISSUE_ACTION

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
HUMAN = {"duplicate_charge","payment_dispute","webhook_order_sync","sso_saml_error","delivery_delay"}
STATUS = {"existing_order","failed_payment"}
@dataclass(frozen=True)
class Ticket:
    ticket: str
    group: str
    phase: str
    cohort: str
    scenario: str
    template: str
    agent: str
    checkout: bool
    intent: str
    outcome: str
    journey: str = ""
    @property
    def issue(self): return CASES[self.template].issue

def expected(template,checkout,intent):
    issue=CASES[template].issue
    if checkout and intent=="repair":return "verified_action"
    if issue in HUMAN or issue=="paid_order_unshipped":return "human_review"
    if issue in STATUS:return "verified_status"
    if issue=="refund_pending":return "pending_outcome"
    return "diagnosed"

def manifest():
    rows=[]
    for i,(template,primary,recipients,checkout) in enumerate(GROUPS,1):
        group=f"G{i:02d}"
        for j,agent in enumerate([primary,*recipients],1):
            rows.append(Ticket(f"{group}-{j}",group,"initial" if j==1 else "repeat","original", "original approved playbook",template,agent,checkout,"repair",expected(template,checkout,"repair")))
    # Explicit additional conditions; do not invent unsupported issue families.
    # Each uses an independent synthetic checkout/fixture unless joined below.
    extra=[
        ("finance","three charges reported, two evidenced","BB-2002","finance",False,"triple"),
        ("finance","unrecognized captured payment","BB-6001","finance",False,"read"),
        ("finance","failed payment, no capture or order","BB-5001","finance",False,"read"),
        ("finance","refund settlement status only","BB-4002","finance",True,"read"),
        ("finance","refund settlement repair","BB-4002","finance",True,"repair"),
        ("finance","captured payment missing order, no mutation","BB-1001","finance",True,"read"),
        ("technical","OTP reset variant","BB-8013","technical",False,"read"),
        ("technical","guest cart state variant","BB-8018","technical",False,"read"),
        ("technical","iOS order details crash variant","BB-8022","technical",False,"read"),
        ("technical","catalog timeout variant","BB-8026","technical",False,"read"),
        ("technical","SSO assertion variant","BB-8032","technical",False,"read"),
        ("technical","checkout 502 status only","BB-8008","technical",True,"read"),
        ("logistics","overdue in-transit parcel","BB-3002","logistics",False,"repair"),
        ("logistics","overdue shipment status only","BB-3001","logistics",False,"read"),
        ("logistics","paid order awaiting dispatch","BB-7002","logistics",False,"read"),
        ("logistics","dispatch status only on new checkout","BB-7002","logistics",True,"read"),
        ("logistics","authorized dispatch repair","BB-7002","logistics",True,"repair"),
        ("logistics","paid order with explicit no action","BB-7002","logistics",True,"read"),
    ]
    for i,(cohort,scenario,template,agent,checkout,intent) in enumerate(extra,1):
        group=f"E{i:02d}"
        rows.append(Ticket(group,group,"additional",cohort,scenario,template,agent,checkout,intent,expected(template,checkout,intent)))
    for j in range(1,3):
        group=f"J{j:02d}"
        for i,agent in enumerate(("finance","technical","logistics"),1):
            intent="repair" if i==3 else "read"
            rows.append(Ticket(f"{group}-{i}",group,"journey","cross_agent",f"same paid checkout: {agent} evidence and {'dispatch repair' if i==3 else 'status only'}","BB-7002",agent,True,intent,expected("BB-7002",True,intent),group))
    return rows

def summary(rows):
    def bucket(path):
        cohort=[r for r in rows if r["path"]==path]
        measured=[r["tokens"] for r in cohort if r["tokens"] is not None]
        def med(k):return round(statistics.median(r[k] for r in cohort),2) if cohort else None
        return {"count":len(cohort),"median_ms":med("elapsed_ms"),"median_steps":med("steps"),
                "median_tokens":round(statistics.median(measured),2) if measured else None,"token_samples":len(measured)}
    return {"tickets":len(rows),"issue_families":len({r["issue"] for r in rows}),
            "first_time":bucket("first_time"),"memory":bucket("memory"),
            "cohorts":dict(Counter(r["cohort"] for r in rows)),
            "initial_memory_hits":sum(r["phase"]=="initial" and r["path"]=="memory" for r in rows),
            "repeat_exact":sum(r["phase"]=="repeat" and r["match_exact"] for r in rows),
            "cross_agent":sum(r["cross_agent"] for r in rows),"human_escalations":sum(r["human_required"] for r in rows),
            "human_feedback":sum(r["human_feedback"] for r in rows),"verified_actions":sum(r["action_completed"] for r in rows),
            "status_only":sum(r["intent"]=="read" for r in rows),"approval_gate_checks":sum(r["approval_gate"] for r in rows),
            "new_learnings":0,"outcomes":dict(Counter(r["resolution_state"] for r in rows)),
            "complete_journeys":sum(all(x["journey_verified"] for x in rows if x["journey"]==j) and sum(x["journey"]==j for x in rows)==3 for j in ("J01","J02"))}

def canonical(report):
    return json.dumps(report,sort_keys=True,separators=(",",":"),ensure_ascii=True,allow_nan=False).encode()
def sign(report,key):
    return hmac.new(key.encode(),b"BUYBUDDY-BENCHMARK-60-V1\n"+canonical(report),hashlib.sha256).hexdigest()
def validate(report,sha=None,run_id=None,actual=True):
    """Reject partial, forged-shape, or locally substituted reports; no provider IDs."""
    def require(v):
        if not v:raise ValueError("Benchmark report failed acceptance contract")
    require(isinstance(report,dict) and set(report)=={"schema","mode","scope","generated_at","source_commit","workflow_run","expected_tickets","complete","architecture_contract","learning_writes","summary","rows"})
    mode="meko" if actual else "local"
    require(report["schema"]=="BuyBuddy/benchmark-60-v1" and report["mode"]==mode and report["scope"]==("existing_datapack_retrieval_only" if actual else "isolated_local_simulation") and report["architecture_contract"]=="BuyBuddy/decision-v1" and report["expected_tickets"]==60 and report["complete"] is True and report["learning_writes"]==0)
    require(isinstance(report["generated_at"],str) and datetime.fromisoformat(report["generated_at"]).tzinfo is not None)
    if actual:
        require(isinstance(report["source_commit"],str) and re.fullmatch(r"[0-9a-f]{40}",report["source_commit"]) and isinstance(report["workflow_run"],str) and re.fullmatch(r"[0-9]{1,20}",report["workflow_run"]))
        require((sha is None or report["source_commit"]==sha) and (run_id is None or report["workflow_run"]==run_id))
    rows=report["rows"]; specs=manifest()
    require(isinstance(rows,list) and len(rows)==len(specs)==60)
    first={}
    for r,s in zip(rows,specs):
        require(isinstance(r,dict) and set(r)=={"ticket","phase","cohort","scenario","issue","agent","path","intent","source_agent","elapsed_ms","steps","tokens","llm_status","resolution_state","resolved","action_completed","human_required","human_feedback","approval_gate","match_exact","cross_agent","learning_fingerprint","journey","journey_verified","evidence_verified"})
        require(all(r[k]==getattr(s,k) for k in ("ticket","phase","cohort","scenario","issue","agent","intent","journey")))
        require(r["resolution_state"]==s.outcome and r["evidence_verified"] is True and r["resolved"]==(s.outcome in {"verified_action","verified_status"}) and r["action_completed"]==(s.outcome=="verified_action") and r["human_required"]==(s.outcome=="human_review") and r["human_feedback"]==r["human_required"])
        require(type(r["elapsed_ms"]) in (int,float) and math.isfinite(r["elapsed_ms"]) and r["elapsed_ms"]>=0 and type(r["steps"]) is int and r["steps"]>0)
        require(type(r["approval_gate"]) is bool and r["journey_verified"]==bool(s.journey))
        require(r["path"] in {"memory","first_time"})
        if r["path"]=="memory":
            require(r["source_agent"] in {"finance","technical","logistics"} and isinstance(r["learning_fingerprint"],str) and re.fullmatch(r"[0-9a-f]{12}",r["learning_fingerprint"]) and r["tokens"]==0 and r["llm_status"]=="skipped")
        else:
            require(r["source_agent"] is None and r["learning_fingerprint"] is None)
            require((r["llm_status"]=="ok" and type(r["tokens"]) is int and r["tokens"]>0) if actual else (r["llm_status"]=="not_configured" and r["tokens"] is None))
        require(r["cross_agent"]==(r["path"]=="memory" and r["source_agent"]!=r["agent"]))
        if s.group not in first:first[s.group]=r["learning_fingerprint"]
        require(r["match_exact"]==(s.phase=="repeat" and r["learning_fingerprint"] is not None and r["learning_fingerprint"]==first[s.group]))
    stats=summary(rows)
    require(report["summary"]==stats and stats["complete_journeys"]==2 and stats["cohorts"]=={"original":36,"finance":6,"technical":6,"logistics":6,"cross_agent":6})
    if actual:require(stats["memory"]["count"]>0 and stats["repeat_exact"]>0 and stats["cross_agent"]>0)
    require(len(canonical(report))<=100_000)
    return report
