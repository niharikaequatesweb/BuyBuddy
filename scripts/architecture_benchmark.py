"""36 controlled local investigations (18 isolated cold/warm pairs).

Does not load .env, connect to Meko, enable an LLM or touch an existing DB.
Fifteen fixture issue families and three owned simulated corrective journeys.
"""
import argparse
import asyncio
from collections import defaultdict, Counter
import json
import os
from pathlib import Path
import statistics
import tempfile
from buybuddy.cases import CASES
from buybuddy.engine import Engine
from buybuddy.memory import LocalMemory
from buybuddy.store import Store

async def run():
    os.environ["LLM_API_KEY"]=""
    rows=[]
    issues=defaultdict(list)
    for case in CASES.values():issues[case.issue].append(case)
    scenarios=[(issue,cases[0],cases[1] if len(cases)>1 else None,None) for issue,cases in issues.items()]
    scenarios.extend((issue,CASES[ref],None,prompt) for issue,ref,prompt in [
        ("refund_pending","BB-4001","Please reconcile my pending refund"),
        ("paid_order_unshipped","BB-7002","Please release dispatch for my stuck order"),
        ("checkout_502","BB-8007","Please repair my failed checkout")])
    with tempfile.TemporaryDirectory() as temp:
        for index,(issue,c1,c2,prompt) in enumerate(scenarios,1):
            s=Store(Path(temp)/f"pair-{index}.sqlite")
            e=Engine(s,LocalMemory(s))
            if prompt:
                refs=[e.operational.simulate([{"product_id":"P-001","quantity":1}],owner,issue)["checkout_id"]
                      for owner in ("C-0001","C-0002")]
                a1=c1.agent;a2=c1.handoff or a1
                cold=await e.chat(prompt+" "+refs[0],a1,customer_session="C-0001")
            else:
                a1=c1.agent;a2=(c2.agent if c2 else c1.agent)
                if a1==a2 and c1.handoff:a2=c1.handoff
                if c2:refs=[c1.id,c2.id]
                else:
                    with e.operational.connect(True) as db:
                        extra=db.execute("SELECT support_id FROM support_tickets WHERE template_id=? AND support_id<>? ORDER BY support_id LIMIT 1",(c1.id,c1.id)).fetchone()[0]
                    refs=[c1.id,extra]
                cold=await e.chat("Investigate "+refs[0],a1)
            assert cold["path"]=="first_time", cold
            approval=await e.review(cold["ticket_id"],True,True,1)
            assert approval["status"]=="approved", approval
            warm=await e.chat((prompt if prompt else "Review a similar problem")+" "+refs[1],a2,
                              customer_session="C-0002" if prompt else None)
            assert warm["path"]=="memory",warm
            assert warm["memory"]["resolution_id"]==approval["memory"]["resolution_id"]
            if prompt:
                for r in (cold,warm):assert r["metrics"]["action_completed"] and e.actions.receipt(r["case_id"],r["ticket_id"])
            for phase,r in (("cold",cold),("warm",warm)):
                rows.append({"pair":index,"phase":phase,"scenario":"corrective" if prompt else "fixture",**r["metrics"]})
    def summarize(phase):
        group=[r for r in rows if r["phase"]==phase]
        return {"runs":len(group),"median_ms":round(statistics.median(r["elapsed_ms"] for r in group),2),
                "outcomes":dict(Counter(r["resolution_state"] for r in group)),
                "verified_actions":sum(r["action_completed"] for r in group),
                "cross_agent_reuse":sum(r["cross_agent_memory"] for r in group),
                "model_calls":sum(r["llm_used"] for r in group)}
    return {"schema":"BuyBuddy/architecture-local-v1","mode":"local","pairs":len(scenarios),
            "cold":summarize("cold"),"warm":summarize("warm"),"rows":rows,
            "limitations":"Disposable SQLite and LocalMemory, no actual Meko or LLM. Fixture diagnosis is not a verified fix. Timing is environment-specific."}

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path);args=p.parse_args()
    report=asyncio.run(run());encoded=json.dumps(report,indent=2)
    if args.out:args.out.parent.mkdir(parents=True,exist_ok=True);args.out.write_text(encoded+"\n")
    print(json.dumps({k:v for k,v in report.items() if k!="rows"},indent=2))
