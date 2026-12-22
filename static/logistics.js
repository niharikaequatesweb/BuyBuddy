"use strict";
const $=id=>document.getElementById(id);
let reviewToken="",config={};
const node=(tag,text,cls)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e};
const money=n=>new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR",maximumFractionDigits:0}).format(Number(n||0));
const statusLabel=s=>String(s||"UNKNOWN").replaceAll("_"," ");
async function api(url,method="GET",body){
 const r=await fetch(url,{method,headers:{"Content-Type":"application/json",...(reviewToken?{"X-Review-Token":reviewToken}:{})},...(body?{body:JSON.stringify(body)}:{})});
 const d=await r.json().catch(()=>({}));if(!r.ok)throw Error(typeof d.detail==="string"?d.detail:"Request failed ("+r.status+")");return d
}
function notice(message){$("log-status").textContent=message}
function backup(r){notice(r.backup?.state==="pending"?"Saved locally; Meko backup pending. Do not repeat the action.":r.backup?.state==="verified"?"Meko backup verified.":"Demo action saved.")}
async function refresh(){
 const [summary,orders]=await Promise.all([api("/api/logistics/summary"),api("/api/logistics/orders?q="+encodeURIComponent($("log-search").value.trim()))]);
 const cards=[["Shipments",summary.total],["Awaiting dispatch",summary.awaiting_dispatch],["In transit",summary.in_transit],["Delivered",summary.delivered]].map(([l,v])=>{const card=node("article",undefined,"log-kpi");card.append(node("span",l),node("strong",Number(v||0)));return card});
 $("log-kpis").replaceChildren(...cards);renderOrders(orders.orders||[]);
}
function showTab(tab){document.querySelectorAll("[data-log-tab]").forEach(t=>t.classList.toggle("active",t.dataset.logTab===tab));$("log-orders-panel").hidden=tab!=="orders";$("log-tracking-panel").hidden=tab!=="tracking"}
function button(text,fn){const b=node("button",text,"log-action");b.type="button";b.onclick=async()=>{b.disabled=true;try{await fn()}catch(e){notice(e.message)}finally{b.disabled=false}};return b}
function cell(...children){const td=node("td");td.append(...children);return td}
function renderOrders(rows){
 const body=$("log-order-rows");body.replaceChildren();
 if(!rows.length){const tr=node("tr"),td=node("td","No matching shipments found.");td.colSpan=6;tr.append(td);body.append(tr);return}
 rows.forEach(o=>{
  const tr=node("tr"),a=cell();
  if(o.reason==="MANUAL_REVIEW_PENDING"){a.append(node("small","Warehouse review required"))}
  else if(["NOT_DISPATCHED","PACKED","BOOKED"].includes(o.shipment_status)){
   a.append(button("Dispatch demo",async()=>{const r=await api("/api/logistics/orders/"+encodeURIComponent(o.order_id)+"/dispatch-demo","POST",{});backup(r);await refresh();await track(r.shipment_id);showTab("tracking")}));
  }else if(o.shipment_status==="IN_TRANSIT"){
   a.append(button("Mark delivered",async()=>{const r=await api("/api/logistics/shipments/"+encodeURIComponent(o.shipment_id)+"/deliver-demo","POST",{});backup(r);await refresh();await track(o.shipment_id);showTab("tracking")}));
  }
  a.append(button("Track",async()=>{await track(o.shipment_id);showTab("tracking")}));
  tr.append(cell(node("strong",o.order_id),node("small",o.created_at)),cell(node("strong",o.shipment_id),node("small",o.carrier)),cell(node("span",o.destination_city)),cell(node("span",money(o.amount))),cell(node("span",statusLabel(o.shipment_status),"log-pill")),a);
  body.append(tr)
 })
}
async function track(ref){
 $("log-track-id").value=ref;$("log-track-summary").textContent="Loading simulated tracking…";
 try{
  const d=await api("/api/logistics/track/"+encodeURIComponent(ref)),s=d.shipment;
  $("log-track-summary").textContent="DEMO TRACKING · "+s.shipment_id+" · "+s.order_id+" · "+statusLabel(s.status)+" · Destination: "+(s.destination_city||"Not specified")+". "+d.notice;
  const route=node("div",undefined,"demo-route");route.append(node("h3","Illustrative route"));
  if(d.events.length){
   d.events.forEach(e=>{const p=node("div",undefined,"demo-point");p.append(node("strong",e.location),node("small",e.status));route.append(p)});
  }else route.append(node("p","No simulated route scans yet. Verified demo status events appear below."));
  $("log-map").replaceChildren(route);
  const history=(d.history||[]).map(e=>({status:statusLabel(e.status),event_at:e.event_at,location:"Operational ledger"}));
  const all=[...history,...d.events].sort((a,b)=>a.event_at.localeCompare(b.event_at));
  $("log-events").replaceChildren(...all.map(e=>{const r=node("article",undefined,"log-event");r.append(node("strong",e.status),node("span",e.location),node("time",new Date(e.event_at).toLocaleString()));return r}));
 }catch(e){$("log-track-summary").textContent=e.message;$("log-events").replaceChildren();$("log-map").replaceChildren()}
}
$("log-auth-form").onsubmit=async e=>{e.preventDefault();reviewToken=$("log-token").value.trim();try{await refresh();$("log-token").value="";$("log-auth-message").textContent="";$("log-auth").hidden=true;$("log-content").hidden=false}catch(err){reviewToken="";$("log-auth-message").textContent=err.message}};
$("log-search-form").onsubmit=e=>{e.preventDefault();refresh().catch(e=>notice(e.message))};
$("log-track-form").onsubmit=e=>{e.preventDefault();track($("log-track-id").value.trim())};
$("log-refresh").onclick=()=>refresh().catch(e=>notice(e.message));
document.querySelectorAll("[data-log-tab]").forEach(b=>b.onclick=()=>showTab(b.dataset.logTab));
(async()=>{try{config=await api("/api/config");if(!config.review_token_required){await refresh();$("log-auth").hidden=true;$("log-content").hidden=false}}catch(e){$("log-auth-message").textContent=e.message}})();
