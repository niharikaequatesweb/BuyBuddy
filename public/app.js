const ordersEl = document.getElementById("orders");
const messageEl = document.getElementById("message");
const money = value => "₹" + Number(value || 0).toLocaleString("en-IN", {maximumFractionDigits:2});
const escapeHtml = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));

async function api(url, options = {}) {
  const response = await fetch(url, {
    headers: {"Content-Type":"application/json", ...(options.headers || {})},
    ...options
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || "Something went wrong.");
  return data;
}
function say(text, isError = false) {
  messageEl.textContent = text;
  messageEl.style.color = isError ? "#a83226" : "#28734b";
}
function actionButton(label, action, id, extra = "") {
  return `<button class="button ${extra}" data-action="${action}" data-id="${id}">${label}</button>`;
}
function buttons(order) {
  const id = order.id;
  switch (order.status) {
    case "PLACED": return actionButton("Mark packed","pack",id);
    case "PACKED": return actionButton("Ship order","ship",id) + actionButton("Delay alert","delay",id,"secondary");
    case "SHIPPED": return actionButton("Mark delivered","deliver",id) + actionButton("Delay alert","delay",id,"secondary");
    case "DELIVERED": return actionButton("Request return","return",id,"secondary");
    case "RETURN_REQUESTED": return actionButton("Approve inspection","approve",id) + actionButton("Reject inspection","reject",id,"danger");
    case "RETURN_APPROVED": return actionButton("Process refund","refund",id);
    default: return "";
  }
}
function renderOrder(o) {
  const tracking = o.tracking_number ? `<p>Tracking: <b>${escapeHtml(o.tracking_number)}</b></p>` : "";
  const tag = o.return_tag ? `<p>Return tag: <b>${escapeHtml(o.return_tag)}</b></p>` : "";
  const alert = o.delay_alert ? `<div class="notice">${escapeHtml(o.delay_alert)}</div>` : "";
  const refund = o.refund_status ? `<p>Refund: ${escapeHtml(o.refund_status)} · ${money(o.refund_amount)}</p>` : "";
  return `<article class="order">
    <div><h3>#${o.id} · ${escapeHtml(o.item_name)}</h3>
      <p>${escapeHtml(o.customer_name)} · ${escapeHtml(o.email)}</p>
      <p>Qty: ${o.quantity} · Unit: ${money(o.unit_price)} · Shipping: ${money(o.shipping_fee)}</p>
      ${tracking}${tag}${refund}${alert}
    </div>
    <div><span class="pill">${escapeHtml(o.status.replaceAll("_"," "))}</span>
      <p class="amount">${money(o.total)}</p>
      ${o.return_reason ? `<p>Reason: ${escapeHtml(o.return_reason)}</p>` : ""}
      ${o.inspection_status ? `<p>Inspection: ${escapeHtml(o.inspection_status)}</p>` : ""}
    </div>
    <div class="actions">${buttons(o)}</div>
  </article>`;
}
async function loadOrders() {
  try {
    const orders = await api("/api/orders");
    ordersEl.innerHTML = orders.length ? orders.map(renderOrder).join("") : '<div class="empty">No orders yet. Create your first order above.</div>';
    document.getElementById("totalCount").textContent = orders.length;
    document.getElementById("progressCount").textContent = orders.filter(o => ["PLACED","PACKED","SHIPPED"].includes(o.status)).length;
    document.getElementById("returnCount").textContent = orders.filter(o => o.status.startsWith("RETURN")).length;
    document.getElementById("refundCount").textContent = orders.filter(o => o.status === "REFUNDED").length;
  } catch (error) {
    ordersEl.innerHTML = `<div class="empty">${escapeHtml(error.message)} Check the server and database configuration.</div>`;
  }
}
document.getElementById("orderForm").addEventListener("submit", async event => {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  const body = Object.fromEntries(form.entries());
  try {
    await api("/api/orders", {method:"POST", body:JSON.stringify(body)});
    event.currentTarget.reset();
    say("Order created and price calculated.");
    await loadOrders();
  } catch (error) { say(error.message, true); }
});
document.getElementById("refreshBtn").addEventListener("click", loadOrders);
ordersEl.addEventListener("click", async event => {
  const button = event.target.closest("button[data-action]");
  if (!button) return;
  const {action,id} = button.dataset;
  let endpoint = action;
  let body;
  if (action === "return") {
    const reason = prompt("Why is the customer returning this item?", "Item not as expected");
    if (reason === null) return;
    body = {reason};
  }
  if (action === "approve" || action === "reject") {
    endpoint = "inspect";
    body = {result: action === "approve" ? "APPROVED" : "REJECTED"};
  }
  try {
    button.disabled = true;
    await api(`/api/orders/${id}/${endpoint}`, {method:"POST", body:body ? JSON.stringify(body) : undefined});
    say("Workflow updated successfully.");
    await loadOrders();
  } catch (error) {
    say(error.message, true);
    button.disabled = false;
  }
});
loadOrders();
