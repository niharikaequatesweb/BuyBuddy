const kpis=document.getElementById("logisticsKpis"),messages=document.getElementById("agentMessages"),form=document.getElementById("agentForm"),input=document.getElementById("agentInput"),trackForm=document.getElementById("trackingForm"),trackInput=document.getElementById("trackingInput"),trackResult=document.getElementById("trackingResult");
function add(text,who="agent"){const n=document.createElement("div");n.className="agent-message"+(who==="user"?" user":"");n.textContent=text;messages.appendChild(n);messages.scrollTop=messages.scrollHeight}
async function load(){try{const s=await api("/api/logistics/summary");const a=[["Total orders",s.total_orders],["Awaiting dispatch",s.awaiting_dispatch],["In transit",s.in_transit],["Delivered",s.delivered],["Delayed",s.delayed],["Returns pending",s.returns_pending],["Inspection approved",s.inspections_approved],["Refunded",s.refunded]];kpis.innerHTML=a.map(([l,v])=>'<article class="logistics-kpi"><span>'+l+'</span><strong>'+Number(v||0)+'</strong></article>').join("")}catch(e){kpis.textContent="Could not load metrics. Check database connection."}}
form.addEventListener("submit",async e=>{e.preventDefault();const message=input.value.trim();if(!message)return;add(message,"user");input.value="";const b=form.querySelector("button");b.disabled=true;try{const agent=document.getElementById("agentRole")?.value||"auto";const r=await api("/api/agents/chat",{method:"POST",body:JSON.stringify({message,agent})});add("["+String(r.agent||agent).toUpperCase()+" AGENT] "+(r.reply||"Completed."));if(r.order)await loadOrders();await load()}catch(e){add(e.message)}finally{b.disabled=false;input.focus()}});
trackForm.addEventListener("submit",async e=>{e.preventDefault();const awb=trackInput.value.trim();const mode=document.getElementById("trackingMode").value;trackResult.textContent=mode==="shiprocket"?"Connecting to Shiprocket for live courier scans…":"Loading simulated BuyBuddy demo tracking…";try{const url=mode==="shiprocket"?"/api/logistics/shiprocket/track/"+encodeURIComponent(awb):"/api/logistics/demo/track/"+encodeURIComponent(awb);const result=await api(url);renderRealTracking(mode==="demo"?result:{...result,simulated:false})}catch(e){trackResult.textContent=e.message;document.getElementById("trackingEvents").textContent=mode==="shiprocket"?"Real tracking could not be loaded. Check Shiprocket API credentials in Render and confirm the AWB exists in your Shiprocket account.":"No demo tracking events available. Dispatch a packed order first to generate a demo tracking number."}});
add("Hi! I’m BuyBuddy’s specialist support hub. Choose Auto route, Finance, Technical or Logistics, then include an order ID for a grounded record check. Finance and Technical checks are limited to fields available in the existing orders table.");load();document.getElementById("logisticsRefresh").addEventListener("click",load);


let realMap, realMarkers=[];
function renderRealTracking(data) {
  const safe=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const events=Array.isArray(data.events)?data.events:[];
  trackResult.textContent=(data.simulated?"DEMO TRACKING · ":"AWB ")+data.awb+" · "+(data.courier||"Courier not reported")+" · "+(data.currentStatus||"Status unavailable")+(data.estimatedDelivery?" · Estimated delivery: "+data.estimatedDelivery:"");
  const list=document.getElementById("trackingEvents");
  list.innerHTML=events.length?'<h4>Courier scan history</h4>'+events.map(e=>'<article class="tracking-event"><strong>'+safe(e.status)+'</strong><span>'+safe(e.location||"Location not provided")+'</span><time>'+safe(e.date||"Time not provided")+'</time></article>').join(""):'<p class="logistics-hint">Shiprocket returned no scan history yet. Check again after the courier scans the parcel.</p>';
  const coords=events.filter(e=>Number.isFinite(e.latitude)&&Number.isFinite(e.longitude)&&Math.abs(e.latitude)<=90&&Math.abs(e.longitude)<=180);
  const mapEl=document.getElementById("trackingMap");
  if(!coords.length){if(realMap){realMap.remove();realMap=null;}mapEl.innerHTML='<div class="map-no-location">Shiprocket has not supplied GPS coordinates for this shipment. Verified courier scan locations are shown above.</div>';return;}
  if(typeof L==="undefined"){mapEl.textContent="Map library could not load.";return;}
  if(!realMap){mapEl.innerHTML="";realMap=L.map(mapEl);L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",{maxZoom:19,attribution:'&copy; OpenStreetMap contributors · simulated route'}).addTo(realMap);}
  realMarkers.forEach(m=>realMap.removeLayer(m));realMarkers=[];
  coords.forEach((e,i)=>{const m=L.marker([e.latitude,e.longitude]).addTo(realMap).bindPopup(safe(e.status)+" · "+safe(e.location));realMarkers.push(m);});
  const bounds=L.latLngBounds(coords.map(e=>[e.latitude,e.longitude]));realMap.fitBounds(bounds,{padding:[25,25],maxZoom:12});
  setTimeout(()=>realMap.invalidateSize(),100);
}
