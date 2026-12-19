"use strict";
const $=id=>document.getElementById(id);
let category=null,config={},busy=false,lastTicket=null,toastTimer;
const agentName=x=>({finance:"Finance",technical:"Technical",logistics:"Logistics"}[x]||x||"BuyBuddy");
const pathNames={first_time:"First-time investigation",memory:"Memory-assisted",retrieval_error:"Retrieval blocked"};
function el(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n}
async function api(url,method="GET",body,headers={}){const response=await fetch(url,{method,headers:{"Content-Type":"application/json",...headers},...(body===undefined?{}:{body:JSON.stringify(body)})});let data;try{data=await response.json()}catch{throw Error("Unexpected server response")}if(!response.ok)throw Error(typeof data.detail==="string"?data.detail:"Request failed");return data}
function toast(msg){$("toast").textContent=msg;$("toast").style.display="block";clearTimeout(toastTimer);toastTimer=setTimeout(()=>$("toast").style.display="none",6000)}
function bubble(who,text,title){let n=el("div",undefined,"bubble "+who);n.append(el("div",title,"bubble-label"),el("div",text));$("messages").append(n);$("messages").scrollTop=$("messages").scrollHeight;return n}
function setCategory(value){category=value||null;document.querySelectorAll("#categories button").forEach(b=>b.classList.toggle("selected",(b.dataset.value||null)===category))}
document.querySelectorAll("#categories button").forEach(b=>b.addEventListener("click",()=>setCategory(b.dataset.value)));
document.querySelectorAll("#cases button").forEach(b=>b.addEventListener("click",()=>{$("query").value=b.dataset.message;setCategory(b.dataset.category);$("query").focus()}));
function renderTrace(data){const panel=$("trace");panel.className="";panel.replaceChildren();let head=el("div",undefined,"trace-head");head.append(el("strong",data.case_id),el("span",pathNames[data.path],"path "+data.path));panel.append(head);for(let event of data.events){let n=el("div",undefined,"event "+event.status);n.append(el("b",agentName(event.agent)),el("div",event.action),el("small",event.status+(event.policy_hits!==undefined?" · "+event.policy_hits+" policy hits":"")));panel.append(n)}panel.append(el("div","Current mock evidence","section-label"));let list=el("ul",undefined,"evidence");data.evidence.forEach(v=>list.append(el("li",v)));panel.append(list);if(data.memory){const n=el("div",undefined,"memory-card");n.append(el("strong","Retrieved approved learning"),el("p",data.memory.resolution),el("small",data.memory.resolution_id+" · originally "+agentName(data.memory.source_agent)));if(data.memory.provider_ref)n.append(el("p","Provider ref: "+data.memory.provider_ref));panel.append(n)}panel.append(el("div",data.metrics.elapsed_ms.toFixed(0)+" ms server time · "+(data.metrics.tokens===null?"Tokens unavailable":data.metrics.tokens+" model tokens"),"section-label"));if(data.llm.status==="not_configured")panel.append(el("p","LLM key not configured: deterministic fixture path, not LLM benchmark.","muted"));if(data.llm.status==="error")panel.append(el("p","Model call failed; fixture checks used. Token count unavailable.","muted"));if(data.llm.summary){let n=el("div",undefined,"memory-card");n.append(el("strong","LLM investigation notes (not independently verified)"),el("p",data.llm.summary));panel.append(n)}}
function renderReview(data){const container=$("review");container.replaceChildren();if(!data.review_pending)return;const card=el("div",undefined,"review-card");card.append(el("strong",data.human_required?"Human review required":"Approve reusable learning"),el("p","Preview: "+data.review_record.resolution),el("p",config.memory_mode==="meko"?"Approval writes a generalized learning to your Meko datapack. Same-account agents can retrieve it; separate accounts may need manual promotion.":"Approval writes only to the local demo store."));const check=el("input");check.type="checkbox";const label=el("label");label.append(check,el("span",data.human_required?"I verified the mock audit and approve escalation-only guidance.":"I verified the current synthetic evidence and approve this learning."));card.append(label);let token;if(config.review_token_required){token=el("input");token.type="password";token.placeholder="Local reviewer token";token.autocomplete="off";card.append(token)}let controls=el("div",undefined,"controls"), approve=el("button","Approve & save","approve"),reject=el("button","Reject","reject");controls.append(approve,reject);card.append(controls);container.append(card);
async function action(approved){if(approved&&!check.checked){toast("Confirm the mock evidence first.");return}approve.disabled=reject.disabled=true;try{let headers=token?{"X-Review-Token":token.value}:{};const r=await api("/api/review/"+data.ticket_id,"POST",{approve:approved,verified:check.checked},headers);toast(r.message);if(r.ok||r.status==="write_uncertain"){card.replaceChildren(el("strong",r.ok?"Review complete":"Write not confirmed"),el("p",r.message));if(r.memory)card.append(el("p",r.memory.resolution_id));}else approve.disabled=reject.disabled=false;}catch(e){toast(e.message);approve.disabled=reject.disabled=false}}
approve.onclick=()=>action(true);reject.onclick=()=>action(false)}
$("chat-form").addEventListener("submit",async e=>{e.preventDefault();if(busy)return;const message=$("query").value.trim();if(!message)return;busy=true;$("send").disabled=$("reset").disabled=true;$("query").value="";bubble("user",message,"You");const pending=bubble("assistant","Searching support context…","BuyBuddy");try{const data=await api("/api/chat","POST",{message,category});pending.remove();bubble("assistant",data.reply,data.agent?agentName(data.agent)+" agent":"BuyBuddy");if(data.kind==="case"){lastTicket=data.ticket_id;renderTrace(data);renderReview(data);await refresh()}}catch(err){pending.remove();bubble("assistant","Could not complete the request. "+err.message,"BuyBuddy")}finally{busy=false;$("send").disabled=$("reset").disabled=false;$("query").focus()}});
$("reset").onclick=()=>{if(busy)return;if($("review").querySelector(".approve")&&!confirm("This leaves a pending review. Start a new conversation anyway?"))return;clearTimeout(toastTimer);$("toast").style.display="none";$("messages").replaceChildren();bubble("assistant","New conversation. Select a synthetic demo case or enter a query.","BuyBuddy");$("trace").className="empty";$("trace").textContent="Run a demo case to see its agent trace.";$("review").replaceChildren();$("query").value="";setCategory(null);lastTicket=null};
async function refresh(){try{const data=await api("/api/metrics"), box=$("metrics");box.replaceChildren();for(let path of ["first_time","memory"]){let a=data.summary[path],card=el("div",undefined,"metric");card.append(el("h4",pathNames[path]));let grid=el("div",undefined,"values");for(const [label,value] of [["Runs",a.count],["Median latency",a.median_ms===null?"—":a.median_ms.toFixed(0)+" ms"],["Median measured tokens",a.median_tokens===null?"—":a.median_tokens]]){let n=el("div");n.append(el("b",String(value)),el("small",label));grid.append(n)}card.append(grid,el("small","Token-measured runs: "+a.measured_token_runs,"muted"));box.append(card)}}catch(e){toast(e.message)}}
$("refresh").onclick=refresh;$("check").onclick=async()=>{const btn=$("check");btn.disabled=true;try{const r=await api("/api/check","POST");toast(r.message)}catch(e){toast(e.message)}finally{btn.disabled=false}};
(async()=>{try{config=await api("/api/config");$("mode").textContent=config.memory_mode==="meko"?"Meko live configuration":"Local demo · no Meko";await refresh()}catch(e){$("mode").textContent="Server unavailable";toast(e.message)}})();


/* Workspace switching never sends private money records to the shared support API. */
const moneyState={items:[],pending:null,startingAssets:900000,startingEmergency:400000};
const rupees=value=>new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR",maximumFractionDigits:0}).format(value);
const monthKey=new Date().toLocaleString("en-IN",{month:"long",year:"numeric"});
function selectWorkspace(name){
 const money=name==="money";
 $("money-workspace").hidden=!money;$("support-workspace").hidden=money;
 $("support-tab").classList.toggle("active",!money);$("money-tab").classList.toggle("active",money);
 $("support-tab").setAttribute("aria-selected",String(!money));$("money-tab").setAttribute("aria-selected",String(money));
}
$("support-tab").addEventListener("click",()=>selectWorkspace("support"));
$("money-tab").addEventListener("click",()=>selectWorkspace("money"));
$("query").addEventListener("keydown",event=>{if(event.key==="Enter"&&!event.shiftKey&&!event.isComposing){event.preventDefault();$("chat-form").requestSubmit()}});
function inferMoney(message){
 const t=message.trim().toLowerCase().replace(/,/g,"");
 const amountText=t.match(/(?:₹|rs\.?\s*)?\b(\d+(?:\.\d{1,2})?)\b/);
 if(!amountText)return null;
 const amount=Number(amountText[1]);if(!Number.isFinite(amount)||amount<=0||amount>100000000)return null;
 let type="expense";
 if(/withdraw|nikala|nikaala/.test(t)&&/emergency|fund|buffer/.test(t))type="emergency_withdrawal";
 else if(/emergency|buffer/.test(t)&&/added|add|depos|save|put|jama/.test(t))type="emergency_deposit";
 else if(/sip|invest|mutual|stocks|index fund/.test(t))type="investment";
 else if(/salary|income|received|earned|credited|bonus/.test(t))type="income";
 let category="Other";
 for(const [pattern,label] of [
 [/lunch|breakfast|dinner|food|restaurant|coffee|chai|snack/,"Food & drinks"],
 [/rent|house rent/,"Housing"],[/uber|ola|cab|metro|fuel|petrol|travel/,"Transport"],
 [/shopping|clothes|dress/,"Shopping"],[/bill|electricity|wifi|internet|phone/,"Bills"],
 [/insurance|premium/,"Insurance"],[/subscription|netflix|spotify/,"Subscriptions"],
 [/house|home/,"House goal"],[/emergency|buffer/,"Emergency fund"],[/salary|bonus/,"Salary"],
 [/sip|invest|mutual/,"Investment"]]){if(pattern.test(t)){category=label;break}}
 return {type,amount,category,note:message.trim()};
}
function startMoneyReview(text){
 const parsed=inferMoney(text);
 if(!parsed){$("money-feedback").textContent="I couldn't identify a positive amount. Try “spent 450 on lunch” and review the result.";return}
 moneyState.pending=parsed;$("money-type").value=parsed.type;$("money-amount").value=parsed.amount;
 $("money-category").value=parsed.category;$("money-review").hidden=false;
 $("money-feedback").textContent="I interpreted your activity below. Correct any field before confirming.";
}
$("money-form").addEventListener("submit",event=>{event.preventDefault();const text=$("money-query").value.trim();if(text)startMoneyReview(text)});
document.querySelectorAll("[data-money-example]").forEach(b=>b.addEventListener("click",()=>{$("money-query").value=b.dataset.moneyExample;startMoneyReview(b.dataset.moneyExample);$("money-review").scrollIntoView({behavior:"smooth",block:"nearest"})}));
$("money-cancel").addEventListener("click",()=>{moneyState.pending=null;$("money-review").hidden=true;$("money-feedback").textContent="Activity discarded. Nothing was recorded."});
$("money-confirm").addEventListener("click",()=>{
 if(!moneyState.pending)return;const amount=Number($("money-amount").value),category=$("money-category").value.trim();
 if(!Number.isFinite(amount)||amount<=0||amount>100000000||!category){$("money-feedback").textContent="Enter a valid amount and category before confirming.";return}
 const item={...moneyState.pending,type:$("money-type").value,amount,category,date:new Date()};
 moneyState.items.unshift(item);moneyState.pending=null;$("money-review").hidden=true;$("money-query").value="";
 $("money-feedback").textContent="Added to this browser-session preview. No financial data was sent to the server.";renderMoney();
});
$("money-clear").addEventListener("click",()=>{if(!moneyState.items.length)return;if(!confirm("Clear the activities in this browser session?"))return;moneyState.items=[];moneyState.pending=null;$("money-review").hidden=true;renderMoney();$("money-feedback").textContent="Demo activities cleared."});
function renderMoney(){
 const items=moneyState.items;
 const sum=type=>items.filter(i=>i.type===type).reduce((n,i)=>n+i.amount,0);
 const investments=sum("investment"),expense=sum("expense"),income=sum("income"),emergency=sum("emergency_deposit")-sum("emergency_withdrawal");
 const assets=moneyState.startingAssets+investments+emergency;const emergencyBalance=moneyState.startingEmergency+emergency;
 $("money-assets").textContent=rupees(assets);$("money-spend").textContent=rupees(expense);$("money-invest").textContent=rupees(investments);
 $("money-emergency").textContent=rupees(emergencyBalance);
 const percent=Math.max(0,Math.min(100,assets/10000000*100));$("goal-progress").style.width=percent+"%";
 $("goal-progress-label").textContent=percent.toFixed(1)+"%";$("goal-remaining").textContent=rupees(Math.max(0,10000000-assets))+" remaining before future returns";
 const list=$("money-entries");list.replaceChildren();
 if(!items.length)list.append(el("p","Nothing logged yet. Try an example above.","muted"));
 items.slice(0,15).forEach(i=>{const row=el("div",undefined,"money-entry"),info=el("div"),value=el("strong",(i.type==="expense"?"−":i.type==="emergency_withdrawal"?"−":"+")+rupees(i.amount),i.type);
 info.append(el("b",i.category),el("small",i.type.replaceAll("_"," ")+" · "+i.note));row.append(info,value);list.append(row)});
 const breakdown=$("money-breakdown");breakdown.replaceChildren();
 const categories={};items.filter(i=>i.type==="expense").forEach(i=>categories[i.category]=(categories[i.category]||0)+i.amount);
 if(!expense)breakdown.append(el("p","Confirmed expenses appear here.","muted"));
 else Object.entries(categories).sort((a,b)=>b[1]-a[1]).forEach(([name,value])=>{
 const row=el("div",undefined,"breakdown-row"),head=el("div"),track=el("div",undefined,"breakdown-track"),fill=el("div",undefined,"breakdown-fill");
 head.append(el("span",name),el("b",rupees(value)));fill.style.width=value/expense*100+"%";track.append(fill);row.append(head,track);breakdown.append(row)
 });
}
renderMoney();
