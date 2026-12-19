"use strict";
const $=id=>document.getElementById(id);
let category=null,config={},busy=false,lastTicket=null,toastTimer;
const agentName=x=>({finance:"Finance",technical:"Technical",logistics:"Logistics"}[x]||x||"BuyBuddy");
const pathNames={first_time:"First-time investigation",memory:"Memory-assisted",retrieval_error:"Retrieval blocked"};
function el(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n}
async function api(url,method="GET",body,headers={}){const response=await fetch(url,{method,headers:{"Content-Type":"application/json",...headers},...(body===undefined?{}:{body:JSON.stringify(body)})});let data;try{data=await response.json()}catch{throw Error("Unexpected server response")}if(!response.ok)throw Error(typeof data.detail==="string"?data.detail:"Request failed");return data}
function toast(msg){$("toast").textContent=msg;$("toast").style.display="block";clearTimeout(toastTimer);toastTimer=setTimeout(()=>$("toast").style.display="none",6000)}
function bubble(who,text,title){let n=el("div",undefined,"bubble "+who);n.append(el("div",title,"bubble-label"),el("div",text));$("messages").append(n);$("messages").scrollTop=$("messages").scrollHeight;return n}
function renderTrace(data){const panel=$("trace");panel.className="";panel.replaceChildren();let head=el("div",undefined,"trace-head");head.append(el("strong",data.case_id),el("span",pathNames[data.path],"path "+data.path));panel.append(head);for(let event of data.events){let n=el("div",undefined,"event "+event.status);n.append(el("b",agentName(event.agent)),el("div",event.action),el("small",event.status+(event.policy_hits!==undefined?" · "+event.policy_hits+" policy hits":"")));panel.append(n)}panel.append(el("div","Current mock evidence","section-label"));let list=el("ul",undefined,"evidence");data.evidence.forEach(v=>list.append(el("li",v)));panel.append(list);if(data.memory){const n=el("div",undefined,"memory-card");n.append(el("strong","Retrieved approved learning"),el("p",data.memory.resolution),el("small",data.memory.resolution_id+" · originally "+agentName(data.memory.source_agent)));if(data.memory.provider_ref)n.append(el("p","Provider ref: "+data.memory.provider_ref));panel.append(n)}panel.append(el("div",data.metrics.elapsed_ms.toFixed(0)+" ms server time · "+(data.metrics.tokens===null?"Tokens unavailable":data.metrics.tokens+" model tokens"),"section-label"));if(data.llm.status==="not_configured")panel.append(el("p","LLM key not configured: deterministic fixture path, not LLM benchmark.","muted"));if(data.llm.status==="error")panel.append(el("p","Model call failed; fixture checks used. Token count unavailable.","muted"));if(data.llm.summary){let n=el("div",undefined,"memory-card");n.append(el("strong","LLM investigation notes (not independently verified)"),el("p",data.llm.summary));panel.append(n)}}
function renderReview(data){const container=$("review");container.className="";container.replaceChildren();if(!data.review_pending|| (data.review_state && data.review_state!=="pending")){container.append(el("div",data.review_state ? "Review status: "+data.review_state.replaceAll("_"," ") : "No review required.","empty"));return;}const card=el("div",undefined,"review-card");card.append(el("strong",data.human_required?"Human review required":"Approve reusable learning"),el("p","Preview: "+data.review_record.resolution),el("p",config.memory_mode==="meko"?"Approval writes a generalized learning to your Meko datapack. Same-account agents can retrieve it; separate accounts may need manual promotion.":"Approval writes only to the local demo store."));const check=el("input");check.type="checkbox";const label=el("label");label.append(check,el("span",data.human_required?"I verified the mock audit and approve escalation-only guidance.":"I verified the current synthetic evidence and approve this learning."));card.append(label);let token;if(config.review_token_required){token=el("input");token.type="password";token.placeholder="Local reviewer token";token.autocomplete="off";card.append(token)}let controls=el("div",undefined,"controls"), approve=el("button","Approve & save","approve"),reject=el("button","Reject","reject");controls.append(approve,reject);card.append(controls);container.append(card);
async function action(approved){if(approved&&!check.checked){toast("Confirm the mock evidence first.");return}approve.disabled=reject.disabled=true;try{let headers=token?{"X-Review-Token":token.value}:{};const r=await api("/api/review/"+data.ticket_id,"POST",{approve:approved,verified:check.checked},headers);toast(r.message);if(r.ok||r.status==="write_uncertain"){card.replaceChildren(el("strong",r.ok?"Review complete":"Write not confirmed"),el("p",r.message));if(r.memory)card.append(el("p",r.memory.resolution_id));await refreshQueue(false);}else approve.disabled=reject.disabled=false;}catch(e){toast(e.message);approve.disabled=reject.disabled=false}}
approve.onclick=()=>action(true);reject.onclick=()=>action(false)}
let investigations=[],selectedId=null;
const titleOf=x=>x.metrics.issue.replaceAll("_"," ").replace(/^./,c=>c.toUpperCase());
const labelOf=x=>x.review_state==="pending"?"Needs review":x.review_state?x.review_state.replaceAll("_"," "):x.path==="retrieval_error"?"Paused":"Evidence checked";
function switchView(copilot){
 $("customer").hidden=copilot;$("copilot").hidden=!copilot;
 for(const [id,active] of [["copilot-tab",copilot],["customer-tab",!copilot]]){ $(id).classList.toggle("active",active);$(id).setAttribute("aria-pressed",String(active)); }
 if(copilot)refreshQueue(true);
}
$("copilot-tab").onclick=()=>switchView(true);$("customer-tab").onclick=()=>switchView(false);
document.querySelectorAll("#cases button").forEach(b=>b.onclick=()=>{$("query").value=b.dataset.message;$("query").focus()});
$("query").addEventListener("keydown",e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing){e.preventDefault();$("chat-form").requestSubmit()}});
function customerStatus(data){
 const box=$("customer-status");box.className="status-empty current";box.replaceChildren(el("span","◎","status-icon"),el("b",data.path==="retrieval_error"?"Investigation paused":data.human_required?"Human review needed":"Evidence checked"),el("p","Case "+data.case_id),el("p",data.path==="retrieval_error"?"Support could not verify the case right now.":data.human_required?"A specialist must review eligibility before any action.":"Your synthetic case status has been checked."));
}
$("chat-form").addEventListener("submit",async e=>{
 e.preventDefault();if(busy)return;const message=$("query").value.trim();if(!message)return;
 busy=true;$("send").disabled=$("reset").disabled=true;$("query").value="";
 bubble("user",message,"You");const pending=bubble("assistant","Checking your case…","BuyBuddy Assistant");
 try{const data=await api("/api/chat","POST",{message,category:null});pending.remove();
 bubble("assistant",data.path==="retrieval_error"?"We couldn't verify this case right now. Please try again later.":data.reply,"BuyBuddy Assistant");
 if(data.kind==="case"){selectedId=data.ticket_id;customerStatus(data);await refreshQueue(false);}}
 catch(err){pending.remove();bubble("assistant","I couldn't complete this request. Please try again.","BuyBuddy Assistant")}
 finally{busy=false;$("send").disabled=$("reset").disabled=false;$("query").focus()}
});
$("reset").onclick=()=>{if(busy)return;$("messages").replaceChildren();bubble("assistant","Hi! Tell me what went wrong, or choose a demo topic.","BuyBuddy Assistant");$("query").value="";$("customer-status").className="status-empty";$("customer-status").replaceChildren(el("span","◎","status-icon"),el("b","No active case"),el("p","Your investigation status will appear here."));};
function showCase(data){
 selectedId=data.ticket_id;$("selected-title").textContent=titleOf(data)+" · "+data.case_id;
 $("selected-sub").textContent=agentName(data.agent)+" specialist · Ticket "+data.ticket_id;
 $("selected-state").textContent=labelOf(data);$("case-answer").hidden=false;$("case-answer").replaceChildren(el("b","Customer response"),el("p",data.reply));
 renderTrace(data);renderReview(data);renderQueue();
}
function renderQueue(){
 const filter=$("queue-filter").value,rows=investigations.filter(x=>filter==="all"||(filter==="pending"?x.review_state==="pending":x.agent===filter));$("queue-count").textContent=rows.length+" of "+investigations.length+" recent cases";
 const box=$("queue-list");box.replaceChildren();
 if(!rows.length)box.append(el("div","No cases in this view. Start a customer conversation.","empty"));
 rows.forEach(x=>{const b=el("button",undefined,"queue-item"+(selectedId===x.ticket_id?" selected":""));b.append(el("small",x.case_id+" · "+agentName(x.agent)),el("strong",titleOf(x)),el("span",labelOf(x),"queue-status"));b.onclick=()=>showCase(x);box.append(b)});
}
async function refreshQueue(select){
 try{investigations=await api("/api/investigations");renderQueue();const current=investigations.find(x=>x.ticket_id===selectedId)||investigations[0];
 if(select&&current)showCase(current);
 else if(current&&current.ticket_id===selectedId)$("selected-state").textContent=labelOf(current);
 await refreshMetrics();}catch(e){toast(e.message)}
}
$("queue-filter").onchange=renderQueue;
async function refreshMetrics(){
 const data=await api("/api/metrics"),box=$("metrics");box.replaceChildren();
 const s=data.summary,all=data.runs;
 for(const [label,value,sub] of [
 ["Investigations",all.length,"Recent measured runs"],
 ["Memory-assisted",s.memory.count,"Verified reusable matches"],
 ["First-time median",s.first_time.median_ms===null?"—":s.first_time.median_ms+" ms","Server latency · "+s.first_time.count+" runs"],
 ["Memory median",s.memory.median_ms===null?"—":s.memory.median_ms+" ms","Server latency · "+s.memory.count+" runs"],
 ["Model tokens · first-time",s.first_time.median_tokens??"—",s.first_time.measured_token_runs+" measured/skipped runs"],
 ["Model tokens · memory",s.memory.median_tokens??"—",s.memory.measured_token_runs+" measured/skipped runs"]]){
 const c=el("div",undefined,"metric");c.append(el("small",label),el("strong",String(value)),el("small",sub));box.append(c)}
}
$("refresh").onclick=()=>refreshQueue(true);
$("check").onclick=async()=>{const b=$("check");b.disabled=true;try{const r=await api("/api/check","POST");toast(r.message)}catch(e){toast(e.message)}finally{b.disabled=false}};
(async()=>{try{config=await api("/api/config");$("mode").textContent=config.memory_mode==="meko"?"Meko configured · not verified":"Local demo · no Meko";await refreshQueue(false)}catch(e){$("mode").textContent="Server unavailable";toast(e.message)}})();
