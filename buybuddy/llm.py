"""Optional real model call; no raw customer text, tools, or payment identifiers sent."""
import os
import httpx

async def investigate(case):
    key=os.getenv("LLM_API_KEY","").strip()
    if not key:
        return {"used":False,"status":"not_configured","tokens":None,"summary":None}
    base=os.getenv("LLM_BASE_URL","https://api.openai.com/v1").rstrip("/")
    model=os.getenv("LLM_MODEL","gpt-4.1-mini")
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            result=await client.post(base+"/chat/completions",headers={"Authorization":f"Bearer {key}"},json={
                "model":model,"messages":[
                    {"role":"system","content":"You are a synthetic e-commerce support investigator. Given only mock evidence, summarize which checks matter in 2 concise sentences. Do not make promises, execute actions, offer invented facts, or include customer identifiers."},
                    {"role":"user","content":"Mock issue: "+case.issue+"\nEvidence:\n"+"\n".join(case.evidence)}]})
            result.raise_for_status()
            payload=result.json()
            usage=payload.get("usage") or {}
            tokens=usage.get("total_tokens")
            return {"used":True,"status":"ok","tokens":tokens if isinstance(tokens,int) else None,
                    "summary":payload["choices"][0]["message"]["content"],"model":model,
                    "input_tokens":usage.get("prompt_tokens"),"output_tokens":usage.get("completion_tokens")}
    except Exception:
        return {"used":True,"status":"error","tokens":None,"summary":None,"model":model}
