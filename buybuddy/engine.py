import asyncio
import re
import time
import uuid
from dataclasses import replace
import statistics
from .cases import CASES, PLAYBOOKS, learning_for, is_applicable, infer_case, guidance, NEXT_STEPS
from .llm import investigate
from .operational import OperationalDB

AGENTS={"finance":"Finance","technical":"Technical","logistics":"Logistics"}
def choose_agent(text,case,category=None):
    eligible={case.agent,*case.collaborators}
    if case.handoff:eligible.add(case.handoff)
    if category in eligible: return category
    lower=text.lower()
    if case.issue=="payment_order_mismatch":
        if any(x in lower for x in ("checkout","app","technical")): return "technical"
        return "finance" if any(x in lower for x in ("payment","bank","paid","debited","charge")) else case.agent
    return case.agent

class Engine:
    def __init__(self,store,memory,review_checkpoint=None):
        self.review_checkpoint=review_checkpoint
        self.store,self.memory=store,memory
        self.review_lock=asyncio.Lock()
        self.operational=OperationalDB(store.path)
    async def chat(self,message,category=None,active_case=None,active_ticket=None,customer_session=None):
        start=time.perf_counter()
        # Explicit order/checkout references always win over symptom-only example routing.
        refs=re.findall(r"\b(?:CHK|ORD|SUP)-[A-Z0-9]{5,12}\b|\bBB-\d{4}\b",message.upper())
        if len(set(refs))>1:
            return {"kind":"clarification","reply":"Please provide only one demo order, checkout or support reference."}
        ref=refs[0] if refs else None
        if not ref and active_case and active_case not in CASES:
            ref=active_case
        if ref:
            record=self.operational.resolve(ref)
            if not record:
                return {"kind":"clarification","reply":"I found no matching synthetic order or checkout. Please check the reference in the demo order list."}
            template=CASES["BB-1003"] if self.operational.repair_receipt(ref) else CASES.get(record["template_id"] or "BB-1003")
            case,followup=template,not refs and bool(active_case)
        else:
            case,followup=infer_case(message,active_case)
            ref=case.id if case else None
        template=case
        if case:
            case,operational=self.operational.grounded_case(ref,case)
            if not case:
                return {"kind":"clarification","reply":"No operational evidence is available for that synthetic case."}
        if case is None:
            return {"kind":"clarification","reply":"Tell me whether your issue is a payment, refund, dispute, checkout or delivery problem, or choose a synthetic case. Never share real payment details."}
        # A dissatisfied customer is not a fresh investigation and should not
        # receive the identical fixture response or inflate benchmark counts.
        if followup:
            previous=self.store.read_investigation(active_ticket) if active_ticket else None
            if previous and (previous["case_id"]!=case.id or previous["metrics"]["memory_mode"]!=self.memory.mode):previous=None
            dissatisfied=bool(re.search(r"not helpful|not satisfied|unhelpful|useless|human|speak to|agent please|still (?:wrong|unresolved)",message,re.I))
            if dissatisfied:
                queued=bool(previous and self.store.mark_customer_feedback(active_ticket,case.id,self.memory.mode))
                reply="I’m sorry — repeating the same answer isn’t helpful. "
                if case.issue=="duplicate_charge":
                    count=previous.get("reported_charge_count") if previous else None
                    if count and count!=2:reply+=f"You reported {count} charges, while this demo audit confirms only two. The additional charge is unverified. "
                    reply+="Can you clarify whether the additional entry is pending or completed? Please do not share card details or codes. "
                else:reply+="Tell me which part is still unresolved: the status, the next step, or the evidence? "
                reply+=("I recorded your request for further human assistance in the demo investigation inbox." if queued else "Please select the synthetic case again so the employee view can track the request.")
                return {"kind":"followup","case_id":case.id,"ticket_id":active_ticket if queued else None,"path":"followup","reply":reply,"human_required":True,"followup":True,"synthetic":True,"feedback_recorded":queued}
            if re.search(r"\b(when|how long|time|eta)\b",message,re.I):
                return {"kind":"followup","case_id":case.id,"ticket_id":active_ticket if previous else None,"reply":"I don’t have a verified completion time in this synthetic case. I won't invent a deadline. A specialist can confirm the status after the outstanding check.","followup":True,"synthetic":True}
            if not re.search(r"\b(status|update|why|what next|what now|should i|again)\b",message,re.I) and not re.search(r"refund|charge|payment|order|delivery|shipment|checkout|parcel|pending|completed",message,re.I):
                return {"kind":"clarification","reply":"I have your demo case context. What would you like me to clarify — the evidence, next step, or human specialist review?","followup":True,"synthetic":True}
        primary=choose_agent(message,case,category)
        tid=uuid.uuid4().hex[:12]
        events=[]
        reported_count=None
        if case.issue=="duplicate_charge":
            claim=re.search(r"\b(thrice|triple(?=\s+charg)|(?:three|four|five|six|seven|eight|nine|[3-9])(?=\s+(?:times|charges?)))\b",message,re.I)
            if claim:reported_count={"thrice":3,"triple":3,"three":3,"four":4,"five":5,"six":6,"seven":7,"eight":8,"nine":9}.get(claim.group(1).lower())
            if claim and reported_count is None:reported_count=int(claim.group(1))

        first=await self.memory.search(case.issue,primary,tid+"-"+primary)
        matched=next((r for r in first.records if is_applicable(r,case)),None) if first.status=="ok" and operational["valid"] else None
        events.append({"agent":primary,"action":"Search memory and policies","status":("match" if matched else "miss") if first.status=="ok" else "error","policy_hits":first.policy_hits,"policy_refs":first.policy_refs})
        for specialist in dict.fromkeys((primary,template.agent,template.handoff,*template.collaborators)):
            if specialist:
                data=operational["by_agent"][specialist]
                events.append({"agent":specialist,"action":"Read-only "+("PostgreSQL" if self.operational.backend=="postgresql" else "SQLite")+": "+", ".join(data["tables"]),"status":"verified" if operational["valid"] else "error","data_source":self.operational.backend})
        llm={"used":False,"status":"skipped","tokens":0,"summary":None}
        review=False
        collaboration=None
        if not operational["valid"]:
            path="retrieval_error"
            answer="Current operational records do not support the expected resolution. A specialist must investigate the discrepancy. No action or memory write has been authorized."
        elif first.status!="ok":
            path="retrieval_error"
            answer="Shared memory could not be verified. The case is paused rather than pretending this was a memory miss. "+(first.error or "")
        elif matched:
            path="memory"
            events.append({"agent":primary,"action":"Verify match against current operational evidence","status":"verified"})
            answer=case.response
        else:
            path="first_time"
            partners=[x for x in dict.fromkeys((case.agent,case.handoff,*case.collaborators)) if x and x!=primary]
            for partner in partners:
                if collaboration is None:collaboration=partner
                secondary=await self.memory.search(case.issue,partner,tid+"-"+partner)
                other=next((r for r in secondary.records if is_applicable(r,case)),None) if secondary.status=="ok" else None
                events.append({"agent":partner,"action":"Handoff: search memory and verify case context","status":("match" if other else "miss") if secondary.status=="ok" else "error","policy_hits":secondary.policy_hits,"policy_refs":secondary.policy_refs})
                if secondary.status!="ok":
                    path="retrieval_error"
                    answer="A collaborating agent could not verify shared memory. This case is paused for review."
                    break
                elif other:
                    path="memory"
                    matched=other
                    answer=case.response
                    break
            if path=="first_time":
                llm=await investigate(case)
                events.append({"agent":primary,"action":"Investigate fresh synthetic evidence","status":"verified" if case.verified else "escalated"})
                answer=case.response
                review=True
                self.store.ticket(tid,{"case_id":case.id,"template_id":template.id,"agent":primary,"memory_mode":self.memory.mode,"conversation_id":first.conversation_id,
                    "learning":learning_for(case,primary,tid),"human_required":not case.verified,"suggested_step":llm.get("choice",0)})
        if path=="memory" and not case.verified:
            review=True
            self.store.ticket(tid,{"case_id":case.id,"template_id":template.id,"agent":primary,"memory_mode":self.memory.mode,"conversation_id":first.conversation_id,
                "learning":learning_for(case,primary,tid),"human_required":True})
        # Memory reuse never bypasses current-case guardrails.
        if path!="retrieval_error" and not case.verified:
            events.append({"agent":primary,"action":"Human review required; no automatic action" if case.issue not in {"duplicate_charge","payment_dispute"} else "Human review required; no automatic refund","status":"escalated"})
        if path!="retrieval_error":
            choice=matched.get("next_step",0) if matched else llm.get("choice",0)
            answer += " Next step: "+guidance(case,choice)
            rec=operational["record"]
            answer += f" Verified demo checkout: {rec['checkout_id']} (INR {rec['amount']:,})."
            if rec["order_id"]: answer+=f" Order: {rec['order_id']}."
            if reported_count and reported_count!=2:
                answer=f"You reported being charged {reported_count} times. This synthetic record confirms only two captured charges; the additional charge or charges are unverified. Is the additional entry pending or completed? A human reviewer must reconcile the discrepancy. No refund has been issued."
                events.append({"agent":primary,"action":"Customer report differs from fixture evidence; escalate discrepancy","status":"escalated"})
        action=None
        if path in {"first_time","memory"} and customer_session and case.issue=="payment_order_mismatch" and operational["record"]["source"]=="store":
            # Search and evidence validation happen before executing a tightly scoped repair.
            action=self.operational.restore_paid_order(operational["record"]["checkout_id"],customer_session,tid)
            action=self.operational.repair_receipt(ref,tid) if action and action["ticket_id"]==tid else None
            if action:
                if path=="memory" and not matched.get("verified_action"):
                    # Earlier read-only learnings are valid search hits, but the first
                    # actual repair still needs a human-approved durable outcome.
                    review=True
                    self.store.ticket(tid,{"case_id":case.id,"template_id":template.id,"agent":primary,"memory_mode":self.memory.mode,"conversation_id":first.conversation_id,
                        "learning":learning_for(case,primary,tid),"human_required":False,"suggested_step":matched.get("next_step",0)})
                events.append({"agent":"technical","action":"Recreate missing order; independently verify order, items and payment","status":"verified"})
                answer=f"I restored your missing demo order {action['order_id']} using the payment already captured. No new charge was made. Your order is confirmed and ready for dispatch processing."
            else:
                events.append({"agent":"technical","action":"Automatic repair blocked; current payment or checkout needs review","status":"escalated"})
                answer="I checked your payment, but could not safely confirm the order repair. Please don't pay again. A specialist needs to review the purchase."
        elapsed=round((time.perf_counter()-start)*1000,2)
        metric={"ticket_id":tid,"case_id":case.id,"agent":primary,"issue":case.issue,"path":path,
            "memory_mode":self.memory.mode,"elapsed_ms":elapsed,"tokens":llm["tokens"],"llm_status":llm["status"],
            "llm_used":llm["used"],"steps":len(events),"action_completed":bool(action),"resolved":case.verified and path!="retrieval_error" and not (customer_session and case.issue=="payment_order_mismatch" and operational["record"]["source"]=="store" and not action)}
        self.store.add_metric(tid,metric)
        result={"kind":"case","ticket_id":tid,"case_id":case.id,"agent":primary,"collaboration":collaboration,
            "path":path,"reply":answer,"evidence":list(case.evidence),"events":events,"memory":matched,
            "operational":operational,"review_pending":review,"human_required":not case.verified or path=="retrieval_error","review_record":learning_for(case,primary,tid) if review else None,
            "llm":llm,"metrics":metric,"followup":followup,"synthetic":True,"next_steps":list(NEXT_STEPS[case.issue]),"suggested_step":llm.get("choice",0),"reported_charge_count":reported_count}
        if action:
            result["corrective_action"]=action
        elif customer_session and case.issue=="payment_order_mismatch" and operational["record"]["source"]=="store":
            result["human_required"]=True
            result["reply"]=answer
        if customer_session:result["customer_session"]=customer_session
        self.store.save_investigation(tid,result)
        return result
    async def review(self,tid,approve,verified,next_step=None,review_note=None,promote_shared=False):
        async with self.review_lock:
            payload,state=self.store.read_ticket(tid)
            if payload is None: return {"ok":False,"status":"missing","message":"Unknown ticket."}
            if payload.get("memory_mode")!=self.memory.mode: return {"ok":False,"status":"wrong_mode","message":"Review in the same memory mode in which this case was created."}
            if state!="pending": return {"ok":False,"status":state,"message":"Ticket already handled or write outcome uncertain. Inspect memory before retrying."}
            if not approve:
                self.store.set_review(tid,"pending","rejected")
                return {"ok":True,"status":"rejected","message":"Rejected; no learning stored."}
            if not verified:
                return {"ok":False,"status":"pending","message":"Reviewer must confirm the mock evidence before approval; no real action is authorized."}
            template=CASES.get(payload.get("template_id",payload["case_id"]))
            case,operational=self.operational.grounded_case(payload["case_id"],template) if template else (None,None)
            if template and template.issue=="payment_order_mismatch" and self.operational.repair_receipt(payload["case_id"],tid):
                case=replace(template,id=payload["case_id"])
                operational={"valid":True}
            if not case or not operational["valid"]:
                return {"ok":False,"status":"pending","message":"Current operational evidence no longer supports this learning. No write attempted."}
            if next_step is not None and (type(next_step) is not int or not 0<=next_step<len(NEXT_STEPS[case.issue])):
                return {"ok":False,"status":"pending","message":"Choose a supported next step."}
            if review_note:
                review_note=review_note.strip()
                # Deliberately restrict this field to generalized synthetic notes.
                if len(review_note)>240 or not re.fullmatch(r"[A-Za-z ,.;!?()\-']+",review_note) or re.search(r"password|secret|otp|api.key|card number|email address",review_note,re.I):
                    return {"ok":False,"status":"pending","message":"Use a short generalized synthetic observation with no identifiers, URLs, numbers or credentials."}
            # Claim the review before external writes; uncertain writes must not be repeated.
            if not self.store.set_review(tid,"pending","writing"): return {"ok":False,"status":"busy","message":"Review in progress."}
            # Persist the claim before any external learning write. If the app
            # crashes while Meko is writing, restoration must not retry blindly.
            if self.review_checkpoint and not await self.review_checkpoint():
                self.store.set_review(tid,"writing","pending")
                return {"ok":False,"status":"backup_pending","message":"Review paused until the Meko backup is verified. No learning write attempted."}
            selected=next_step if next_step is not None else payload.get("suggested_step",0)
            learning={**payload["learning"],"next_step":selected,"reviewed_by":"human","reviewed_guidance":guidance(case,selected)}
            repaired=template.issue=="payment_order_mismatch" and self.operational.repair_receipt(payload["case_id"],tid)
            if repaired:
                learning["verified_action"]="Restored the missing synthetic order from exactly one verified captured payment; matched original line items and confirmed no new charge."
            if review_note: learning["review_note"]=review_note
            # A fresh check avoids duplicating an already approved reusable resolution.
            search=await self.memory.search(learning["issue"],payload["agent"],tid+"-review")
            if search.status!="ok":
                self.store.set_review(tid,"writing","pending")
                return {"ok":False,"status":"pending","message":"Could not verify whether the learning already exists. No write attempted."}
            existing=next((r for r in search.records if is_applicable(r,case)),None)
            if existing and (next_step is None or existing.get("next_step",0)==next_step) and (not review_note or existing.get("review_note")==review_note) and (not repaired or existing.get("verified_action")==learning["verified_action"]):
                self.store.set_review(tid,"writing","approved_existing")
                return {"ok":True,"status":"approved_existing","message":"An applicable approved learning already exists; no duplicate write.","memory":existing}
            try:
                result=await self.memory.add(learning,payload["agent"],payload["conversation_id"])
            except Exception:
                self.store.set_review(tid,"writing","write_uncertain")
                return {"ok":False,"status":"write_uncertain","message":"Learning write not confirmed. Inspect the Meko portal before another attempt."}
            if promote_shared and self.memory.mode=="meko":
                # Promotion is one-way; no retry if the provider response is uncertain.
                try:
                    result["promotion_status"]=await self.memory.promote(result.get("provider_ref"))
                except Exception:
                    result["promotion_status"]="unconfirmed"
            self.store.record_learning(learning,result,self.memory.mode)
            self.store.set_review(tid,"writing","approved")
            return {"ok":True,"status":"approved","message":"Approved reusable learning stored in "+self.memory.mode+"."+(" Shared knowledge promotion: "+result["promotion_status"]+"." if "promotion_status" in result else ""),"memory":{**learning,**result}}
    def metrics(self):
        events=self.store.metrics()
        buckets={}
        for path in ("first_time","memory"):
            rows=[x for x in events if x["path"]==path and x["memory_mode"]==self.memory.mode]
            tokens=[x["tokens"] for x in rows if x["tokens"] is not None and x["llm_status"] in ("ok","skipped","invalid_output")]
            buckets[path]={"count":len(rows),"median_ms":round(statistics.median(x["elapsed_ms"] for x in rows),2) if rows else None,
                           "median_steps":statistics.median([x["steps"] for x in rows if "steps" in x]) if any("steps" in x for x in rows) else None,"median_tokens":statistics.median(tokens) if tokens else None,"measured_token_runs":len(tokens),"min_ms":min((x["elapsed_ms"] for x in rows),default=None),"max_ms":max((x["elapsed_ms"] for x in rows),default=None),"verified_count":sum(x["resolved"] for x in rows),"model_calls":sum(x["llm_used"] for x in rows)}
        return {"summary":buckets,"runs":[x for x in events if x["memory_mode"]==self.memory.mode]}

