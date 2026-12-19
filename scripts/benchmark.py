"""Reproducible paired synthetic benchmark. Never clears Meko data."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import statistics
import tempfile
import time
from dotenv import load_dotenv
from buybuddy.cases import CASES
from buybuddy.engine import Engine
from buybuddy.memory import LocalMemory,MekoMemory
from buybuddy.store import Store

def stats(rows):
    values=[r["elapsed_ms"] for r in rows]
    tokens=[r["tokens"] for r in rows if r["tokens"] is not None]
    return {"n":len(values),"median_ms":statistics.median(values),"min_ms":min(values),"max_ms":max(values),
            "token_sample_count":len(tokens),"median_tokens":statistics.median(tokens) if tokens else None,
            "model_calls":sum(r["llm_used"] for r in rows),"verified_fixture_outcomes":sum(r["resolved"] for r in rows)}

async def run(args):
    cold, warm=[],[]
    with tempfile.TemporaryDirectory() as tmp:
        for i in range(args.pairs):
            store=Store(Path(tmp)/f"pair-{i}.sqlite3")
            provider=LocalMemory(store)
            if args.meko:
                provider=MekoMemory(os.getenv("MEKO_URL","https://mcp.mekodata.ai/mcp"),os.getenv("MEKO_API_KEY",""),os.getenv("MEKO_DATAPACK_ID",""))
                if not (await provider.check())["ok"]: raise RuntimeError("Private Meko connectivity not verified.")
            engine=Engine(store,provider)
            c=await engine.chat("payment deducted but no order BB-1001","finance")
            if c.get("path")!="first_time": raise RuntimeError("Cold control failed: use a fresh dedicated datapack; no memory is deleted.")
            decision=await engine.review(c["ticket_id"],True,True,1)
            if decision["status"]!="approved": raise RuntimeError("Learning write not confirmed.")
            if args.meko:
                # Wait for eventual indexing outside the timed warm investigation.
                deadline=time.monotonic()+90
                while True:
                    check=await provider.search("payment_order_mismatch","technical",f"{c['ticket_id']}-poll")
                    if check.status!="ok": raise RuntimeError("Meko retrieval failed.")
                    if any(r.get("resolution_id")==decision["memory"]["resolution_id"] for r in check.records):break
                    if time.monotonic()>=deadline:raise RuntimeError("Meko write not searchable within 90 seconds.")
                    await asyncio.sleep(3)
            w=await engine.chat("app checkout no order BB-1002","technical")
            if w.get("path")!="memory" or w["memory"]["source_agent"]!="finance" or w["memory"]["resolution_id"]!=decision["memory"]["resolution_id"]:
                raise RuntimeError("Cross-agent reuse not verified.")
            cold.append(c["metrics"]);warm.append(w["metrics"])
    c,w=stats(cold),stats(warm)
    return {"mode":"meko" if args.meko else "local","model_configured":bool(os.getenv("LLM_API_KEY")),
            "method":"paired finance cold/technical warm; isolated SQLite per pair; excludes approval and indexing wait",
            "cold":c,"warm":w,"median_latency_reduction_pct":round(100*(1-w["median_ms"]/c["median_ms"]),2) if c["median_ms"] else None,
            "median_token_reduction_pct":round(100*(1-w["median_tokens"]/c["median_tokens"]),2) if c["median_tokens"] and w["median_tokens"] is not None else None,
            "limitations":"Synthetic fixtures only. Not customer accuracy or production savings. Local mode never measures Meko. Missing token counts remain null.",
            "runs":{"cold":cold,"warm":warm}}

if __name__=="__main__":
    load_dotenv()
    p=argparse.ArgumentParser();p.add_argument("--pairs",type=int,default=10);p.add_argument("--meko",action="store_true");p.add_argument("--confirm-private-fresh-datapack",action="store_true");p.add_argument("--out",type=Path)
    args=p.parse_args()
    if not 1<=args.pairs<=100:p.error("pairs must be 1–100")
    if args.meko and (args.pairs!=1 or not args.confirm_private_fresh_datapack):p.error("Live mode writes one learning: use --pairs 1 --confirm-private-fresh-datapack. Repeat with fresh datapacks.")
    result=asyncio.run(run(args));encoded=json.dumps(result,indent=2)
    if args.out:args.out.parent.mkdir(parents=True,exist_ok=True);args.out.write_text(encoded+"\n")
    print(encoded)
