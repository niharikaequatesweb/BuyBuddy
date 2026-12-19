"""Private, bounded live verification for BuyBuddy. No secrets in output.
Run only against a dedicated synthetic test datapack, never the public demo.
"""
import argparse
import asyncio
import json
import os
import tempfile
import time
from pathlib import Path
from dotenv import load_dotenv
from buybuddy.cases import CASES
from buybuddy.engine import Engine
from buybuddy.memory import MekoMemory
from buybuddy.store import Store
from buybuddy.llm import investigate

async def verify(write,resume=False):
    required=("MEKO_API_KEY","MEKO_DATAPACK_ID","LLM_API_KEY","REVIEW_TOKEN")
    missing=[k for k in required if not os.getenv(k,"").strip()]
    if missing:raise SystemExit("Missing private .env variables: "+", ".join(missing))
    if os.getenv("MEMORY_MODE")!="meko":raise SystemExit("Set MEMORY_MODE=meko for live verification.")
    meko=MekoMemory(os.getenv("MEKO_URL","https://mcp.mekodata.ai/mcp"),os.environ["MEKO_API_KEY"],os.environ["MEKO_DATAPACK_ID"])
    check=await meko.check()
    if not check.get("ok"):raise SystemExit("Meko connectivity/read failed: "+check["message"])
    print("PASS: Meko tool discovery and datapack read.")
    if not write:
        llm=await investigate(CASES["BB-1001"])
        if llm.get("status")!="ok":raise SystemExit("LLM failed or invalid response: "+llm.get("diagnostic",llm["status"]))
        print("PASS: real LLM call, validated action and evidence; reported tokens:",llm["tokens"])
        print("No approved memory was written. To test writes use --confirm-private-datapack-write.")
        return
    with tempfile.TemporaryDirectory() as folder:
        engine=Engine(Store(Path(folder)/"isolation.sqlite3"),meko)
        results=[]
        # Establish both truly cold, successful LLM investigations before any
        # synthetic write. A failed second LLM must not create a partial write.
        prepared=[]
        for a,b,recipient in (("BB-1001","BB-1002","technical"),("BB-7001","BB-7002","logistics")):
            cold=await engine.chat("synthetic case "+a,"finance")
            if resume and a=="BB-1001":
                # The previous write returned an unrecognized response. Never
                # retry it blindly. Require exact current Finance memory reuse.
                mem=cold.get("memory") or {}
                if (cold.get("path")!="memory" or mem.get("source_agent")!="finance"
                    or mem.get("reviewed_by")!="human" or cold["events"][0]["status"]!="match"):
                    raise SystemExit("Previous uncertain write not found; use a fresh private test datapack.")
                prepared.append((a,b,recipient,cold,sorted({e["agent"] for e in cold["events"]}),True))
                continue
            if cold.get("path")!="first_time":raise SystemExit("Cold check failed for "+a+". Use a fresh test datapack with no previous BuyBuddy learning.")
            if cold["llm"]["status"]!="ok":raise SystemExit("Live LLM not verified; no new learning approved for "+a+"; LLM diagnostic: "+cold["llm"].get("diagnostic",cold["llm"]["status"]))
            agents=sorted({e["agent"] for e in cold["events"]})
            if a=="BB-7001" and agents!=["finance","logistics","technical"]:raise SystemExit("All three agent traces were not observed.")
            prepared.append((a,b,recipient,cold,agents,False))
        print("PASS: prepared cases and required real LLM decisions verified before writes.")
        for a,b,recipient,cold,agents,existing in prepared:
            if existing:
                record=cold["memory"]["resolution_id"]
            else:
                approved=await engine.review(cold["ticket_id"],True,True,1)
                if approved.get("status")!="approved":raise SystemExit("Meko memory write was not confirmed: "+approved.get("status","unknown"))
                record=approved["memory"]["resolution_id"]
            deadline=time.monotonic()+90
            while True:
                search=await meko.search(CASES[b].issue,recipient,cold["ticket_id"]+"-readback-"+recipient)
                if search.status!="ok":raise SystemExit("Meko readback failed; inspect the private portal.")
                if any(r.get("resolution_id")==record for r in search.records):break
                if time.monotonic()>deadline:raise SystemExit("Meko indexing did not expose the approved record in 90 seconds; inspect portal before retrying.")
                await asyncio.sleep(5)
            warm=await engine.chat("synthetic case "+b,recipient)
            if (warm["path"]!="memory" or warm["agent"]!=recipient
                or warm["events"][0]["agent"]!=recipient or warm["events"][0]["status"]!="match"
                or warm["memory"]["resolution_id"]!=record or warm["memory"]["source_agent"]!="finance"):
                raise SystemExit("Cross-agent exact reuse not verified.")
            results.append({"cold_case":a,"warm_case":b,"agents":agents,"recipient":recipient,"learning_id":record,"provider_ref":warm["memory"].get("provider_ref"),"reused_existing":existing,"cold_ms":None if existing else cold["metrics"]["elapsed_ms"],"warm_ms":warm["metrics"]["elapsed_ms"],"cold_tokens":None if existing else cold["metrics"]["tokens"],"warm_tokens":warm["metrics"]["tokens"],"escalation_required":warm["human_required"]})
            print("PASS:",a,"->",b,"exact Meko learning reused by",recipient)
        print(json.dumps({"mode":"live_meko","method":"resumed first pair; only new cold timing measured" if resume else "two synthetic paired cases; excludes approval and indexing wait; not a production benchmark","results":results},indent=2))

if __name__=="__main__":
    load_dotenv()
    parser=argparse.ArgumentParser()
    parser.add_argument("--confirm-private-datapack-write",action="store_true",help="Explicitly authorize two synthetic memory writes to your fresh private datapack.")
    parser.add_argument("--resume-first-pair",action="store_true",help="Require previously approved Finance memory for first pair; never write it again.")
    args=parser.parse_args()
    if args.resume_first_pair and not args.confirm_private_datapack_write:parser.error("resume requires approved private write for remaining pair")
    asyncio.run(verify(args.confirm_private_datapack_write,args.resume_first_pair))
