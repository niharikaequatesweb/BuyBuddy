// BuyBuddy Logistics Agent — deterministic demo agent backed by the existing PostgreSQL orders table.
// Shipping events are simulated. No real courier, payment, or refund provider is contacted.
function registerLogisticsRoutes(app, pool) {
  const asyncRoute = fn => (req, res, next) => Promise.resolve(fn(req, res, next)).catch(next);

  app.get("/api/logistics/summary", asyncRoute(async (_req, res) => {
    const result = await pool.query(`
      SELECT
        COUNT(*)::int AS total_orders,
        COUNT(*) FILTER (WHERE status IN ('PLACED','PACKED'))::int AS awaiting_dispatch,
        COUNT(*) FILTER (WHERE status = 'SHIPPED')::int AS in_transit,
        COUNT(*) FILTER (WHERE status = 'DELIVERED')::int AS delivered,
        COUNT(*) FILTER (WHERE delay_alert IS NOT NULL)::int AS delayed,
        COUNT(*) FILTER (WHERE status = 'RETURN_REQUESTED')::int AS returns_pending,
        COUNT(*) FILTER (WHERE status = 'RETURN_APPROVED')::int AS inspections_approved,
        COUNT(*) FILTER (WHERE status = 'REFUNDED')::int AS refunded
      FROM orders
    `);
    res.json(result.rows[0]);
  }));

  app.get("/api/logistics/tracking/:trackingNumber", asyncRoute(async (req, res) => {
    const result = await pool.query(
      "SELECT id, item_name, status, tracking_number, carrier, shipped_at, delivered_at, delay_alert FROM orders WHERE UPPER(tracking_number)=UPPER($1)",
      [req.params.trackingNumber]
    );
    if (!result.rowCount) return res.status(404).json({ error: "No shipment was found for that tracking number." });
    res.json(result.rows[0]);
  }));

  app.post("/api/logistics/agent", asyncRoute(async (req, res) => {
    const message = String(req.body.message || "").trim();
    if (!message) return res.status(400).json({ error: "Enter a message for the Logistics Agent." });
    const lower = message.toLowerCase();
    const idMatch = message.match(/(?:order\s*#?\s*|#)(\d+)/i) || message.match(/\b(\d{1,8})\b/);
    const orderId = idMatch ? Number(idMatch[1]) : null;

    if (/help|what can you do|options/.test(lower)) {
      return res.json({ intent: "help", reply: "I can look up order status, check tracking, pack a placed order, dispatch a packed order, mark a simulated shipment delivered, flag a delivery delay, explain the seven-day return rule, and show logistics metrics. Include an order number, for example: “track order 12”." });
    }

    if (/summary|dashboard|how many|metrics|overview/.test(lower)) {
      const r = await pool.query(`
        SELECT COUNT(*)::int AS total,
          COUNT(*) FILTER (WHERE status IN ('PLACED','PACKED'))::int AS awaiting_dispatch,
          COUNT(*) FILTER (WHERE status='SHIPPED')::int AS in_transit,
          COUNT(*) FILTER (WHERE delay_alert IS NOT NULL)::int AS delayed,
          COUNT(*) FILTER (WHERE status='RETURN_REQUESTED')::int AS returns_pending,
          COUNT(*) FILTER (WHERE status='REFUNDED')::int AS refunded
        FROM orders`);
      const s = r.rows[0];
      return res.json({ intent: "summary", data: s, reply: `There are ${s.total} orders: ${s.awaiting_dispatch} awaiting dispatch, ${s.in_transit} in transit, ${s.delayed} delayed, ${s.returns_pending} returns awaiting inspection and ${s.refunded} refunded.` });
    }

    if (/seven.?day|return polic|return window/.test(lower)) {
      return res.json({ intent: "return_policy", reply: "Demo return policy: a return can be requested within seven days of the recorded delivery date. The order must be marked DELIVERED. The return is tagged for inspection; a refund can only be processed after an APPROVED inspection. This demo does not contact a payment provider." });
    }

    if (!orderId) {
      return res.json({ intent: "need_order_id", reply: "Please include the numeric order ID (for example, “status of order 12”) or a tracking number so I can look it up." });
    }

    const found = await pool.query("SELECT * FROM orders WHERE id=$1", [orderId]);
    if (!found.rowCount) return res.status(404).json({ error: `I couldn't find order #${orderId}. Check the order ID and try again.` });
    let order = found.rows[0];

    if (/pack|packing/.test(lower)) {
      const r = await pool.query("UPDATE orders SET status='PACKED' WHERE id=$1 AND status='PLACED' RETURNING *", [orderId]);
      if (!r.rowCount) return res.status(409).json({ error: "Only a PLACED order can be packed. Check its current status first." });
      order = r.rows[0];
      return res.json({ intent: "pack", order, reply: `Order #${orderId} is now marked PACKED.` });
    }

    if (/ship|dispatch|send out/.test(lower)) {
      if (order.status !== "PACKED") return res.status(409).json({ error: "This order must be PACKED before dispatch. Current status: " + order.status });
      const tracking = "BB" + Math.random().toString(36).slice(2, 10).toUpperCase();
      const r = await pool.query("UPDATE orders SET status='SHIPPED', tracking_number=$2, carrier='BuyBuddy Demo Logistics', shipped_at=NOW(), delay_alert=NULL WHERE id=$1 AND status='PACKED' RETURNING *", [orderId, tracking]);
      order = r.rows[0];
      return res.json({ intent: "ship", order, reply: `Order #${orderId} has been dispatched using the simulated BuyBuddy carrier. Tracking number: ${tracking}.` });
    }

    if (/return/.test(lower) && !/return polic|seven.?day/.test(lower)) {
      const r = await pool.query(
        `UPDATE orders SET status='RETURN_REQUESTED', return_requested_at=NOW(),
         return_tag='BB-RETURN-' || id::text, return_reason='Customer requested a return through Logistics Agent'
         WHERE id=$1 AND status='DELIVERED'
           AND delivered_at >= NOW() - INTERVAL '7 days' RETURNING *`,
        [orderId]
      );
      if (!r.rowCount) return res.status(409).json({ error: "A return can only be requested for a DELIVERED order within seven days of delivery." });
      order = r.rows[0];
      return res.json({ intent: "return", order, reply: `Return request created for order #${orderId}. Tag: ${order.return_tag}. The item is now awaiting inspection.` });
    }

    if (/inspect|inspection/.test(lower)) {
      const decision = /reject|decline|not approved/.test(lower) ? "REJECTED" : "APPROVED";
      const nextStatus = decision === "APPROVED" ? "RETURN_APPROVED" : "RETURN_REJECTED";
      const r = await pool.query(
        "UPDATE orders SET inspection_status=$2, status=$3 WHERE id=$1 AND status='RETURN_REQUESTED' RETURNING *",
        [orderId, decision, nextStatus]
      );
      if (!r.rowCount) return res.status(409).json({ error: "Only RETURN_REQUESTED orders can be inspected." });
      order = r.rows[0];
      return res.json({ intent: "inspection", order, reply: `Inspection for order #${orderId} recorded as ${decision}.` });
    }

    if (/refund/.test(lower)) {
      const r = await pool.query(
        "UPDATE orders SET refund_status='REFUNDED', refund_amount=total, status='REFUNDED' WHERE id=$1 AND status='RETURN_APPROVED' AND inspection_status='APPROVED' RETURNING *",
        [orderId]
      );
      if (!r.rowCount) return res.status(409).json({ error: "Refund requires an APPROVED return inspection." });
      order = r.rows[0];
      return res.json({ intent: "refund", order, reply: `Demo refund of ₹${Number(order.refund_amount).toFixed(2)} recorded for order #${orderId}. No payment provider was contacted.` });
    }

    if (/delay|late|delayed/.test(lower)) {
      if (!["PACKED", "SHIPPED"].includes(order.status)) return res.status(409).json({ error: "Delay alerts are available only for PACKED or SHIPPED orders." });
      const r = await pool.query("UPDATE orders SET delay_alert=$2 WHERE id=$1 RETURNING *", [orderId, "Delivery delay flagged by BuyBuddy Logistics Agent. Customer notification is ready for review."]);
      order = r.rows[0];
      return res.json({ intent: "delay_alert", order, reply: `A delay alert has been recorded for order #${orderId}. The customer notification is prepared for review; no email or SMS has been sent.` });
    }

    if (/deliver|delivered/.test(lower)) {
      const r = await pool.query("UPDATE orders SET status='DELIVERED', delivered_at=NOW(), delay_alert=NULL WHERE id=$1 AND status='SHIPPED' RETURNING *", [orderId]);
      if (!r.rowCount) return res.status(409).json({ error: "Only a SHIPPED order can be marked delivered in this demo." });
      order = r.rows[0];
      return res.json({ intent: "deliver", order, reply: `Order #${orderId} is marked DELIVERED in the simulated workflow.` });
    }

    const reply = `Order #${order.id} — ${order.item_name}. Status: ${order.status}. Total: ₹${Number(order.total).toFixed(2)}.` +
      (order.tracking_number ? ` Tracking: ${order.tracking_number} (${order.carrier || "carrier pending"}).` : " No tracking number has been generated yet.") +
      (order.delay_alert ? ` Alert: ${order.delay_alert}` : "");
    return res.json({ intent: "order_status", order, reply });
  }));
}

module.exports = { registerLogisticsRoutes };
