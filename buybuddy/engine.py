import asyncio
import re
import time
import uuid
import statistics
from .cases import CASES, PLAYBOOKS, learning_for, is_applicable, infer_case, guidance, NEXT_STEPS
from .llm import investigate

AGENTS={"finance":"Finance","technical":"Technical","logistics":"Logistics"}
def choose_agent(text,case,category=None):
    eligible={case.agent} if not case.handoff else {case.agent,case.handoff}
    if category in eligible: return category
    lower=text.lower()
    if case.issue=="payment_order_mismatch":
        if any(x in lower for x in ("checkout","app","technical")): return "technical"
        return "finance" if any(x in lower for x in ("payment","bank","paid","debited","charge")) else case.agent
    return case.agent

class Engine:
    def __init__(self,store,memory):
        self.store,self.memory=store,memory
        self.review_lock=asyncio.Lock()
    async def chat(self,message,category=None,active_case=None):
        start=time.perf_counter()
        case, followup=infer_case(message,active_case)
        if case is None:
            return {"kind":"clarification","reply":"Tell me whether your issue is a payment, refund, dispute, checkout or delivery problem, or choose a synthetic case. Never share real payment details."}
        # An ongoing conversation uses its synthetic case context; follow-up is
        # an actual fresh lookup, not a claim that a prior result is current.
        primary=choose_agent(message,case,category)
        tid=uuid.uuid4().hex[:12]
        events=[]
        first=await self.memory.search(case.issue,primary,tid+"-"+primary)
        matched=next((r for r in first.records if is_applicable(r,case)),None) if first.status=="ok" else None
        events.append({"agent":primary,"action":"Search memory and policies","status":("match" if matched else "miss") if first.status=="ok" else "error","policy_hits":first.policy_hits,"policy_refs":first.policy_refs})
        llm={"used":False,"status":"skipped","tokens":0,"summary":None}
        review=False
        collaboration=None
        if first.status!="ok":
            path="retrieval_error"
            answer="Shared memory could not be verified. The case is paused rather than pretending this was a memory miss. "+(first.error or "")
        elif matched:
            path="memory"
            events.append({"agent":primary,"action":"Verify match against current mock evidence","status":"verified"})
            answer=case.response
        else:
            path="first_time"
            if case.handoff:
                collaboration=case.handoff if case.handoff!=primary else ("technical" if primary=="finance" else "finance")
                secondary=await self.memory.search(case.issue,collaboration,tid+"-"+collaboration)
                other=next((r for r in secondary.records if is_applicable(r,case)),None) if secondary.status=="ok" else None
                events.append({"agent":collaboration,"action":"Handoff: search memory and verify case context","status":("match" if other else "miss") if secondary.status=="ok" else "error","policy_hits":secondary.policy_hits,"policy_refs":secondary.policy_refs})
                if secondary.status!="ok":
                    path="retrieval_error"
                    answer="A collaborating agent could not verify shared memory. This case is paused for review."
                elif other:
                    path="memory"
                    matched=other
                    answer=case.response
            if path=="first_time":
                llm=await investigate(case)
                events.append({"agent":primary,"action":"Investigate fresh synthetic evidence","status":"verified" if case.verified else "escalated"})
                answer=case.response
                review=True
                self.store.ticket(tid,{"case_id":case.id,"agent":primary,"memory_mode":self.memory.mode,"conversation_id":first.conversation_id,
                    "learning":learning_for(case,primary,tid),"human_required":not case.verified,"suggested_step":llm.get("choice",0)})
        if path=="memory" and not case.verified:
            review=True
            self.store.ticket(tid,{"case_id":case.id,"agent":primary,"memory_mode":self.memory.mode,"conversation_id":first.conversation_id,
                "learning":learning_for(case,primary,tid),"human_required":True})
        # Memory reuse never bypasses current-case guardrails.
        if path!="retrieval_error" and not case.verified:
            events.append({"agent":primary,"action":"Human review required; no automatic refund","status":"escalated"})
        if path!="retrieval_error":
            choice=matched.get("next_step",0) if matched else llm.get("choice",0)
            answer += " Next step: "+guidance(case,choice)
        elapsed=round((time.perf_counter()-start)*1000,2)
        metric={"ticket_id":tid,"case_id":case.id,"agent":primary,"issue":case.issue,"path":path,
            "memory_mode":self.memory.mode,"elapsed_ms":elapsed,"tokens":llm["tokens"],"llm_status":llm["status"],
            "llm_used":llm["used"],"resolved":case.verified and path!="retrieval_error"}
        self.store.add_metric(tid,metric)
        result={"kind":"case","ticket_id":tid,"case_id":case.id,"agent":primary,"collaboration":collaboration,
            "path":path,"reply":answer,"evidence":list(case.evidence),"events":events,"memory":matched,
            "review_pending":review,"human_required":not case.verified,"review_record":learning_for(case,primary,tid) if review else None,
            "llm":llm,"metrics":metric,"followup":followup,"synthetic":True,"next_steps":list(NEXT_STEPS[case.issue]),"suggested_step":llm.get("choice",0)}
        self.store.save_investigation(tid,result)
        return result
    async def review(self,tid,approve,verified,next_step=None,review_note=None):
        async with self.review_lock:
            payload,state=self.store.read_ticket(tid)
            if payload is None: return {"ok":False,"status":"missing","message":"Unknown ticket."}
            if payload.get("memory_mode")!=self.memory.mode: return {"ok":False,"status":"wrong_mode","message":"Review in the same memory mode in which this case was created."}
            if state!="pending": return {"ok":False,"status":state,"message":"Ticket already handled or write outcome uncertain. Inspect memory before retrying."}
            if not approve:
                self.store.set_review(tid,"pending","rejected")
                return {"ok":True,"status":"rejected","message":"Rejected; no learning stored."}
            if not verified:
                return {"ok":False,"status":"pending","message":"Reviewer must confirm the mock evidence before approval; no payment action is authorized."}
            case=CASES[payload["case_id"]]
            if next_step is not None and (type(next_step) is not int or not 0<=next_step<len(NEXT_STEPS[case.issue])):
                return {"ok":False,"status":"pending","message":"Choose a supported next step."}
            if review_note:
                review_note=review_note.strip()
                # Deliberately restrict this field to generalized synthetic notes.
                if len(review_note)>240 or not re.fullmatch(r"[A-Za-z ,.;!?()\-']+",review_note) or re.search(r"password|secret|otp|api.key|card number|email address",review_note,re.I):
                    return {"ok":False,"status":"pending","message":"Use a short generalized synthetic observation with no identifiers, URLs, numbers or credentials."}
            # Claim the review before external writes; uncertain writes must not be repeated.
            if not self.store.set_review(tid,"pending","writing"): return {"ok":False,"status":"busy","message":"Review in progress."}
            selected=next_step if next_step is not None else payload.get("suggested_step",0)
            learning={**payload["learning"],"next_step":selected,"reviewed_by":"human","reviewed_guidance":guidance(case,selected)}
            if review_note: learning["review_note"]=review_note
            # A fresh check avoids duplicating an already approved reusable resolution.
            search=await self.memory.search(learning["issue"],payload["agent"],tid+"-review")
            if search.status!="ok":
                self.store.set_review(tid,"writing","pending")
                return {"ok":False,"status":"pending","message":"Could not verify whether the learning already exists. No write attempted."}
            existing=next((r for r in search.records if is_applicable(r,CASES[payload["case_id"]])),None)
            if existing and (next_step is None or existing.get("next_step",0)==next_step) and (not review_note or existing.get("review_note")==review_note):
                self.store.set_review(tid,"writing","approved_existing")
                return {"ok":True,"status":"approved_existing","message":"An applicable approved learning already exists; no duplicate write.","memory":existing}
            try:
                result=await self.memory.add(learning,payload["agent"],payload["conversation_id"])
            except Exception:
                self.store.set_review(tid,"writing","write_uncertain")
                return {"ok":False,"status":"write_uncertain","message":"Learning write not confirmed. Inspect the Meko portal before another attempt."}
            self.store.record_learning(learning,result,self.memory.mode)
            self.store.set_review(tid,"writing","approved")
            return {"ok":True,"status":"approved","message":"Approved reusable learning stored in "+self.memory.mode+".","memory":{**learning,**result}}
    def metrics(self):
        events=self.store.metrics()
        buckets={}
        for path in ("first_time","memory"):
            rows=[x for x in events if x["path"]==path and x["memory_mode"]==self.memory.mode]
            tokens=[x["tokens"] for x in rows if x["tokens"] is not None and x["llm_status"] in ("ok","skipped","invalid_output")]
            buckets[path]={"count":len(rows),"median_ms":round(statistics.median(x["elapsed_ms"] for x in rows),2) if rows else None,
                           "median_tokens":statistics.median(tokens) if tokens else None,"measured_token_runs":len(tokens),"min_ms":min((x["elapsed_ms"] for x in rows),default=None),"max_ms":max((x["elapsed_ms"] for x in rows),default=None),"verified_count":sum(x["resolved"] for x in rows),"model_calls":sum(x["llm_used"] for x in rows)}
        return {"summary":buckets,"runs":[x for x in events if x["memory_mode"]==self.memory.mode]}

