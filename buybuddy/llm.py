"""Optional model selects a bounded action and evidence references, never real actions."""
import json
import os
import httpx
from .cases import NEXT_STEPS, guidance

async def investigate(case, customer_goal=None):
    key=os.getenv("LLM_API_KEY","").strip()
    if not key:
        return {"used":False,"status":"not_configured","tokens":None,"summary":None,"choice":0}
    base=os.getenv("LLM_BASE_URL","https://api.openai.com/v1").rstrip("/")
    model=os.getenv("LLM_MODEL","gpt-4.1-mini")
    # Official OpenAI-compatible endpoints support JSON object mode. Preserve
    # compatibility with other configured providers by leaving it optional there.
    options={}
    if base in {"https://api.groq.com/openai/v1","https://api.openai.com/v1"}:
        options["response_format"]={"type":"json_object"}
    if base=="https://api.groq.com/openai/v1" and model in {"openai/gpt-oss-20b","openai/gpt-oss-120b"}:
        options["reasoning_effort"]="medium" if model=="openai/gpt-oss-120b" else "low"
        options["max_completion_tokens"]=2048
        options["stream"]=False
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            result=await client.post(base+"/chat/completions",headers={"Authorization":f"Bearer {key}"},json={
                "model":model,**options,"messages":[
                    {"role":"system","content":"Select the most relevant safe next step from the supplied list for this synthetic support case. Return JSON only: {\"choice\": integer index, \"evidence\": [zero-based evidence indexes]}. Never invent facts or propose actions outside the list."},
                    {"role":"user","content":json.dumps({"issue":case.issue,"evidence":case.evidence,"allowed_next_steps":NEXT_STEPS[case.issue], "customer_goal":customer_goal if customer_goal in {"refund","delivery","technical","payment","general"} else None})}]})
            if result.status_code==404 and base=="https://api.groq.com/openai/v1":
                # Check model visibility with the same credential; return only a
                # bounded diagnostic, never provider messages, lists or tokens.
                diagnostic="model_list_unavailable"
                try:
                    models=await client.get(base+"/models",headers={"Authorization":f"Bearer {key}"})
                    if models.status_code in (401,403):
                        diagnostic="model_list_unauthorized"
                    elif models.status_code==200:
                        entries=models.json().get("data")
                        if isinstance(entries,list):
                            diagnostic=("listed_model_completion_not_found" if any(isinstance(entry,dict) and entry.get("id")==model for entry in entries) else "model_not_listed")
                except Exception:
                    pass
                return {"used":True,"status":"error","tokens":None,"summary":None,"model":model,"choice":0,"diagnostic":diagnostic}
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
    except httpx.HTTPStatusError as exc:
        # A status code is safe to publish; never emit response bodies or headers.
        code=exc.response.status_code
        diagnostic={400:"bad_request",401:"unauthorized",403:"forbidden",404:"not_found",429:"rate_limit"}.get(code,"provider_http_error")
    except httpx.TimeoutException:
        diagnostic="timeout"
    except httpx.RequestError:
        diagnostic="network_error"
    except Exception:
        diagnostic="unexpected_response"
    return {"used":True,"status":"error","tokens":None,"summary":None,"model":model,"choice":0,"diagnostic":diagnostic}
