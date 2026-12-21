const crypto = require("crypto");
const { McpServer } = require("@modelcontextprotocol/sdk/server/mcp.js");
const { StreamableHTTPServerTransport } = require("@modelcontextprotocol/sdk/server/streamableHttp.js");
const { z } = require("zod");

const SERVICE_URL = (process.env.PUBLIC_APP_URL || "https://buybuddy-logistics-oregon-zo2w.onrender.com").replace(/\/$/, "");

function authorized(req) {
  const expected = process.env.BUYBUDDY_MCP_API_KEY || "";
  const supplied = String(req.headers.authorization || "").replace(/^Bearer\s+/i, "");
  if (!expected || !supplied) return false;
  const a = Buffer.from(expected);
  const b = Buffer.from(supplied);
  return a.length === b.length && crypto.timingSafeEqual(a, b);
}

function createBuyBuddyMcp(pool) {
  const server = new McpServer({ name: "buybuddy-assistant", version: "1.0.0" });

  server.tool("list_orders", "Retrieve recent orders from the existing BuyBuddy PostgreSQL orders table. Returns real stored order records.", {
    limit: z.number().int().min(1).max(100).optional()
  }, async ({ limit = 25 }) => {
    const result = await pool.query(
      "SELECT id,customer_name,email,item_name,quantity,unit_price,shipping_fee,total,status,tracking_number,carrier,created_at,shipped_at,delivered_at,delay_alert,return_requested_at,return_tag,return_reason,inspection_status,refund_status,refund_amount FROM orders ORDER BY created_at DESC LIMIT $1",
      [limit]
    );
    return { content: [{ type: "text", text: JSON.stringify({ source: "existing BuyBuddy PostgreSQL orders table", count: result.rowCount, orders: result.rows }) }] };
  });

  server.tool("get_order", "Retrieve one order by its BuyBuddy order ID.", {
    order_id: z.string().min(1).max(80)
  }, async ({ order_id }) => {
    const result = await pool.query(
      "SELECT id,customer_name,email,item_name,quantity,unit_price,shipping_fee,total,status,tracking_number,carrier,created_at,shipped_at,delivered_at,delay_alert,return_requested_at,return_tag,return_reason,inspection_status,refund_status,refund_amount FROM orders WHERE id::text=$1 LIMIT 1",
      [order_id]
    );
    if (!result.rowCount) return { isError: true, content: [{ type: "text", text: "Order not found in the existing BuyBuddy database." }] };
    return { content: [{ type: "text", text: JSON.stringify({ source: "existing BuyBuddy PostgreSQL orders table", order: result.rows[0] }) }] };
  });

  server.tool("check_payment_status", "Check payment evidence stored for an order. The current BuyBuddy schema has no payment transaction ledger, so this tool never claims gateway capture or bank settlement.", {
    order_id: z.string().min(1).max(80)
  }, async ({ order_id }) => {
    const result = await pool.query("SELECT id,total,status,refund_status,refund_amount,created_at FROM orders WHERE id::text=$1 LIMIT 1", [order_id]);
    if (!result.rowCount) return { isError: true, content: [{ type: "text", text: "Order not found." }] };
    const o = result.rows[0];
    return { content: [{ type: "text", text: JSON.stringify({
      order_id: o.id,
      order_total: o.total,
      order_status: o.status,
      refund_status: o.refund_status || "No refund record",
      refund_amount: o.refund_amount || 0,
      payment_provider_status: "unavailable",
      verified_paid: null,
      limitation: "No payment transaction ledger or payment-provider API is connected to this BuyBuddy service. The order total is not proof of payment capture or settlement."
    }) }] };
  });

  server.tool("list_refunds", "Retrieve refund and return records from the existing BuyBuddy orders table. Refund rows are database records; demo refund entries do not represent money transferred.", {
    limit: z.number().int().min(1).max(100).optional()
  }, async ({ limit = 50 }) => {
    const result = await pool.query(
      "SELECT id,customer_name,item_name,total,return_requested_at,return_tag,return_reason,inspection_status,refund_status,refund_amount FROM orders WHERE return_requested_at IS NOT NULL OR refund_status IS NOT NULL ORDER BY return_requested_at DESC NULLS LAST LIMIT $1",
      [limit]
    );
    return { content: [{ type: "text", text: JSON.stringify({ count: result.rowCount, refunds: result.rows, note: "A DEMO_REFUND_RECORDED status is an internal demo record only; it does not confirm a payment-provider refund." }) }] };
  });

  server.tool("track_shipment", "Track a BuyBuddy shipment by order ID or AWB. Uses Shiprocket when credentials are configured; otherwise returns stored tracking events and clearly labels demo tracking.", {
    order_id: z.string().optional(),
    awb: z.string().optional()
  }, async ({ order_id, awb }) => {
    let trackingNumber = String(awb || "").trim();
    let order = null;
    if (order_id) {
      const found = await pool.query("SELECT id,status,tracking_number,carrier FROM orders WHERE id::text=$1 LIMIT 1", [order_id]);
      if (!found.rowCount) return { isError: true, content: [{ type: "text", text: "Order not found." }] };
      order = found.rows[0];
      trackingNumber = trackingNumber || String(order.tracking_number || "");
    }
    if (!trackingNumber) return { isError: true, content: [{ type: "text", text: "No tracking number is linked to this order yet." }] };

    if (/^BB/i.test(trackingNumber)) {
      const demo = await pool.query("SELECT id,status,carrier,tracking_number,shipped_at,delivered_at FROM orders WHERE UPPER(tracking_number)=UPPER($1) LIMIT 1", [trackingNumber]);
      if (!demo.rowCount) return { isError: true, content: [{ type: "text", text: "Demo tracking number not found." }] };
      const start = new Date(demo.rows[0].shipped_at || Date.now());
      const events = [
        { status: "Shipment packed (demo)", location: "Jodhpur demo checkpoint", latitude: 26.2389, longitude: 73.0243, at: start.toISOString() },
        { status: "Picked up (demo)", location: "Pali demo checkpoint", latitude: 25.7711, longitude: 73.3234, at: new Date(start.getTime()+5*3600000).toISOString() },
        { status: "In transit (demo)", location: "Ajmer demo checkpoint", latitude: 26.4499, longitude: 74.6399, at: new Date(start.getTime()+10*3600000).toISOString() },
        { status: demo.rows[0].status === "DELIVERED" ? "Delivered (demo)" : "At Jaipur demo hub", location: "Jaipur demo checkpoint", latitude: 26.9124, longitude: 75.7873, at: new Date(start.getTime()+16*3600000).toISOString() }
      ];
      return { content: [{ type: "text", text: JSON.stringify({ mode: "demo", simulated: true, awb: trackingNumber, status: demo.rows[0].status, events: events.slice(0, demo.rows[0].status === "DELIVERED" ? 4 : 3), warning: "These are sample checkpoints, not live courier GPS or Shiprocket events." }) }] };
    }

    if (process.env.SHIPROCKET_EMAIL && process.env.SHIPROCKET_PASSWORD) {
      const login = await fetch("https://apiv2.shiprocket.in/v1/external/auth/login", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: process.env.SHIPROCKET_EMAIL, password: process.env.SHIPROCKET_PASSWORD })
      });
      const auth = await login.json().catch(() => ({}));
      if (!login.ok || !auth.token) return { isError: true, content: [{ type: "text", text: "Shiprocket authentication failed. Check the configured API user credentials." }] };
      const response = await fetch("https://apiv2.shiprocket.in/v1/external/courier/track/awb/" + encodeURIComponent(trackingNumber), { headers: { Authorization: "Bearer " + auth.token } });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) return { isError: true, content: [{ type: "text", text: "Shiprocket tracking request failed: " + (data.message || response.status) }] };
      return { content: [{ type: "text", text: JSON.stringify({ mode: "shiprocket_live_api", awb: trackingNumber, tracking: data }) }] };
    }

    const stored = await pool.query("SELECT status,location,activity,event_at,received_at,courier_name FROM shiprocket_tracking_events WHERE awb=$1 ORDER BY event_at DESC NULLS LAST, received_at DESC LIMIT 50", [trackingNumber]);
    return { content: [{ type: "text", text: JSON.stringify({ mode: "stored_events_only", awb: trackingNumber, events: stored.rows, note: "No live Shiprocket credentials are configured; these are only previously stored webhook/API events." }) }] };
  });

  server.tool("get_dashboard", "Get live logistics dashboard metrics from the existing BuyBuddy orders table and the URL of its interactive dashboard.", {}, async () => {
    const result = await pool.query(`SELECT COUNT(*)::int AS total_orders,
      COUNT(*) FILTER (WHERE UPPER(status) IN ('PENDING','NOT_DISPATCHED','PACKED'))::int AS awaiting_dispatch,
      COUNT(*) FILTER (WHERE UPPER(status) IN ('IN_TRANSIT','SHIPPED'))::int AS in_transit,
      COUNT(*) FILTER (WHERE UPPER(status)='DELIVERED')::int AS delivered,
      COUNT(*) FILTER (WHERE delay_alert IS NOT NULL)::int AS delayed,
      COUNT(*) FILTER (WHERE return_requested_at IS NOT NULL AND inspection_status IS NULL)::int AS returns_pending,
      COUNT(*) FILTER (WHERE inspection_status='APPROVED')::int AS inspections_approved,
      COUNT(*) FILTER (WHERE refund_status IS NOT NULL)::int AS refund_records
      FROM orders`);
    return { content: [{ type: "text", text: JSON.stringify({ metrics: result.rows[0], interactive_dashboard: SERVICE_URL, dashboard_note: "Open the BuyBuddy dashboard URL for interactive Orders, Shipping & Tracking, Returns & Refunds, and Agent tabs. Metrics come from the existing orders table." }) }] };
  });

  return server;
}

function registerMcpRoutes(app, pool) {
  const handler = async (req, res) => {
    if (!authorized(req)) return res.status(process.env.BUYBUDDY_MCP_API_KEY ? 401 : 503).json({
      error: process.env.BUYBUDDY_MCP_API_KEY ? "Unauthorized. Configure the BuyBuddy Assistant bearer key." : "MCP API key is not configured on this service."
    });
    const server = createBuyBuddyMcp(pool);
    const transport = new StreamableHTTPServerTransport({ sessionIdGenerator: undefined });
    res.on("close", () => { transport.close().catch(() => {}); server.close().catch(() => {}); });
    try {
      await server.connect(transport);
      await transport.handleRequest(req, res, req.body);
    } catch (error) {
      console.error("BuyBuddy MCP request failed", error);
      if (!res.headersSent) res.status(500).json({ error: "MCP request failed." });
    }
  };
  app.post("/mcp", handler);
  app.get("/mcp", (req, res) => {
    if (!authorized(req)) return res.status(process.env.BUYBUDDY_MCP_API_KEY ? 401 : 503).json({ error: "Unauthorized or MCP API key not configured." });
    res.status(405).json({ error: "Use POST for Streamable HTTP MCP requests." });
  });
  app.delete("/mcp", (req, res) => {
    if (!authorized(req)) return res.status(401).json({ error: "Unauthorized." });
    res.status(405).json({ error: "Stateless MCP sessions do not support DELETE." });
  });
}

module.exports = { registerMcpRoutes };
