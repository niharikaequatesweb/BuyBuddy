require("dotenv").config();

const express = require("express");
const { Pool } = require("pg");
const path = require("path");

const app = express();
const PORT = process.env.PORT || 10000;

app.use(express.json());
app.use(express.static(path.join(__dirname, "public")));

const pool = new Pool({
  connectionString: process.env.DATABASE_URL,
  ssl: process.env.DATABASE_SSL === "true" ? { rejectUnauthorized: false } : undefined
});

const schema = `
CREATE TABLE IF NOT EXISTS orders (
  id SERIAL PRIMARY KEY,
  customer_name TEXT NOT NULL,
  email TEXT NOT NULL,
  item_name TEXT NOT NULL,
  quantity INTEGER NOT NULL CHECK (quantity > 0),
  unit_price NUMERIC(10,2) NOT NULL CHECK (unit_price >= 0),
  shipping_fee NUMERIC(10,2) NOT NULL DEFAULT 0,
  total NUMERIC(10,2) NOT NULL,
  status TEXT NOT NULL DEFAULT 'PLACED',
  tracking_number TEXT,
  carrier TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  shipped_at TIMESTAMPTZ,
  delivered_at TIMESTAMPTZ,
  delay_alert TEXT,
  return_requested_at TIMESTAMPTZ,
  return_tag TEXT,
  return_reason TEXT,
  inspection_status TEXT,
  refund_status TEXT,
  refund_amount NUMERIC(10,2)
);
`;

async function initDb() {
  await pool.query(schema);
}

const asyncRoute = fn => (req, res, next) =>
  Promise.resolve(fn(req, res, next)).catch(next);

const makeTracking = () => "BB" + Math.random().toString(36).slice(2, 10).toUpperCase();

app.get("/api/health", asyncRoute(async (_req, res) => {
  await pool.query("SELECT 1");
  res.json({ ok: true, service: "BuyBuddy API", database: "connected" });
}));

app.get("/api/orders", asyncRoute(async (_req, res) => {
  const result = await pool.query("SELECT * FROM orders ORDER BY created_at DESC");
  res.json(result.rows);
}));

app.post("/api/orders", asyncRoute(async (req, res) => {
  const { customerName, email, itemName, quantity, unitPrice, shippingFee = 0 } = req.body;
  if (!customerName || !email || !itemName) {
    return res.status(400).json({ error: "Customer name, email and item name are required." });
  }
  const qty = Number(quantity);
  const price = Number(unitPrice);
  const shipping = Number(shippingFee);
  if (!Number.isInteger(qty) || qty < 1 || !Number.isFinite(price) || price < 0 ||
      !Number.isFinite(shipping) || shipping < 0) {
    return res.status(400).json({ error: "Enter a valid quantity, item price and shipping fee." });
  }
  const total = qty * price + shipping;
  const result = await pool.query(
    `INSERT INTO orders (customer_name,email,item_name,quantity,unit_price,shipping_fee,total)
     VALUES ($1,$2,$3,$4,$5,$6,$7) RETURNING *`,
    [customerName.trim(), email.trim(), itemName.trim(), qty, price, shipping, total]
  );
  res.status(201).json(result.rows[0]);
}));

app.post("/api/orders/:id/pack", asyncRoute(async (req, res) => {
  const result = await pool.query(
    `UPDATE orders SET status='PACKED' WHERE id=$1 AND status='PLACED' RETURNING *`,
    [req.params.id]
  );
  if (!result.rowCount) return res.status(409).json({ error: "Only placed orders can be packed." });
  res.json(result.rows[0]);
}));

app.post("/api/orders/:id/ship", asyncRoute(async (req, res) => {
  const tracking = makeTracking();
  const result = await pool.query(
    `UPDATE orders SET status='SHIPPED', tracking_number=$2, carrier='BuyBuddy Demo Logistics',
     shipped_at=NOW(), delay_alert=NULL WHERE id=$1 AND status='PACKED' RETURNING *`,
    [req.params.id, tracking]
  );
  if (!result.rowCount) return res.status(409).json({ error: "Pack the order before shipping it." });
  res.json(result.rows[0]);
}));

app.post("/api/orders/:id/deliver", asyncRoute(async (req, res) => {
  const result = await pool.query(
    `UPDATE orders SET status='DELIVERED', delivered_at=NOW(), delay_alert=NULL
     WHERE id=$1 AND status='SHIPPED' RETURNING *`,
    [req.params.id]
  );
  if (!result.rowCount) return res.status(409).json({ error: "Only shipped orders can be marked delivered." });
  res.json(result.rows[0]);
}));

app.post("/api/orders/:id/delay-alert", asyncRoute(async (req, res) => {
  const message = "Delivery delay reported. Customer notification is ready for review.";
  const result = await pool.query(
    `UPDATE orders SET delay_alert=$2 WHERE id=$1 AND status IN ('SHIPPED','PACKED') RETURNING *`,
    [req.params.id, message]
  );
  if (!result.rowCount) return res.status(409).json({ error: "Delay alerts are available for packed or shipped orders." });
  res.json(result.rows[0]);
}));

app.post("/api/orders/:id/return", asyncRoute(async (req, res) => {
  const { reason } = req.body;
  const result = await pool.query(
    `UPDATE orders SET status='RETURN_REQUESTED', return_requested_at=NOW(),
     return_tag='BB-RETURN-' || id::text, return_reason=$2
     WHERE id=$1 AND status='DELIVERED'
       AND delivered_at >= NOW() - INTERVAL '7 days'
     RETURNING *`,
    [req.params.id, (reason || "Customer requested a return").trim()]
  );
  if (!result.rowCount) return res.status(409).json({ error: "Returns are accepted only within 7 days after delivery." });
  res.json(result.rows[0]);
}));

app.post("/api/orders/:id/inspect", asyncRoute(async (req, res) => {
  const { result: inspection } = req.body;
  if (!["APPROVED", "REJECTED"].includes(inspection)) {
    return res.status(400).json({ error: "Inspection result must be APPROVED or REJECTED." });
  }
  const status = inspection === "APPROVED" ? "RETURN_APPROVED" : "RETURN_REJECTED";
  const result = await pool.query(
    `UPDATE orders SET inspection_status=$2, status=$3
     WHERE id=$1 AND status='RETURN_REQUESTED' RETURNING *`,
    [req.params.id, inspection, status]
  );
  if (!result.rowCount) return res.status(409).json({ error: "Only requested returns can be inspected." });
  res.json(result.rows[0]);
}));

app.post("/api/orders/:id/refund", asyncRoute(async (req, res) => {
  const result = await pool.query(
    `UPDATE orders SET refund_status='REFUNDED', refund_amount=total, status='REFUNDED'
     WHERE id=$1 AND status='RETURN_APPROVED' AND inspection_status='APPROVED'
     RETURNING *`,
    [req.params.id]
  );
  if (!result.rowCount) return res.status(409).json({ error: "Refund requires an approved return inspection." });
  res.json(result.rows[0]);
}));

const { registerLogisticsRoutes } = require("./logistics-agent");
registerLogisticsRoutes(app, pool);

app.use("/api", (_req, res) => res.status(404).json({ error: "API endpoint not found." }));
app.use((err, _req, res, _next) => {
  console.error(err);
  res.status(500).json({ error: "Server error. Check the Render logs for details." });
});

initDb()
  .then(() => app.listen(PORT, () => console.log(`BuyBuddy running on port ${PORT}`)))
  .catch(err => {
    console.error("Database initialization failed:", err);
    process.exit(1);
  });
