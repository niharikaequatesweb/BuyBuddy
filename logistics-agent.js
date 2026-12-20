// Logistics Agent uses only the existing BuyBuddy orders table.
function registerLogisticsRoutes(app, pool) {
  const route = fn => (req, res, next) => Promise.resolve(fn(req, res, next)).catch(next);
  app.get("/api/logistics/summary", route(async (_req, res) => {
    const r = await pool.query(`SELECT COUNT(*)::int AS total_orders,
      COUNT(*) FILTER (WHERE UPPER(status) IN ('PENDING','NOT_DISPATCHED','PACKED'))::int AS awaiting_dispatch,
      COUNT(*) FILTER (WHERE UPPER(status) IN ('IN_TRANSIT','SHIPPED'))::int AS in_transit,
      COUNT(*) FILTER (WHERE UPPER(status)='DELIVERED')::int AS delivered,
      COUNT(*) FILTER (WHERE delay_alert IS NOT NULL)::int AS delayed,
      COUNT(*) FILTER (WHERE return_requested_at IS NOT NULL AND inspection_status IS NULL)::int AS returns_pending,
      COUNT(*) FILTER (WHERE inspection_status='APPROVED')::int AS inspections_approved,
      COUNT(*) FILTER (WHERE refund_status='DEMO_REFUND_RECORDED')::int AS refunded
      FROM orders`);
    res.json(r.rows[0]);
  }));
  app.get("/api/logistics/tracking/:trackingNumber", route(async (req, res) => {
    const r = await pool.query(
      "SELECT id, status, carrier, tracking_number, delay_alert, shipped_at, delivered_at FROM orders WHERE UPPER(tracking_number)=UPPER($1)",
      [req.params.trackingNumber]
    );
    if (!r.rowCount) return res.status(404).json({ error: "Tracking number not found." });
    res.json(r.rows[0]);
  }));
  app.post("/api/logistics/agent", route(async (req, res) => {
    const msg = String(req.body.message || "").trim();
    const q = msg.toLowerCase();
    if (!msg) return res.status(400).json({ error: "Enter a message." });
    if (/help|options|what can you do/.test(q)) return res.json({ reply: "I can show logistics metrics, check an order, track a shipment, explain the seven-day return window, and guide simulated packing, dispatch, delivery and inspection. Use an order ID." });
    if (/summary|dashboard|metrics|overview/.test(q)) {
      const r = await pool.query("SELECT COUNT(*)::int AS total, COUNT(*) FILTER(WHERE UPPER(status) IN ('IN_TRANSIT','SHIPPED'))::int AS in_transit, COUNT(*) FILTER(WHERE delay_alert IS NOT NULL)::int AS delayed FROM orders");
      const x = r.rows[0];
      return res.json({ data: x, reply: `There are ${x.total} orders, ${x.in_transit} in transit and ${x.delayed} delayed.` });
    }
    if (/seven.?day|return polic|return window/.test(q)) return res.json({ reply: "Returns are accepted within seven days of the recorded delivery date. Inspection must be approved before a demo refund record is created. No payment provider is contacted." });
    const match = msg.match(/(?:order\s*)?(\d+)/i) || msg.match(/ORD-[A-Z0-9-]+/i);
    if (!match) return res.json({ reply: "Please include the numeric order ID, for example: status of order 12." });
    const id = match[1] || match[0];
    const r = await pool.query("SELECT id,status,tracking_number,carrier,delay_alert,return_tag,inspection_status,refund_status FROM orders WHERE id::text=$1", [id]);
    if (!r.rowCount) return res.status(404).json({ error: "Order not found." });
    const o = r.rows[0];
    return res.json({ order: o, reply: `Order ${id}: ${o.status}; tracking ${o.tracking_number || "not generated"}.${o.delay_alert ? " Delay: " + o.delay_alert : ""}` });
  }));
}
module.exports = { registerLogisticsRoutes };
