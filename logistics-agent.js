// BuyBuddy logistics routes: existing order database + optional real Shiprocket tracking.
let shiprocketToken = null;
let shiprocketTokenExpiry = 0;

async function getShiprocketToken() {
  if (shiprocketToken && Date.now() < shiprocketTokenExpiry) return shiprocketToken;
  const email = process.env.SHIPROCKET_EMAIL;
  const password = process.env.SHIPROCKET_PASSWORD;
  if (!email || !password) {
    const err = new Error("Shiprocket API credentials are not configured in Render.");
    err.status = 503;
    throw err;
  }
  const response = await fetch("https://apiv2.shiprocket.in/v1/external/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password })
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok || !data.token) {
    const err = new Error(data.message || "Shiprocket authentication failed. Check API user credentials.");
    err.status = 502;
    throw err;
  }
  shiprocketToken = data.token;
  shiprocketTokenExpiry = Date.now() + 9 * 24 * 60 * 60 * 1000;
  return shiprocketToken;
}

async function shiprocketGet(url) {
  const token = await getShiprocketToken();
  const response = await fetch(url, { headers: { Authorization: "Bearer " + token, "Content-Type": "application/json" } });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const err = new Error(data.message || "Shiprocket tracking request failed.");
    err.status = response.status === 401 ? 502 : response.status;
    throw err;
  }
  return data;
}

function registerLogisticsRoutes(app, pool) {
  const route = fn => (req, res, next) => Promise.resolve(fn(req, res, next)).catch(next);
  app.get("/api/health", route(async (_req, res) => {
    const r = await pool.query("SELECT to_regclass('public.orders') AS orders");
    res.json({ ok: Boolean(r.rows[0].orders), service: "BuyBuddy Logistics Agent", shiprocketConfigured: Boolean(process.env.SHIPROCKET_EMAIL && process.env.SHIPROCKET_PASSWORD) });
  }));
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

  // Attach a real AWB already generated in the Shiprocket dashboard/API to an existing BuyBuddy order.
  app.post("/api/orders/:id/shiprocket/awb", route(async (req, res) => {
    const awb = String(req.body.awb || "").trim();
    if (!/^[A-Za-z0-9-]{6,30}$/.test(awb)) return res.status(400).json({ error: "Enter a valid AWB number." });
    const r = await pool.query(
      "UPDATE orders SET tracking_number=$2, carrier=COALESCE(NULLIF($3,''),'Shiprocket') WHERE id::text=$1 AND UPPER(status) IN ('PACKED','IN_TRANSIT','SHIPPED') RETURNING id,status,tracking_number,carrier",
      [req.params.id,awb,String(req.body.courier || "Shiprocket").trim()]
    );
    if (!r.rowCount) return res.status(409).json({ error: "Pack the order first. Only packed or dispatched orders can be linked to a real AWB." });
    res.json({ order: r.rows[0], message: "Real AWB linked. Tracking can now be fetched from Shiprocket." });
  }));

  app.get("/api/logistics/shiprocket/track/:awb", route(async (req, res) => {
    const awb = String(req.params.awb || "").trim();
    if (!/^[A-Za-z0-9-]{6,30}$/.test(awb)) return res.status(400).json({ error: "Invalid AWB number." });
    const data = await shiprocketGet("https://apiv2.shiprocket.in/v1/external/courier/track/awb/" + encodeURIComponent(awb));
    const root = data.tracking_data || data;
    const activities = root.shipment_track_activities || root.track_activities || root.activities || [];
    const shipment = Array.isArray(root.shipment_track) ? root.shipment_track[0] : (root.shipment_track || {});
    const events = (Array.isArray(activities) ? activities : []).map(x => ({
      status: x.status || x.activity || x.tracking_status || "Update",
      location: x.location || x.city || x.scanned_location || "",
      date: x.date || x.activity_date || x.event_time || "",
      latitude: Number(x.latitude || x.lat) || null,
      longitude: Number(x.longitude || x.lng || x.lon) || null
    }));
    const result = {
      awb,
      courier: shipment.courier_name || root.courier_name || "",
      currentStatus: root.track_status || root.current_status || shipment.current_status || shipment.status || "Tracking response received",
      estimatedDelivery: shipment.edd || shipment.etd || root.edd || null,
      origin: shipment.origin || root.origin || null,
      destination: shipment.destination || root.destination || null,
      deliveredDate: shipment.delivered_date || null,
      events,
      raw: data
    };
    const linked = await pool.query("SELECT id FROM orders WHERE tracking_number=$1 LIMIT 1", [awb]);
    if (linked.rowCount) {
      for (const event of events.slice(0, 30)) {
        await pool.query(
          "INSERT INTO shiprocket_tracking_events (order_id,awb,courier_name,status,location,activity,event_at,raw_payload) VALUES ($1,$2,$3,$4,$5,$6,$7,$8::jsonb)",
          [linked.rows[0].id,awb,result.courier,event.status,event.location,event.status,event.date && !Number.isNaN(Date.parse(event.date)) ? new Date(event.date) : null,JSON.stringify(event)]
        );
      }
    }
    res.json(result);
  }));

  app.get("/api/logistics/tracking/:trackingNumber", route(async (req, res) => {
    const r = await pool.query("SELECT id,status,carrier,tracking_number,delay_alert,shipped_at,delivered_at FROM orders WHERE UPPER(tracking_number)=UPPER($1)", [req.params.trackingNumber]);
    if (!r.rowCount) return res.status(404).json({ error: "Tracking number not found in BuyBuddy." });
    res.json(r.rows[0]);
  }));
  app.get("/api/logistics/shiprocket/events/:awb", route(async (req, res) => {
    const r = await pool.query("SELECT status,location,activity,event_at,received_at,courier_name FROM shiprocket_tracking_events WHERE awb=$1 ORDER BY event_at DESC NULLS LAST, received_at DESC LIMIT 50", [req.params.awb]);
    res.json({ events: r.rows });
  }));
  app.post("/api/logistics/agent", route(async (req, res) => {
    const msg = String(req.body.message || "").trim();
    const q = msg.toLowerCase();
    if (!msg) return res.status(400).json({ error: "Enter a message." });
    if (/help|options|what can you do/.test(q)) return res.json({ reply: "I can show logistics metrics, check an order, explain the seven-day return policy and help with real Shiprocket AWB tracking. Include an order ID or AWB." });
    if (/summary|dashboard|metrics|overview/.test(q)) {
      const r = await pool.query("SELECT COUNT(*)::int AS total, COUNT(*) FILTER(WHERE UPPER(status) IN ('IN_TRANSIT','SHIPPED'))::int AS in_transit, COUNT(*) FILTER(WHERE delay_alert IS NOT NULL)::int AS delayed FROM orders");
      const x = r.rows[0];
      return res.json({ data: x, reply: `There are ${x.total} orders, ${x.in_transit} in transit and ${x.delayed} delayed.` });
    }
    if (/seven.?day|return polic|return window/.test(q)) return res.json({ reply: "Returns are accepted within seven days of the recorded delivery date. Inspection must be approved before a demo refund record is created. No payment provider is contacted." });
    const match = msg.match(/(?:order\s*)?(\d+)/i);
    if (!match) return res.json({ reply: "Please include the numeric BuyBuddy order ID, or enter an AWB in the Shipping & Tracking tab." });
    const id = match[1];
    const r = await pool.query("SELECT id,status,tracking_number,carrier,delay_alert,return_tag,inspection_status,refund_status FROM orders WHERE id::text=$1", [id]);
    if (!r.rowCount) return res.status(404).json({ error: "Order not found." });
    const o = r.rows[0];
    return res.json({ order: o, reply: `Order ${id}: ${o.status}; tracking ${o.tracking_number || "not linked"}.${o.delay_alert ? " Delay: " + o.delay_alert : ""}` });
  }));
}
module.exports = { registerLogisticsRoutes };
