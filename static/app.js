"use strict";
const $=id=>document.getElementById(id);
let category=null,config={},busy=false,lastTicket=null,toastTimer,activeCase=null,employeeToken="";
try{employeeToken=sessionStorage.getItem("bb-employee-handoff")||"";sessionStorage.removeItem("bb-employee-handoff")}catch{}
const agentName=x=>({finance:"Finance",technical:"Technical",logistics:"Logistics"}[x]||x||"BuyBuddy");
const pathNames={first_time:"First-time investigation",memory:"Memory-assisted",retrieval_error:"Retrieval blocked"};
function el(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n}
async function api(url,method="GET",body,headers={}){const response=await fetch(url,{method,headers:{"Content-Type":"application/json",...(employeeToken?{"X-Review-Token":employeeToken}:{}),...headers},...(body===undefined?{}:{body:JSON.stringify(body)})});let data;try{data=await response.json()}catch{throw Error("Unexpected server response")}if(!response.ok)throw Error(typeof data.detail==="string"?data.detail:"Request failed");if(data.backup)showBackup(data.backup);return data}
function showBackup(backup){const n=$("backup-notice");n.hidden=false;n.textContent=backup.message;n.style.color=backup.state==="verified"?"#166534":"#92400e";}
function toast(msg){$("toast").textContent=msg;$("toast").style.display="block";clearTimeout(toastTimer);toastTimer=setTimeout(()=>$("toast").style.display="none",6000)}
function bubble(who,text,title){let n=el("div",undefined,"bubble "+who);n.append(el("div",title,"bubble-label"),el("div",text));$("messages").append(n);$("messages").scrollTop=$("messages").scrollHeight;return n}
function renderTrace(data){const panel=$("trace");panel.className="";panel.replaceChildren();let head=el("div",undefined,"trace-head");head.append(el("strong",data.case_id),el("span",pathNames[data.path],"path "+data.path));panel.append(head);
if(data.decision){
 const d=data.decision,g=data.operational?.graph,summary=el("div",undefined,"memory-card");
 summary.append(el("strong","Verified decision · "+d.outcome.replaceAll("_"," ")),el("p","Request intent: "+d.intent.replaceAll("_"," ")));
 d.participants.forEach(a=>summary.append(el("small",agentName(a.agent)+" · "+a.responsibility+" · "+a.evidence_status.replaceAll("_"," "))));
 d.handoffs.forEach(h=>summary.append(el("small",agentName(h.from)+" → "+agentName(h.to)+" · "+h.status.replaceAll("_"," "))));
 if(g){const details=el("details");details.append(el("summary","Evidence ontology · "+g.nodes.length+" entities / "+g.edges.length+" relations"));g.nodes.forEach(n=>details.append(el("small",n.kind+" · "+n.id+" · "+n.state)));g.edges.forEach(e=>details.append(el("small",e.source+" → "+e.relation+" → "+e.target)));summary.append(details);}
 panel.append(summary);
}if(data.corrective_action){const receipt=el("div",undefined,"memory-card");receipt.append(el("strong","✓ Corrective action completed"),el("p",data.reply));panel.append(receipt)}for(let event of data.events){let n=el("div",undefined,"event "+event.status);n.append(el("b",agentName(event.agent)),el("div",event.action),el("small",event.status+(event.policy_hits!==undefined?" · "+event.policy_hits+" policy hits":"")));if(event.policy_refs?.length)n.append(el("small","Sources: "+event.policy_refs.join(", ")));panel.append(n)}panel.append(el("div","Current database evidence","section-label"));let list=el("ul",undefined,"evidence");data.evidence.forEach(v=>list.append(el("li",v)));panel.append(list);if(data.operational){const rec=data.operational.record;let summary=el("div",undefined,"memory-card");summary.append(el("strong","Operational record"),el("p",rec.checkout_id+" · "+(rec.order_id||"No order created")+" · "+inr(rec.amount)));if(!data.operational.valid)summary.append(el("p","Blocked: current records do not support the expected resolution."));panel.append(summary);for(const [agent,detail] of Object.entries(data.operational.by_agent)){const block=el("details",undefined,"sql-evidence");const title=el("summary",agentName(agent)+" · "+detail.tables.join(", "));block.append(title);for(const fact of detail.facts)block.append(el("p",fact));panel.append(block)}}if(data.memory){const n=el("div",undefined,"memory-card");n.append(el("strong",data.memory.source_agent!==data.agent?"Cross-agent learning reused":"Retrieved approved learning"),el("p",data.memory.resolution),el("small",data.memory.resolution_id+" · "+agentName(data.memory.source_agent)+" → "+agentName(data.agent)+" · "+data.metrics.memory_mode));if(data.memory.verified_action)n.append(el("p","Verified prior action: "+data.memory.verified_action));if(data.memory.review_note)n.append(el("p","Human observation: "+data.memory.review_note));if(data.memory.reviewed_guidance)n.append(el("p","Reviewer-selected next step: "+data.memory.reviewed_guidance));if(data.memory.provider_ref)n.append(el("p","Provider ref: "+data.memory.provider_ref));panel.append(n)}panel.append(el("div",data.metrics.elapsed_ms.toFixed(0)+" ms server time · "+(data.metrics.tokens===null?"Tokens unavailable":data.metrics.tokens+" model tokens"),"section-label"));if(data.llm.status==="not_configured")panel.append(el("p","LLM key not configured: deterministic database evidence path, not LLM benchmark.","muted"));if(["error","invalid_output"].includes(data.llm.status))panel.append(el("p","Model call failed; database checks used. Token count unavailable.","muted"));if(data.llm.summary){let n=el("div",undefined,"memory-card");n.append(el("strong","Model-selected next step (validated against allowed guidance)"),el("p",data.llm.summary));if(data.llm.evidence_refs) data.llm.evidence_refs.forEach(v=>n.append(el("small",v)));panel.append(n)}}
function renderReview(data){
const container=$("review");container.className="";container.replaceChildren();
if(!data.review_pending||(data.review_state&&data.review_state!=="pending")){container.append(el("div",data.review_state?"Review status: "+data.review_state.replaceAll("_"," "):"No review required.","empty"));return}
const card=el("div",undefined,"review-card");
card.append(el("strong",data.human_required?"Human review required":"Share verified fix"),el("p",data.review_record.resolution));
if(data.corrective_action)card.append(el("p","Verified action: "+data.corrective_action.action_type.replaceAll("_"," ")+" · "+(data.corrective_action.reference||data.corrective_action.order_id||data.case_id)));
card.append(el("p",config.memory_mode==="meko"?"Approve once to save this generalized learning for all BuyBuddy agents using the shared Meko datapack.":"Approve once to share this learning with all local demo agents."),el("small",data.human_required?"Approval confirms escalation guidance only; it does not authorize a refund or real-world action.":"By approving, you confirm you reviewed the evidence and the proposed fix."));
const advanced=el("details"),summary=el("summary","Edit learning or sharing options");advanced.append(summary);
let step=el("select");step.setAttribute("aria-label","Reviewer correction");(data.next_steps||[]).forEach((v,i)=>{let o=el("option",v);o.value=i;step.append(o)});step.value=String(data.suggested_step||0);
const note=el("textarea");note.maxLength=240;note.rows=3;note.placeholder="Generalized observation (optional)";note.setAttribute("aria-label","Human learning note");
advanced.append(el("p","Verified next step:"),step,note,el("small","Do not include identifiers, numbers, URLs or credentials."));
const promote=el("input");promote.type="checkbox";
if(config.memory_mode==="meko"){const promotionLabel=el("label");promotionLabel.append(promote,el("span","Also promote to team-visible Meko knowledge (irreversible; not needed for agents on this datapack)."));advanced.append(promotionLabel)}
card.append(advanced);
let controls=el("div",undefined,"controls"),approve=el("button","Approve & share","approve"),reject=el("button","Reject","reject");controls.append(approve,reject);card.append(controls);container.append(card);
async function action(approved){approve.disabled=reject.disabled=true;approve.textContent=approved?"Verifying & sharing…":"Approve & share";try{const r=await api("/api/review/"+data.ticket_id,"POST",{approve:approved,verified:approved,next_step:step.options.length?Number(step.value):null,review_note:note.value.trim()||null,promote_shared:approved&&promote.checked});toast(r.message);if(r.ok||r.status==="write_uncertain"){card.replaceChildren(el("strong",r.ok?"Review complete":"Write not confirmed"),el("p",r.message));if(r.memory)card.append(el("p",r.memory.resolution_id));await refreshQueue(false)}else{approve.disabled=reject.disabled=false;approve.textContent="Approve & share"}}catch(e){toast(e.message);approve.disabled=reject.disabled=false;approve.textContent="Approve & share"}}
approve.onclick=()=>action(true);reject.onclick=()=>action(false)}
let investigations=[],selectedId=null;
const titleOf=x=>x.metrics.issue.replaceAll("_"," ").replace(/^./,c=>c.toUpperCase());
const labelOf=x=>x.customer_feedback?"Customer follow-up":x.review_state==="pending"?"Needs review":x.review_state?x.review_state.replaceAll("_"," "):x.path==="retrieval_error"?"Paused":"Evidence checked";
$("employee-form").onsubmit=async e=>{e.preventDefault();employeeToken=$("employee-token").value;try{await api("/api/investigations");$("employee-token").value="";$("employee-login").hidden=true;await refreshQueue(true);await refreshLab()}catch(err){employeeToken="";toast(err.message)}};
function switchView(copilot){
 if(!copilot&&config.review_token_required&&!employeeToken){copilot=true;toast("Unlock the employee workspace to use the demo lab.");}
 $("customer").hidden=copilot;$("copilot").hidden=!copilot;
 for(const [id,active] of [["copilot-tab",copilot],["customer-tab",!copilot]]){ $(id).classList.toggle("active",active);$(id).setAttribute("aria-pressed",String(active)); }
 if(copilot){$("employee-login").hidden=!config.review_token_required||!!employeeToken;if(!config.review_token_required||employeeToken)refreshQueue(true);}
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
 try{const data=await api("/api/chat","POST",{message,category:null,active_case:activeCase,active_ticket:lastTicket,customer_view:true});pending.remove();
 bubble("assistant",data.path==="retrieval_error"?"We couldn't verify this case right now. Please try again later.":data.reply,"BuyBuddy Assistant");
 if(data.kind==="case"){selectedId=data.ticket_id;lastTicket=data.ticket_id;activeCase=data.case_id;customerStatus(data);if(!config.review_token_required||employeeToken)await refreshQueue(false);}else if(data.feedback_recorded){customerStatus(data);if(!config.review_token_required||employeeToken)await refreshQueue(false);}}
 catch(err){pending.remove();bubble("assistant",config.review_token_required&&!employeeToken?"This private demo requires an employee token. Unlock Agent copilot first.":"I couldn't complete this request. Please try again.","BuyBuddy Assistant")}
 finally{busy=false;$("send").disabled=$("reset").disabled=false;$("query").focus()}
});
$("reset").onclick=()=>{if(busy)return;activeCase=null;lastTicket=null;$("messages").replaceChildren();bubble("assistant","Hi! Tell me what went wrong, or choose a demo topic.","BuyBuddy Assistant");$("query").value="";$("customer-status").className="status-empty";$("customer-status").replaceChildren(el("span","◎","status-icon"),el("b","No active case"),el("p","Your investigation status will appear here."));};
function showCase(data){
 selectedId=data.ticket_id;$("selected-title").textContent=titleOf(data)+" · "+data.case_id;
 $("selected-sub").textContent=agentName(data.agent)+" specialist · Ticket "+data.ticket_id;
 $("selected-state").textContent=labelOf(data);$("case-answer").hidden=false;$("case-answer").replaceChildren(el("b","Customer response"),el("p",data.reply));
 renderTrace(data);if(data.customer_feedback)$("trace").prepend(el("div",data.customer_feedback,"safe-note"));renderReview(data);renderQueue();
}
function renderQueue(){
 const filter=$("queue-filter").value,rows=investigations.filter(x=>filter==="all"||(filter==="pending"?(x.review_state==="pending"||x.customer_feedback):x.agent===filter));$("queue-count").textContent=rows.length+" of "+investigations.length+" recent cases";
 const box=$("queue-list");box.replaceChildren();
 if(!rows.length)box.append(el("div","No cases in this view. Start a customer conversation.","empty"));
 rows.forEach(x=>{const b=el("button",undefined,"queue-item"+(selectedId===x.ticket_id?" selected":""));b.append(el("small",x.case_id+" · "+agentName(x.agent)),el("strong",titleOf(x)),el("span",labelOf(x),"queue-status"));b.onclick=()=>showCase(x);box.append(b)});
}
async function refreshQueue(select){
 refreshStorage().catch(()=>{});
 try{investigations=await api("/api/investigations");renderQueue();const current=investigations.find(x=>x.ticket_id===selectedId)||investigations[0];
 if(select&&current)showCase(current);
 else if(current&&current.ticket_id===selectedId)$("selected-state").textContent=labelOf(current);
 await refreshMetrics();await refreshMemory();await refreshBenchmark();}catch(e){toast(e.message)}
}
$("queue-filter").onchange=renderQueue;
async function refreshMetrics(){
 const data=await api("/api/metrics"),box=$("metrics");box.replaceChildren();
 const s=data.summary,all=data.runs;
 for(const [label,value,sub] of [
 ["Investigations",all.length,"Recent measured runs"],
 ["Verified actions",data.verified_actions??0,"Confirmed corrective receipts · new contract"],
 ["Verified status",data.outcomes?.verified_status??0,"Confirmed status, no corrective action"],
 ["Diagnosed",data.outcomes?.diagnosed??0,"Evidence checked, not fixed"],
 ["Pending outcome",(data.outcomes?.pending_outcome??0)+(data.outcomes?.human_review??0),"Still pending or human review"],
 ["Blocked",data.outcomes?.blocked_evidence??0,"Missing, conflicting or unavailable evidence"],
 ["Cross-agent reuse",data.cross_agent_memory_count??0,"Reused an approved memory from another specialist"],
 ["Historic records",data.outcomes?.legacy_unclassified??0,"Not reclassified under new decision contract"],
 ["Memory-assisted",s.memory.count,"Verified reusable matches"],
 ["First-time median",s.first_time.median_ms===null?"—":s.first_time.median_ms+" ms","Server latency · "+s.first_time.count+" runs"],
 ["Memory median",s.memory.median_ms===null?"—":s.memory.median_ms+" ms","Server latency · "+s.memory.count+" runs"],
 ["Model tokens · first-time",s.first_time.median_tokens??"—",s.first_time.measured_token_runs+" measured/skipped runs"],
 ["Model tokens · memory",s.memory.median_tokens??"—",s.memory.measured_token_runs+" measured/skipped runs"],["First-time steps",s.first_time.median_steps??"—","Median trace events"],["Memory-assisted steps",s.memory.median_steps??"—","Median trace events"]]){
 const c=el("div",undefined,"metric");c.append(el("small",label),el("strong",String(value)),el("small",sub));box.append(c)}
 const chart=$("performance-chart");chart.replaceChildren();chart.className="performance-chart";
 const max=Math.max(s.first_time.median_ms||0,s.memory.median_ms||0,0.01);
 for(const [name,bucket] of [["First-time",s.first_time],["Memory-assisted",s.memory]]){let row=el("div",undefined,"chart-row"),track=el("div",undefined,"chart-track"),bar=el("div",undefined,"chart-bar");bar.style.width=(bucket.median_ms===null?0:Math.max(1,bucket.median_ms/max*100))+"%";track.append(bar);row.append(el("strong",name),track,el("small",bucket.median_ms===null?"No runs":bucket.median_ms+" ms · n="+bucket.count+" · range "+bucket.min_ms+"–"+bucket.max_ms+" ms"));chart.append(row)}
 if(s.first_time.count&&s.memory.count&&s.first_time.median_ms>0){const change=(1-s.memory.median_ms/s.first_time.median_ms)*100;chart.append(el("p",Math.abs(change).toFixed(1)+"% "+(change>=0?"lower":"higher")+" median latency (observational; not a controlled benchmark).","muted"))}
}
$("refresh").onclick=()=>refreshQueue(true);
$("check").onclick=async()=>{const b=$("check");b.disabled=true;try{const r=await api("/api/check","POST");toast(r.message);if(r.ok&&r.mode==="meko")$("mode").textContent=r.llm_status==="ok"?"Meko + LLM verified":"Meko read verified · LLM "+r.llm_status}catch(e){toast(e.message)}finally{b.disabled=false}};
(async()=>{try{config=await api("/api/config");$("mode").textContent=config.memory_mode==="meko"?(config.meko_credentials_configured?"Meko configured · not verified":"Meko credentials missing"):"Local demo · no Meko";if(!config.review_token_required){switchView(false);await refreshQueue(false)}else{if(employeeToken){try{await api("/api/investigations");await refreshLab()}catch{employeeToken=""}}switchView(true)}}catch(e){$("mode").textContent="Server unavailable";toast(e.message)}})();

async function refreshMemory(){
 const d=await api("/api/memory"),box=$("memory-list");box.replaceChildren();box.className=d.records.length?"memory-list":"empty";
 if(!d.records.length)box.textContent="No approved learning yet.";
 for(const r of d.records){let item=el("article",undefined,"memory-card");item.append(el("strong",r.issue.replaceAll("_"," ")),el("p",r.reviewed_guidance||r.resolution),el("small",r.resolution_id+" · "+agentName(r.source_agent)+" · "+(r.provider_ref||"provider reference unavailable")));if(r.promotion_status)item.append(el("small","Collective knowledge: "+r.promotion_status));if(r.valid_until)item.append(el("small","Reviewed "+r.approved_at.slice(0,10)+" · valid until "+r.valid_until.slice(0,10)));if(r.supersedes)item.append(el("small","Supersedes "+r.supersedes));if(r.review_note)item.append(el("p",r.review_note));box.append(item)}
}
$("memory-refresh").onclick=()=>refreshMemory().catch(e=>toast(e.message));

// The customer cart is local until checkout simulation; the server validates product IDs and prices.
let products=[],creatingCheckout=false;
const cart=new Map(),inr=n=>new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR",maximumFractionDigits:0}).format(n);
function renderCart(){const qty=[...cart.values()].reduce((a,b)=>a+b,0),total=[...cart].reduce((a,[i,n])=>a+products[i].price*n,0);$("cart-summary").textContent=qty?`${qty} item${qty===1?"":"s"} · ${inr(total)}`:"Cart is empty";$("cart-items").textContent=[...cart].map(([i,n])=>`${n} × ${products[i].name}`).join(" · ");$("simulate-checkout").disabled=!qty||creatingCheckout;$("clear-cart").disabled=!qty||creatingCheckout;}
function renderProducts(){const box=$("products");box.replaceChildren();products.forEach((p,i)=>{const card=el("article",undefined,"product");const button=el("button","Add to cart","secondary");button.type="button";button.setAttribute("aria-label","Add "+p.name+" to cart");button.onclick=()=>{if(creatingCheckout)return;if((cart.get(i)||0)>=Math.min(10,p.available)){toast("Demo quantity limit reached.");return}cart.set(i,(cart.get(i)||0)+1);renderCart()};card.append(el("b",p.name),el("small",p.description),el("strong",inr(p.price)),el("small",p.available+" in stock"),button);box.append(card)})}
api("/api/products").then(rows=>{products=rows;renderProducts()}).catch(()=>{$("products").textContent="Product database unavailable."});
$("clear-cart").onclick=()=>{cart.clear();renderCart()};renderCart();
function prepareScenario(message){if(busy)return;$("reset").click();$("query").value=message;$("query").focus();$("query").scrollIntoView({block:"center",behavior:"smooth"});}
$("simulate-checkout").onclick=async()=>{if(creatingCheckout||busy||!cart.size)return;creatingCheckout=true;renderCart();try{const d=await api("/api/checkout/simulate","POST",{items:[...cart].map(([i,n])=>({product_id:products[i].product_id,quantity:n}))});prepareScenario(`My simulated payment of ${inr(d.amount)} went through but there is no order confirmation. ${d.checkout_id}`);toast("Synthetic checkout saved: "+d.checkout_id);loadOrders(true);}catch(e){toast(e.message)}finally{creatingCheckout=false;renderCart()}};
let orderOffset=0,orderQuery="",orderRequest=0;
async function loadOrders(refreshCounts=false){const request=++orderRequest;try{const d=await api("/api/orders?q="+encodeURIComponent(orderQuery)+"&limit=10&offset="+orderOffset);if(request!==orderRequest)return;const rows=$("order-rows");rows.replaceChildren();for(const r of d.records){const tr=el("tr");const ref=el("td");ref.append(el("b",r.order_id||"No order"),el("small",r.checkout_id));tr.append(ref,el("td",r.support_id||"—"),el("td",inr(r.amount)),el("td",r.status||"No order created"),el("td",r.source==="store"?"Store simulation":"Seeded"));const button=el("button","Investigate","secondary");button.onclick=()=>prepareScenario("Please investigate "+(r.order_id||r.checkout_id));const end=el("td");end.append(button);tr.append(end);rows.append(tr)}$("orders-page").textContent=d.total?`${orderOffset+1}–${Math.min(orderOffset+10,d.total)} of ${d.total} checkouts`:"No matching records";$("orders-prev").disabled=orderOffset===0;$("orders-next").disabled=orderOffset+10>=d.total;if(refreshCounts){const counts=await api("/api/operations/counts");const box=$("db-counts");box.replaceChildren();for(const [key,label] of [["customers","Customers"],["products","Products"],["orders","Orders"],["payments","Payments"],["shipments","Shipments"],["support_tickets","Support tickets"]]){const c=el("div",undefined,"db-count");c.append(el("strong",Number(counts[key]).toLocaleString("en-IN")),el("small",label));box.append(c)}}}catch(e){$("orders-page").textContent="Operational data unavailable.";}}
$("order-search-form").onsubmit=e=>{e.preventDefault();orderQuery=$("order-search").value.trim();orderOffset=0;loadOrders()};$("orders-prev").onclick=()=>{orderOffset=Math.max(0,orderOffset-10);loadOrders()};$("orders-next").onclick=()=>{orderOffset+=10;loadOrders()};loadOrders(true);
let scenarioCatalog=[];
function renderCatalog(){const query=$("catalog-search").value.trim().toLowerCase(),agent=$("catalog-agent").value;const matching=scenarioCatalog.filter(x=>(agent==="all"||x.agent===agent)&&[x.id,x.source_id,x.issue,x.title,x.priority,x.example].filter(Boolean).join(" ").toLowerCase().includes(query));$("catalog-count").textContent=`${matching.length} of ${scenarioCatalog.length} synthetic scenarios`;const list=$("catalog-results");list.replaceChildren();for(const x of matching){const b=el("button",undefined,"catalog-item");b.type="button";b.append(el("b",x.title),el("small",`${x.id}${x.source_id?" · "+x.source_id:""} · ${agentName(x.agent)} · ${x.priority}`));b.onclick=()=>prepareScenario(`${x.example} ${x.id}`);list.append(b)}if(!matching.length)list.append(el("p","No matching scenarios.","muted"));}
$("catalog-search").oninput=renderCatalog;$("catalog-agent").onchange=renderCatalog;
async function refreshLab(){await loadOrders(true);try{scenarioCatalog=await api("/api/cases");renderCatalog()}catch(e){$("catalog-count").textContent="Unlock employee workspace."}}
refreshLab();

async function refreshStorage(){
 const d=await api("/api/storage");
 const box=$("storage-status");box.className="";box.replaceChildren(el("strong",d.state.replaceAll("_"," ")),el("p",d.message,"muted"));
 $("storage-sync").disabled=!d.enabled;
 if(d.enabled){
   box.append(el("p",`Stored snapshots: ${d.snapshots}/${d.snapshot_limit} · Storage budget: ${(d.snapshot_bytes/1000000).toFixed(1)}/${(d.snapshot_budget_bytes/1000000).toFixed(0)} MB · Latest: ${Math.round(d.size_bytes/1024)} KB`));
   box.append(el("p",`Immediate after writes · Retry interval: ${d.interval_seconds/60} min · Restored this boot: ${d.restored?"Yes":"No"}`));
   if(d.last_verified_at)box.append(el("small","Last verified: "+new Date(d.last_verified_at).toLocaleString()));
   if(d.latest_hash)box.append(el("small"," Artifact SHA-256: "+d.latest_hash));
 }
}
$("storage-refresh").onclick=()=>refreshStorage().catch(e=>toast(e.message));
$("storage-sync").onclick=async()=>{const button=$("storage-sync");button.disabled=true;try{const d=await api("/api/storage/sync","POST");toast(d.message);showBackup({state:d.state==="synced"?"verified":"pending",message:d.message});await refreshStorage();}catch(e){toast(e.message);button.disabled=false}};

async function refreshBenchmark(){
 const target=$("benchmark-results"),state=$("benchmark-state");
 const d=await api("/api/benchmark");
 target.replaceChildren();
 const actual=await api("/api/benchmark/verified60");
 if(actual.available){
  const r=actual.report,s=r.summary,section=el("section",undefined,"memory-card"),cards=el("div",undefined,"benchmark-kpis");
  section.append(el("strong","New architecture · verified 60-ticket actual Meko benchmark"),el("p",`Measured ${new Date(r.generated_at).toLocaleString()} · revision ${r.source_commit.slice(0,12)} · existing Meko datapack, isolated synthetic checkout data. No learning records added; labeled retrieval conversations only.`,"muted"));
  for(const [label,value,sub] of [["Tickets",s.tickets+" / 60","15 existing issue families, 24 additional scenarios"],["Memory hits",s.memory.count,"Actual approved memory reuse"],["Exact repeat reuse",s.repeat_exact,"Same existing approved fingerprint"],["Cross-agent memory",s.cross_agent,"Source specialist differs from receiving specialist"],["Verified actions",s.verified_actions,"Independent synthetic corrective receipts"],["Human reviews",s.human_escalations,"Not counted as resolved"],["Full customer journeys",s.complete_journeys,"Same checkout, all 3 specialists"],["New learning writes",s.new_learnings,"Production learning unchanged"]]){
   const c=el("div",undefined,"metric");c.append(el("small",label),el("strong",String(value)),el("small",sub));cards.append(c)
  }
  section.append(cards);
  const table=el("table",undefined,"order-table benchmark-table"),wrap=el("div",undefined,"order-scroll"),head=el("thead"),tr=el("tr");
  ["Measured metric","Observed first-time ("+s.first_time.count+")","Memory-assisted ("+s.memory.count+")"].forEach(v=>tr.append(el("th",v)));head.append(tr);table.append(head);
  const tb=el("tbody");
  for(const [label,k,unit] of [["Median server time","median_ms"," ms"],["Median model tokens","median_tokens",""],["Median trace steps","median_steps",""]]){
   const row=el("tr");[label,s.first_time[k]==null?"Not observed":s.first_time[k]+unit,s.memory[k]==null?"Not observed":s.memory[k]+unit].forEach(v=>row.append(el("td",String(v))));tb.append(row)
  }table.append(tb);wrap.append(table);section.append(wrap,el("p",s.first_time.count===0?"No cold misses were observed in this existing datapack; no cold-vs-warm savings claim is made.": "Observed cohorts are not controlled cold/warm pairs; no causal cost-savings claim is made.","muted"));
  const details=el("details",undefined,"benchmark-details"), list=el("table",undefined,"order-table"),listWrap=el("div",undefined,"order-scroll"),lh=el("thead"),lr=el("tr");
  ["Ticket / scenario","Agent","Memory path","Outcome","Time","Tokens"].forEach(v=>lr.append(el("th",v)));lh.append(lr);list.append(lh);const lb=el("tbody");for(const x of r.rows){const row=el("tr");[x.ticket+" · "+x.scenario,agentName(x.agent),x.path.replaceAll("_"," "),x.resolution_state.replaceAll("_"," "),x.elapsed_ms+" ms",x.tokens??"Not measured"].forEach(v=>row.append(el("td",String(v))));lb.append(row)}list.append(lb);listWrap.append(list);details.append(el("summary","Inspect all 60 verified tickets"),listWrap);section.append(details);
  const a=el("a","View verified GitHub Actions run","secondary");a.href="https://github.com/niharikaequatesweb/BuyBuddy/actions/runs/"+encodeURIComponent(r.workflow_run);a.target="_blank";a.rel="noopener noreferrer";section.append(a);target.append(section);
 }else{target.append(el("p","60-ticket actual Meko report pending protected verification. Historical and local reports below are not results from this run.","muted"))}
 const local=await api("/api/architecture-benchmark");
 if(local.available){
  const r=local.report,section=el("section",undefined,"memory-card"),cards=el("div",undefined,"benchmark-kpis");
  section.append(el("strong","New architecture · isolated local benchmark"),el("p",r.limitations,"muted"));
  for(const [label,value,sub] of [["Cold investigations",r.cold.runs,"Fresh local memory per pair"],["Warm investigations",r.warm.runs,"Exact approved memory reused"],["Verified actions",r.cold.verified_actions+r.warm.verified_actions,"Actual simulated state changes"],["Cross-agent reuse",r.warm.cross_agent_reuse,"Different receiving specialist"],["Cold median",r.cold.median_ms+" ms","Local server latency"],["Warm median",r.warm.median_ms+" ms","Local server latency"]]){
   const card=el("div",undefined,"metric");card.append(el("small",label),el("strong",String(value)),el("small",sub));cards.append(card);
  }
  section.append(cards);target.append(section);
 }
 if(!d.available){state.textContent=actual.available?"Verified 60-ticket Meko run":"Report pending";target.append(el("p","No completed Meko benchmark is published yet. Live investigation metrics are shown below.","muted"));return}
 const report=d.report,s=report.summary,cold=s.first_time,repeat=s.memory;
 state.textContent=actual.available?"Verified 60-ticket Meko run":report.complete?"Historical Meko run":"Historical partial Meko run";
 const provenance=el("p","Measured "+(report.generated_at?new Date(report.generated_at).toLocaleString():"date unavailable")+(report.source_commit?" · Tested revision "+report.source_commit.slice(0,12):""),"muted");
 target.append(el("strong","Previous architecture · actual Meko report"),provenance);

 const header=el("div",undefined,"benchmark-kpis");
 for(const [name,value,sub] of [["Tickets",s.tickets+" / "+report.expected_tickets,s.issue_families+" distinct issue families"],["Exact repeat reuse",s.repeat_exact,"Same approved learning fingerprint"],["Cross-agent reuse",s.cross_agent,"Receiving agent differs from source"],["Human escalation",s.human_escalations,"Escalation remains unresolved"],["Corrective actions",s.verified_actions,"Verified synthetic state changes"],["New approved learnings",s.new_learnings,"Persisted and read back from Meko"]]){
  const card=el("div",undefined,"metric");card.append(el("small",name),el("strong",String(value)),el("small",sub));header.append(card);
 }
 target.append(header);
 const comparison=el("div",undefined,"benchmark-compare");
 const makeTable=()=>{const wrapper=el("div",undefined,"order-scroll"),table=el("table",undefined,"order-table benchmark-table");wrapper.append(table);return {wrapper,table}};
 const t=makeTable();const th=el("thead"),hr=el("tr");["Median metric","First-time · "+cold.count+" runs","Memory-assisted · "+repeat.count+" runs","Change"].forEach(x=>hr.append(el("th",x)));th.append(hr);t.table.append(th);
 const body=el("tbody");
 for(const [name,key,unit] of [["Server time","median_ms"," ms"],["Model tokens","median_tokens",""],["Trace steps","median_steps",""]]){
  const a=cold[key],b=repeat[key],row=el("tr");let change="—";if(a!=null&&b!=null&&a>0){const n=(1-b/a)*100;change=Math.abs(n).toFixed(1)+"% "+(n>=0?"lower":"higher")}
  [name,a==null?"Not measured":a+unit,b==null?"Not measured":b+unit,change].forEach(v=>row.append(el("td",String(v))));body.append(row)
 }t.table.append(body);comparison.append(t.wrapper);
 const detail=el("p","Existing datapack; "+s.initial_memory_hits+" initial tickets already matched prior memory. Cohorts use actual retrieval paths, not ticket order. Timings exclude approvals and indexing. Token samples: "+cold.token_samples+" first-time, "+repeat.token_samples+" memory-assisted. Human review was exercised by a scripted reviewer, not a real customer-service employee.","muted");
 comparison.append(detail);
 if(report.workflow_run){const a=el("a","View GitHub Actions verification run","secondary");a.href="https://github.com/niharikaequatesweb/BuyBuddy/actions/runs/"+encodeURIComponent(report.workflow_run);a.target="_blank";a.rel="noopener noreferrer";comparison.append(a)}
 target.append(comparison);
 const verified=report.customer_journey_verification;
 if(verified?.complete){
  const section=el("div",undefined,"memory-card");
  section.append(el("strong","Cross-agent customer journey — verified"),el("p","Same paid checkout: Finance verified capture, Technical checked order evidence and Logistics verified dispatch. A separate customer retrieved the exact approved resolution from Meko."));
  const items=[["Cross-agent checkout journeys",verified.journeys],["Agents verified",verified.agents_verified.length],["Exact repeat reuse",verified.exact_repeat_reuse?"Yes":"No"],["Repeat model tokens",verified.repeat.tokens],["Repeat server time",verified.repeat.elapsed_ms+" ms"],["Independent customer journeys",report.repeat_journey_verification?.complete?report.repeat_journey_verification.journeys:"Not verified"]];
  const cards=el("div",undefined,"benchmark-kpis");
  for(const [label,value] of items){const card=el("div",undefined,"metric");card.append(el("small",label),el("strong",String(value)));cards.append(card)}
  section.append(cards,el("p","Actual Meko, isolated synthetic SQL; simulated payments and dispatch. No live customer database writes during these tests.","muted"));
  target.append(section);
 }
 const all=el("details",undefined,"benchmark-details");const summary=el("summary","Inspect all "+report.rows.length+" ticket traces");all.append(summary);
 const listing=makeTable(),tr=el("tr");["Ticket / issue","Run","Agent / source","Time","Tokens","Steps","Outcome","Learning ID"].forEach(x=>tr.append(el("th",x)));const h=el("thead");h.append(tr);listing.table.append(h);const tb=el("tbody");
 for(const r of report.rows){const row=el("tr");const outcome=r.action_completed?"Corrective action verified":r.human_required?"Human review required":r.resolved?"Evidence verified":"Unresolved";const source=r.path==="memory"?agentName(r.source_agent)+" → "+agentName(r.agent):agentName(r.agent);[r.ticket+" · "+r.issue.replaceAll("_"," "),r.phase+" / "+r.path.replaceAll("_"," "),source,r.elapsed_ms+" ms",r.tokens??"Unavailable",r.steps,outcome,r.learning_fingerprint].forEach(x=>row.append(el("td",String(x))));tb.append(row)}listing.table.append(tb);all.append(listing.wrapper);target.append(all)
}
