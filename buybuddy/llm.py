"""Optional model selects a bounded action and evidence references, never real actions."""
import json
import os
import httpx
from .cases import NEXT_STEPS, guidance

async def investigate(case):
    key=os.getenv("LLM_API_KEY","").strip()
    if not key:
        return {"used":False,"status":"not_configured","tokens":None,"summary":None,"choice":0}
    base=os.getenv("LLM_BASE_URL","https://api.openai.com/v1").rstrip("/")
    model=os.getenv("LLM_MODEL","gpt-4.1-mini")
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            result=await client.post(base+"/chat/completions",headers={"Authorization":f"Bearer {key}"},json={
                "model":model,"messages":[
                    {"role":"system","content":"Select the most relevant safe next step from the supplied list for this synthetic support case. Return JSON only: {\"choice\": integer index, \"evidence\": [zero-based evidence indexes]}. Never invent facts or propose actions outside the list."},
                    {"role":"user","content":json.dumps({"issue":case.issue,"evidence":case.evidence,"allowed_next_steps":NEXT_STEPS[case.issue]})}]})
            result.raise_for_status()
            payload=result.json()
            usage=payload.get("usage") or {}
            tokens=usage.get("total_tokens")
            measured={"used":True,"tokens":tokens if type(tokens) is int and tokens>=0 else None,
                      "model":model,"input_tokens":usage.get("prompt_tokens"),"output_tokens":usage.get("completion_tokens")}
            try:
                decision=json.loads(payload["choices"][0]["message"]["content"])
                choice, refs=decision["choice"],decision["evidence"]
                if type(choice) is not int or not 0<=choice<len(NEXT_STEPS[case.issue]) or not isinstance(refs,list) or not refs or not all(type(i) is int and 0<=i<len(case.evidence) for i in refs):
                    raise ValueError("invalid model decision")
                return {**measured,"status":"ok","choice":choice,"summary":guidance(case,choice),"evidence_refs":[case.evidence[i] for i in sorted(set(refs))]}
            except (ValueError,TypeError,KeyError,IndexError):
                return {**measured,"status":"invalid_output","choice":0,"summary":None}
    except Exception:
        return {"used":True,"status":"error","tokens":None,"summary":None,"model":model,"choice":0}
