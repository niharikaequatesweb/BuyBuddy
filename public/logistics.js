const logisticsKpis = document.getElementById("logisticsKpis");
const agentMessages = document.getElementById("agentMessages");
const agentForm = document.getElementById("agentForm");
const agentInput = document.getElementById("agentInput");
const trackingForm = document.getElementById("trackingForm");
const trackingInput = document.getElementById("trackingInput");
const trackingResult = document.getElementById("trackingResult");

function addAgentMessage(text, who="agent") {
  const node = document.createElement("div");
  node.className = "agent-message" + (who === "user" ? " user" : "");
  node.textContent = text;
  agentMessages.appendChild(node);
  agentMessages.scrollTop = agentMessages.scrollHeight;
}
async function loadLogisticsSummary() {
  try {
    const s = await api("/api/logistics/summary");
    const items = [
      ["Total orders",s.total_orders],["Awaiting dispatch",s.awaiting_dispatch],
      ["In transit",s.in_transit],["Delivered",s.delivered],
      ["Delayed",s.delayed],["Returns pending",s.returns_pending],
      ["Inspection approved",s.inspections_approved],["Refunded",s.refunded]
    ];
    logisticsKpis.innerHTML = items.map(([label,value]) =>
      '<article class="logistics-kpi"><span>'+label+'</span><strong>'+Number(value||0)+'</strong></article>'
    ).join("");
  } catch (e) {
    logisticsKpis.innerHTML = '<p class="muted">Could not load logistics metrics. Check the API/database connection.</p>';
  }
}
agentForm.addEventListener("submit", async event => {
  event.preventDefault();
  const message = agentInput.value.trim();
  if (!message) return;
  addAgentMessage(message,"user");
  agentInput.value = "";
  const send = agentForm.querySelector("button");
  send.disabled = true;
  try {
    const result = await api("/api/logistics/agent",{method:"POST",body:JSON.stringify({message})});
    addAgentMessage(result.reply || "The request was completed.");
    if (result.order) await loadOrders();
    await loadLogisticsSummary();
  } catch (e) {
    addAgentMessage(e.message);
  } finally { send.disabled = false; agentInput.focus(); }
});
trackingForm.addEventListener("submit", async event => {
  event.preventDefault();
  const tracking = trackingInput.value.trim();
  if (!tracking) return;
  trackingResult.textContent = "Looking up shipment…";
  try {
    const o = await api("/api/logistics/tracking/"+encodeURIComponent(tracking));
    trackingResult.textContent = "Order #"+o.id+" · "+o.item_name+" · "+o.status+
      (o.carrier ? " · "+o.carrier : "")+
      (o.delay_alert ? " · Alert: "+o.delay_alert : "")+
      (o.delivered_at ? " · Delivered: "+new Date(o.delivered_at).toLocaleString() : "");
  } catch(e) { trackingResult.textContent = e.message; }
});
addAgentMessage("Hi! I'm the BuyBuddy Logistics Agent. Ask me to check an order, pack it, dispatch it, flag a delay, or explain the return policy. Try “help” to see all commands.");
loadLogisticsSummary();

document.getElementById("logisticsRefresh").addEventListener("click", loadLogisticsSummary);
