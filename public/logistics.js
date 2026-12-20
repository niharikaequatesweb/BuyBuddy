const kpis=document.getElementById("logisticsKpis"),messages=document.getElementById("agentMessages"),form=document.getElementById("agentForm"),input=document.getElementById("agentInput"),trackForm=document.getElementById("trackingForm"),trackInput=document.getElementById("trackingInput"),trackResult=document.getElementById("trackingResult");
function add(text,who="agent"){const n=document.createElement("div");n.className="agent-message"+(who==="user"?" user":"");n.textContent=text;messages.appendChild(n);messages.scrollTop=messages.scrollHeight}
async function load(){try{const s=await api("/api/logistics/summary");const a=[["Total orders",s.total_orders],["Awaiting dispatch",s.awaiting_dispatch],["In transit",s.in_transit],["Delivered",s.delivered],["Delayed",s.delayed],["Returns pending",s.returns_pending],["Inspection approved",s.inspections_approved],["Refunded",s.refunded]];kpis.innerHTML=a.map(([l,v])=>'<article class="logistics-kpi"><span>'+l+'</span><strong>'+Number(v||0)+'</strong></article>').join("")}catch(e){kpis.textContent="Could not load metrics. Check database connection."}}
form.addEventListener("submit",async e=>{e.preventDefault();const message=input.value.trim();if(!message)return;add(message,"user");input.value="";const b=form.querySelector("button");b.disabled=true;try{const r=await api("/api/logistics/agent",{method:"POST",body:JSON.stringify({message})});add(r.reply||"Completed.");if(r.order)await loadOrders();await load()}catch(e){add(e.message)}finally{b.disabled=false;input.focus()}});
trackForm.addEventListener("submit",async e=>{e.preventDefault();const t=trackInput.value.trim();try{const o=await api("/api/logistics/tracking/"+encodeURIComponent(t));drawTrackingMap(o)}catch(e){trackResult.textContent=e.message}});
add("Hi! I’m the BuyBuddy Logistics Agent. Ask for help, a summary, an order status or the seven-day return policy.");load();document.getElementById("logisticsRefresh").addEventListener("click",load);

// Demo map: sample route only; no real courier GPS is connected.
let deliveryMap, routeLine, deliveryMarker;
const demoRoute = [
  [26.9124,75.7873], // Demo dispatch hub: Jaipur
  [26.7070,75.9000], // Simulated transit point
  [26.4499,74.6399]  // Demo delivery area: Ajmer
];
function drawTrackingMap(order) {
  const mapEl=document.getElementById("trackingMap");
  if(!mapEl || typeof L==="undefined") {
    if(mapEl) mapEl.textContent="Map library could not load. Please refresh the page.";
    return;
  }
  if(!deliveryMap) {
    deliveryMap=L.map(mapEl).setView(demoRoute[1],8);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",{
      maxZoom:19,
      attribution:'&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
    }).addTo(deliveryMap);
    routeLine=L.polyline(demoRoute,{color:"#8b4229",weight:5,opacity:.8,dashArray:"9 8"}).addTo(deliveryMap);
    L.marker(demoRoute[0]).addTo(deliveryMap).bindPopup("Demo dispatch hub");
    L.marker(demoRoute[2]).addTo(deliveryMap).bindPopup("Demo delivery area");
    deliveryMap.fitBounds(routeLine.getBounds(),{padding:[24,24]});
  }
  const status=String(order.status||"").toUpperCase();
  const point=status==="DELIVERED"?demoRoute[2]:
    (["IN_TRANSIT","SHIPPED"].includes(status)?demoRoute[1]:demoRoute[0]);
  if(deliveryMarker) deliveryMap.removeLayer(deliveryMarker);
  deliveryMarker=L.marker(point).addTo(deliveryMap)
    .bindPopup("Order #"+order.id+" · "+status.replaceAll("_"," ")).openPopup();
  document.getElementById("trackingResult").textContent=
    "Order "+order.id+" · "+status.replaceAll("_"," ")+" · "+(order.carrier||"BuyBuddy demo carrier")+
    (order.delay_alert?" · "+order.delay_alert:"")+" · Demo route shown on map.";
  setTimeout(()=>deliveryMap.invalidateSize(),120);
}
