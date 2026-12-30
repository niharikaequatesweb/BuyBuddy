import asyncio
import re
import time
import uuid
from dataclasses import replace
import statistics
from .cases import CASES, PLAYBOOKS, learning_for, is_applicable, infer_case, guidance, NEXT_STEPS
from .llm import investigate
from .operational import OperationalDB
from .support_actions import SupportActions, ACTION_INFO, ISSUE_ACTION, action_reply
from .conversation import topic
from .governance import action_intent, resolution_state, usable, versioned_learning
from .ontology import trace

AGENTS={"finance":"Finance","technical":"Technical","logistics":"Logistics"}
def best_match(records,case,superseded=()):
    applicable=[r for r in records if isinstance(r,dict) and is_applicable(r,case) and usable(r,case)]
    retired=set(superseded) | {r["supersedes"] for r in applicable if r.get("supersedes")}
    applicable=[r for r in applicable if r["resolution_id"] not in retired]
    # Governance-aware records take priority over older equivalent guidance.
    applicable.sort(key=lambda r:r.get("approved_at",""),reverse=True)
    kind=ISSUE_ACTION.get(case.issue)
    expected=ACTION_INFO[kind][2] if kind else None
    return next((r for r in applicable if expected and r.get("verified_action")==expected),None) or next(iter(applicable),None)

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
        self.actions=SupportActions(self.operational)
    async def chat(self,message,category=None,active_case=None,active_ticket=None,customer_session=None,allow_action=True):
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

        retired=self.store.superseded_learning(self.memory.mode,case.issue)
        first=await self.memory.search(case.issue,primary,tid+"-"+primary)
        matched=best_match(first.records,case,retired) if first.status=="ok" and operational["valid"] else None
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
                other=best_match(secondary.records,case,retired) if secondary.status=="ok" else None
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
                llm=await investigate(case, customer_goal=topic(message)) if customer_session else await investigate(case)
                events.append({"agent":primary,"action":"Investigate fresh synthetic evidence","status":"verified"})
                answer=case.response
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
        # A model or memory match can never authorize a mutation: the fixed tools
        # independently verify the owned checkout and synthetic authority.
        intent=action_intent(message,case.issue)
        attempted=bool(allow_action and intent=="support_request" and customer_session and case.issue in ISSUE_ACTION
                       and operational["record"]["source"]=="store" and not reported_count)
        if customer_session and case.issue in ISSUE_ACTION and not attempted and path!="retrieval_error":
            events.append({"agent":primary,"action":"No mutation: request is read-only or not authorized","status":"read_only"})
        if path in {"first_time","memory"} and attempted:
            action=self.actions.execute(operational["record"]["checkout_id"],customer_session,tid,case.issue)
            if action:
                performer,description,verified_action=ACTION_INFO[action["action_type"]]
                events.append({"agent":performer,"action":description,"status":"verified"})
                answer=action_reply(action)
            else:
                performer=ACTION_INFO[ISSUE_ACTION[case.issue]][0]
                events.append({"agent":performer,"action":"Automatic correction blocked; current evidence or authority needs review","status":"escalated"})
                answer="I checked the available records, but I can't safely complete this correction from the verified evidence. I've flagged it for a specialist. Please don't repeat the payment or refund request."
        human_required=not allow_action or intent=="human" or path=="retrieval_error" or (not action and (not case.verified or attempted or case.issue=="delivery_delay"))
        if path!="retrieval_error" and human_required and not attempted:
            events.append({"agent":primary,"action":"Human review required; no automatic refund" if case.issue in {"duplicate_charge","payment_dispute"} else "Human review required; no automatic action","status":"escalated"})
        review=bool(path=="first_time" or (path=="memory" and (human_required or (action and matched.get("verified_action")!=ACTION_INFO[action["action_type"]][2]))))
        ticket_payload=None
        if review:
            ticket_payload={"case_id":case.id,"template_id":template.id,"agent":primary,"memory_mode":self.memory.mode,
                "conversation_id":first.conversation_id,"learning":learning_for(case,primary,tid),"human_required":human_required,
                "suggested_step":matched.get("next_step",0) if matched else llm.get("choice",0)}
        outcome=resolution_state(case,path,action,human_required)
        elapsed=round((time.perf_counter()-start)*1000,2)
        metric={"ticket_id":tid,"case_id":case.id,"agent":primary,"issue":case.issue,"path":path,
            "memory_mode":self.memory.mode,"elapsed_ms":elapsed,"tokens":llm["tokens"],"llm_status":llm["status"],
            "llm_used":llm["used"],"steps":len(events),"action_completed":bool(action),
            "resolution_state":outcome,"resolved":outcome in {"verified_action","verified_status"},
            "evidence_verified":bool(operational["valid"]), "cross_agent_memory":bool(matched and matched.get("source_agent")!=primary),
            "intent":intent}
        result={"kind":"case","ticket_id":tid,"case_id":case.id,"agent":primary,"collaboration":collaboration,
            "path":path,"reply":answer,"evidence":list(case.evidence),"events":events,"memory":matched,
            "operational":operational,"decision":trace(case,primary,operational,events,outcome,intent,matched),"review_pending":review,"human_required":human_required,"review_record":learning_for(case,primary,tid) if review else None,
            "llm":llm,"metrics":metric,"followup":followup,"synthetic":True,"next_steps":list(NEXT_STEPS[case.issue]),"suggested_step":llm.get("choice",0),"reported_charge_count":reported_count}
        if action:
            result["corrective_action"]=action
        elif attempted:
            result["human_required"]=True
            result["action_blocked"]=True
            result["reply"]=answer
        if customer_session:result["customer_session"]=customer_session
        self.store.finalize_investigation(tid,result,ticket_payload)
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
            repaired=self.actions.receipt(payload["case_id"],tid) if template and template.issue in ISSUE_ACTION else None
            investigation=self.store.read_investigation(tid)
            if investigation and investigation.get("corrective_action") and not repaired:
                return {"ok":False,"status":"pending","message":"The verified action receipt no longer matches current records. No learning was written."}
            if repaired:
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
            if repaired:
                learning["verified_action"]=ACTION_INFO[repaired["action_type"]][2]
            if review_note: learning["review_note"]=review_note
            # A fresh check avoids duplicating an already approved reusable resolution.
            search=await self.memory.search(learning["issue"],payload["agent"],tid+"-review")
            if search.status!="ok":
                self.store.set_review(tid,"writing","pending")
                return {"ok":False,"status":"pending","message":"Could not verify whether the learning already exists. No write attempted."}
            existing=best_match(search.records,case,self.store.superseded_learning(self.memory.mode,case.issue))
            if existing and (next_step is None or existing.get("next_step",0)==next_step) and (not review_note or existing.get("review_note")==review_note) and (not repaired or existing.get("verified_action")==learning["verified_action"]):
                self.store.set_review(tid,"writing","approved_existing")
                return {"ok":True,"status":"approved_existing","message":"An applicable approved learning already exists; no duplicate write.","memory":existing}
            learning=versioned_learning(learning,existing if repaired or not (existing and existing.get("verified_action")) else None)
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
            self.store.complete_learning_review(tid,learning,result,self.memory.mode)
            return {"ok":True,"status":"approved","message":"Approved reusable learning stored in "+self.memory.mode+"."+(" Shared knowledge promotion: "+result["promotion_status"]+"." if "promotion_status" in result else ""),"memory":{**learning,**result}}
    def metrics(self):
        events=self.store.metrics()
        buckets={}
        for path in ("first_time","memory"):
            rows=[x for x in events if x["path"]==path and x["memory_mode"]==self.memory.mode]
            tokens=[x["tokens"] for x in rows if x["tokens"] is not None and x["llm_status"] in ("ok","skipped","invalid_output")]
            buckets[path]={"count":len(rows),"median_ms":round(statistics.median(x["elapsed_ms"] for x in rows),2) if rows else None,
                           "median_steps":statistics.median([x["steps"] for x in rows if "steps" in x]) if any("steps" in x for x in rows) else None,"median_tokens":statistics.median(tokens) if tokens else None,"measured_token_runs":len(tokens),"min_ms":min((x["elapsed_ms"] for x in rows),default=None),"max_ms":max((x["elapsed_ms"] for x in rows),default=None),"verified_count":sum(x["resolved"] for x in rows),"model_calls":sum(x["llm_used"] for x in rows)}
        runs=[x for x in events if x["memory_mode"]==self.memory.mode]
        outcomes={}
        for row in runs:
            # Historic metrics lack the new evidence contract; don't reinterpret them.
            state=row.get("resolution_state","legacy_unclassified")
            outcomes[state]=outcomes.get(state,0)+1
        return {"summary":buckets,"runs":runs,"outcomes":outcomes,
                "cross_agent_memory_count":sum(bool(r.get("cross_agent_memory")) for r in runs),
                "verified_actions":outcomes.get("verified_action",0),
                "metric_contract":"BuyBuddy/decision-v1"}

