require("dotenv").config();
const express = require("express");
const { Pool } = require("pg");
const path = require("path");
const crypto = require("crypto");
const { registerLogisticsRoutes } = require("./logistics-agent");
const { registerMcpRoutes } = require("./mcp-server");


const app = express();
const PORT = process.env.PORT || 10000;
if (process.env.LOGISTICS_DATA_MODE === "shared") {
  app.use(express.json({limit:"1mb"}));
  require("./shared-api").registerShared(app);
  app.listen(PORT,()=>console.log("Shared logistics server listening on "+PORT));
} else {
if (!process.env.DATABASE_URL) throw new Error("Set DATABASE_URL for legacy mode.");
const pool = new Pool({
  connectionString: process.env.DATABASE_URL,
  ssl: process.env.DATABASE_SSL === "true" ? { rejectUnauthorized: false } : undefined
});
app.use(express.json({ limit: "1mb" }));
app.use(express.static(path.join(__dirname, "public")));
const route = fn => (req, res, next) => Promise.resolve(fn(req, res, next)).catch(next);

// The connected BuyBuddy database currently has one operational table: orders.
// Its existing logistics columns are used directly; no new tables or foreign keys are created.
const orderColumns = `id, customer_name, email, item_name, quantity, unit_price,
  shipping_fee, total, status, tracking_number, carrier, created_at, shipped_at,
  delivered_at, delay_alert, return_requested_at, return_tag, return_reason,
  inspection_status, refund_status, refund_amount`;

app.get("/api/health", route(async (_req, res) => {
  const r = await pool.query("SELECT to_regclass('public.orders') AS orders");
  if (!r.rows[0].orders) return res.status(503).json({ ok: false, error: "BuyBuddy orders table not found" });
  res.json({ ok: true, service: "BuyBuddy Logistics Agent", database: "existing BuyBuddy orders table", shiprocketConfigured: Boolean(process.env.SHIPROCKET_EMAIL && process.env.SHIPROCKET_PASSWORD), shiprocketWebhookConfigured: Boolean(process.env.SHIPROCKET_WEBHOOK_SECRET) });
}));
app.get("/api/orders", route(async (_req, res) => {
  const r = await pool.query(`SELECT ${orderColumns} FROM orders ORDER BY created_at DESC`);
  res.json(r.rows);
}));
app.post("/api/orders", (_req, res) => res.status(410).json({
  error: "Orders must be created through the existing BuyBuddy checkout."
}));
app.post("/api/orders/:id/pack", route(async (req, res) => {
  const r = await pool.query(
    "UPDATE orders SET status='PACKED' WHERE id::text=$1 AND UPPER(status) NOT IN ('PACKED','IN_TRANSIT','SHIPPED','DELIVERED') RETURNING *",
    [req.params.id]
  );
  if (!r.rowCount) return res.status(409).json({ error: "Order not found or already packed/shipped." });
  res.json(r.rows[0]);
}));
app.post("/api/orders/:id/ship", route(async (req, res) => {
  const tracking = "BB" + Math.random().toString(36).slice(2, 10).toUpperCase();
  const r = await pool.query(
    "UPDATE orders SET status='IN_TRANSIT', carrier='BuyBuddy Demo Logistics', tracking_number=$2, shipped_at=NOW() WHERE id::text=$1 AND UPPER(status)='PACKED' RETURNING *",
    [req.params.id, tracking]
  );
  if (!r.rowCount) return res.status(409).json({ error: "Pack the order before dispatch." });
  res.json(r.rows[0]);
}));
// Clearly labelled demo tracking. These sample checkpoints are not courier/GPS data.
app.get("/api/logistics/demo/track/:trackingNumber", route(async (req, res) => {
  const r = await pool.query("SELECT id,status,carrier,tracking_number,shipped_at,delivered_at FROM orders WHERE UPPER(tracking_number)=UPPER($1) LIMIT 1", [req.params.trackingNumber]);
  if (!r.rowCount) return res.status(404).json({ error: "Demo tracking number not found in BuyBuddy." });
  const order = r.rows[0];
  const start = new Date(order.shipped_at || Date.now());
  const points = [
    { status: "Shipment packed", location: "BuyBuddy fulfilment centre, Jodhpur", latitude: 26.2389, longitude: 73.0243, offset: 0 },
    { status: "Picked up by demo courier", location: "Pali demo checkpoint", latitude: 25.7711, longitude: 73.3234, offset: 5 },
    { status: "In transit", location: "Ajmer demo checkpoint", latitude: 26.4499, longitude: 74.6399, offset: 10 },
    { status: order.status === "DELIVERED" ? "Delivered (demo)" : "At Jaipur demo hub", location: "Jaipur demo checkpoint", latitude: 26.9124, longitude: 75.7873, offset: 16 }
  ];
  const count = order.status === "DELIVERED" ? 4 : 3;
  const events = points.slice(0,count).map(p => ({ status:p.status, location:p.location, latitude:p.latitude, longitude:p.longitude, date:new Date(start.getTime()+p.offset*60*60*1000).toISOString() }));
  res.json({ mode:"demo", simulated:true, awb:order.tracking_number, courier:"BuyBuddy Demo Logistics", currentStatus:order.status === "DELIVERED" ? "Delivered (demo)" : "In transit (demo)", estimatedDelivery:new Date(start.getTime()+36*60*60*1000).toISOString(), events });
}));

app.post("/api/orders/:id/deliver", route(async (req, res) => {
  const r = await pool.query(
    "UPDATE orders SET status='DELIVERED', delivered_at=NOW() WHERE id::text=$1 AND UPPER(status) IN ('IN_TRANSIT','SHIPPED') RETURNING *",
    [req.params.id]
  );
  if (!r.rowCount) return res.status(409).json({ error: "Only an in-transit order can be marked delivered." });
  res.json(r.rows[0]);
}));
app.post("/api/orders/:id/delay-alert", route(async (req, res) => {
  const r = await pool.query(
    "UPDATE orders SET delay_alert=$2 WHERE id::text=$1 AND UPPER(status) IN ('PACKED','IN_TRANSIT','SHIPPED') RETURNING *",
    [req.params.id, "Simulated delivery delay. Customer notification prepared for review; not sent."]
  );
  if (!r.rowCount) return res.status(409).json({ error: "Delay alerts require a packed or in-transit order." });
  res.json(r.rows[0]);
}));
app.post("/api/orders/:id/return", route(async (req, res) => {
  const r = await pool.query(
    `UPDATE orders SET return_requested_at=NOW(), return_tag='BB-RETURN-'||id::text,
      return_reason=$2 WHERE id::text=$1 AND UPPER(status)='DELIVERED'
      AND delivered_at >= NOW()-INTERVAL '7 days' AND return_requested_at IS NULL RETURNING *`,
    [req.params.id, String(req.body.reason || "Customer requested a return")]
  );
  if (!r.rowCount) return res.status(409).json({ error: "Return requires delivery within the last seven days and no existing return request." });
  res.json(r.rows[0]);
}));
app.post("/api/orders/:id/inspect", route(async (req, res) => {
  const decision = req.body.result;
  if (!["APPROVED", "REJECTED"].includes(decision)) return res.status(400).json({ error: "Inspection must be APPROVED or REJECTED." });
  const r = await pool.query(
    "UPDATE orders SET inspection_status=$2 WHERE id::text=$1 AND return_requested_at IS NOT NULL RETURNING *",
    [req.params.id, decision]
  );
  if (!r.rowCount) return res.status(409).json({ error: "Only a requested return can be inspected." });
  res.json(r.rows[0]);
}));
app.post("/api/orders/:id/refund", route(async (req, res) => {
  const r = await pool.query(
    "UPDATE orders SET refund_status='DEMO_REFUND_RECORDED', refund_amount=total WHERE id::text=$1 AND inspection_status='APPROVED' RETURNING *",
    [req.params.id]
  );
  if (!r.rowCount) return res.status(409).json({ error: "An approved return inspection is required." });
  res.json({ ...r.rows[0], note: "Demo record only. No money was transferred." });
}));

const initTrackingEvents = () => pool.query(
  "CREATE TABLE IF NOT EXISTS shiprocket_tracking_events (" +
  "event_id BIGSERIAL PRIMARY KEY, order_id INTEGER REFERENCES orders(id) ON DELETE CASCADE, " +
  "awb TEXT NOT NULL, courier_name TEXT, status TEXT NOT NULL, location TEXT, activity TEXT, " +
  "event_at TIMESTAMPTZ, raw_payload JSONB NOT NULL DEFAULT '{}'::jsonb, received_at TIMESTAMPTZ NOT NULL DEFAULT NOW())"
).then(() => pool.query("CREATE INDEX IF NOT EXISTS idx_shiprocket_events_awb_time ON shiprocket_tracking_events (awb, event_at DESC)"));

app.post("/api/courier-events", route(async (req, res) => {
  const expected = process.env.SHIPROCKET_WEBHOOK_SECRET || "";
  const supplied = req.get("x-api-key") || "";
  if (!expected) return res.status(503).json({ error: "Courier webhook secret is not configured." });
  const a = Buffer.from(expected), b = Buffer.from(supplied);
  if (a.length !== b.length || !crypto.timingSafeEqual(a, b)) return res.status(401).json({ error: "Unauthorized webhook." });
  const p = req.body || {};
  const awb = String(p.awb || p.awb_code || "").trim();
  if (!awb) return res.status(400).json({ error: "Missing AWB." });
  const status = String(p.current_status || p.shipment_status || p.status || "UPDATE").trim();
  const courier = String(p.courier_name || p.courier || "").trim();
  const location = String(p.location || p.current_location || p.scanned_location || "").trim();
  const activity = String(p.activity || p.status_description || p.current_status || "").trim();
  const rawTime = p.event_time || p.updated_at || p.date || null;
  const eventAt = rawTime && !Number.isNaN(Date.parse(rawTime)) ? new Date(rawTime) : null;
  const client = await pool.connect();
  try {
    await client.query("BEGIN");
    const found = await client.query("SELECT id FROM orders WHERE tracking_number=$1 LIMIT 1", [awb]);
    const orderId = found.rows[0] ? found.rows[0].id : null;
    await client.query(
      "INSERT INTO shiprocket_tracking_events (order_id,awb,courier_name,status,location,activity,event_at,raw_payload) VALUES ($1,$2,$3,$4,$5,$6,$7,$8::jsonb)",
      [orderId,awb,courier,status,location,activity,eventAt,JSON.stringify(p)]
    );
    if (orderId) {
      const upper = status.toUpperCase();
      const mapped = /DELIVERED/.test(upper) ? "DELIVERED" : (/OUT FOR DELIVERY|IN TRANSIT|PICKED UP|SHIPPED/.test(upper) ? "IN_TRANSIT" : null);
      if (mapped) await client.query(
        "UPDATE orders SET status=$2, carrier=COALESCE(NULLIF($3,''),carrier), delivered_at=CASE WHEN $2='DELIVERED' THEN COALESCE(delivered_at,NOW()) ELSE delivered_at END WHERE id=$1",
        [orderId,mapped,courier]
      );
    }
    await client.query("COMMIT");
    res.status(200).json({ received: true });
  } catch (e) { await client.query("ROLLBACK"); throw e; }
  finally { client.release(); }
}));
registerLogisticsRoutes(app, pool);
registerMcpRoutes(app, pool);

app.use("/api", (_req, res) => res.status(404).json({ error: "API endpoint not found." }));
app.use((err, _req, res, _next) => {
  console.error(err);
  res.status(500).json({ error: "Server error. Check Render logs." });
});
initTrackingEvents().then(() => app.listen(PORT, () => console.log("BuyBuddy Logistics Agent listening on " + PORT))).catch(err => { console.error("Tracking event schema initialization failed", err); process.exit(1); });
}
