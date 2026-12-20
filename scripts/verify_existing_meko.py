"""Verify already approved Meko learning across agent identities without writing learning."""
import asyncio
import os
import tempfile
import uuid
from pathlib import Path
from buybuddy.cases import CASES,is_applicable
from buybuddy.engine import Engine
from buybuddy.memory import MekoMemory
from buybuddy.store import Store

async def main():
    required=("MEKO_API_KEY","MEKO_DATAPACK_ID")
    if not all(os.getenv(k,"").strip() for k in required):
        raise SystemExit("Missing private Meko configuration")
    meko=MekoMemory(os.environ["MEKO_URL"],os.environ["MEKO_API_KEY"],os.environ["MEKO_DATAPACK_ID"])
    if not (await meko.check())["ok"]:
        raise SystemExit("Meko connection failed")
    complete=True
    with tempfile.TemporaryDirectory() as folder:
        engine=Engine(Store(Path(folder)/"verify.sqlite3"),meko)
        for a,b,agent in (("BB-1001","BB-1002","technical"),("BB-7001","BB-7002","logistics")):
            case=CASES[b]
            tag=uuid.uuid4().hex
            source=await meko.search(case.issue,"finance",tag+"-finance")
            recipient=await meko.search(case.issue,agent,tag+"-"+agent)
            if source.status!="ok" or recipient.status!="ok":
                print(f"FAIL: {a} → {b} provider search failed")
                complete=False
                continue
            def approved(r):
                return is_applicable(r,case) and r.get("source_agent")=="finance" and r.get("reviewed_by")=="human"
            ids={r["resolution_id"] for r in source.records if approved(r)}
            matched={r["resolution_id"] for r in recipient.records if approved(r)} & ids
            if not matched:
                print(f"FAIL: {a} → {b} no shared Finance-approved record retrieved")
                complete=False
                continue
            result=await engine.chat("synthetic case "+b,agent)
            if not (result.get("path")=="memory" and result["agent"]==agent
                    and result["events"][0]["status"]=="match" and result["memory"]["resolution_id"] in matched
                    and result["operational"]["valid"] and result["metrics"]["tokens"]==0
                    and result["metrics"]["llm_used"] is False):
                print(f"FAIL: {a} → {b} exact reuse not verified")
                complete=False
                continue
            print(f"PASS: {a} → {b} Finance → {agent.title()}, same human-approved Meko resolution, current database evidence verified, zero model tokens, {result['metrics']['elapsed_ms']:.2f} ms")
    if not complete:
        raise SystemExit("Incomplete cross-agent reuse verification; no approved learning written")
    print("PASS: both cross-agent Meko pairs verified; no approved learning written; no cold timing claimed.")

if __name__=="__main__":
    asyncio.run(main())
