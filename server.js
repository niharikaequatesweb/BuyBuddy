require("dotenv").config();
const express = require("express");
const { Pool } = require("pg");
const path = require("path");
const { registerLogisticsRoutes } = require("./logistics-agent");

if (!process.env.DATABASE_URL) throw new Error("Set DATABASE_URL to the existing BuyBuddy operational PostgreSQL database.");
const app=express(), PORT=process.env.PORT||10000;
const pool=new Pool({connectionString:process.env.DATABASE_URL,ssl:process.env.DATABASE_SSL==="true"?{rejectUnauthorized:false}:undefined});
app.use(express.json()); app.use(express.static(path.join(__dirname,"public")));
const route=fn=>(req,res,next)=>Promise.resolve(fn(req,res,next)).catch(next);

async function initDb(){
  // Additive table only: never create or replace BuyBuddy's orders table.
  await pool.query(`CREATE TABLE IF NOT EXISTS logistics_order_meta(
    order_id TEXT PRIMARY KEY REFERENCES orders(order_id) ON DELETE CASCADE,
    tracking_number TEXT UNIQUE, delay_alert TEXT, return_requested_at TIMESTAMPTZ,
    return_tag TEXT, return_reason TEXT, inspection_status TEXT,
    refund_demo_status TEXT, refund_demo_amount INTEGER
  )`);
}
const orderSelect=`
 SELECT o.order_id AS id,o.status AS order_status,
   COALESCE(s.status,o.status) AS status,c.amount AS total,
   COALESCE(string_agg(p.name || ' × ' || oi.quantity, ', ' ORDER BY p.name),'BuyBuddy order') AS item_name,
   COALESCE(sum(oi.quantity),0)::int AS quantity,
   COALESCE(sum(oi.unit_price*oi.quantity),c.amount)::numeric AS unit_price,
   'Existing BuyBuddy customer'::text AS customer_name,
   ''::text AS email,0::numeric AS shipping_fee,
   m.tracking_number,s.carrier,m.delay_alert,m.return_tag,m.return_reason,m.inspection_status,
   m.refund_demo_status AS refund_status,m.refund_demo_amount AS refund_amount,
   o.created_at,s.estimated_date
 FROM orders o JOIN checkouts c USING(checkout_id)
 LEFT JOIN order_items oi USING(order_id) LEFT JOIN products p USING(product_id)
 LEFT JOIN shipments s USING(order_id) LEFT JOIN logistics_order_meta m USING(order_id)
 GROUP BY o.order_id,o.status,c.amount,s.status,s.carrier,s.estimated_date,m.order_id,m.tracking_number,m.delay_alert,m.return_tag,m.return_reason,m.inspection_status,m.refund_demo_status,m.refund_demo_amount
 ORDER BY o.created_at DESC`;
app.get("/api/health",route(async(_req,res)=>{
 const r=await pool.query("SELECT to_regclass('public.orders') orders,to_regclass('public.shipments') shipments,to_regclass('public.checkouts') checkouts");
 if(!r.rows[0].orders||!r.rows[0].shipments||!r.rows[0].checkouts)return res.status(503).json({ok:false,error:"BuyBuddy operational tables not found"});
 res.json({ok:true,service:"BuyBuddy Logistics Agent",database:"existing BuyBuddy operational database"});
}));
app.get("/api/orders",route(async(_req,res)=>{const r=await pool.query(orderSelect);res.json(r.rows)}));
app.post("/api/orders",(_req,res)=>res.status(410).json({error:"Orders must be created through BuyBuddy checkout so the existing customer, payment and order records stay linked."}));
app.post("/api/orders/:id/pack",route(async(req,res)=>{
 const r=await pool.query("UPDATE shipments SET status='PACKED',reason='NONE' WHERE order_id=$1 AND status='NOT_DISPATCHED' RETURNING *",[req.params.id]);
 if(!r.rowCount)return res.status(409).json({error:"Only a NOT_DISPATCHED shipment can be packed."});
 await pool.query("INSERT INTO logistics_order_meta(order_id) VALUES($1) ON CONFLICT DO NOTHING",[req.params.id]);res.json(r.rows[0]);
}));
app.post("/api/orders/:id/ship",route(async(req,res)=>{
 const tracking="BB"+Math.random().toString(36).slice(2,10).toUpperCase();
 const r=await pool.query("UPDATE shipments SET status='IN_TRANSIT',carrier='BuyBuddy Demo Logistics',reason='SIMULATED' WHERE order_id=$1 AND status='PACKED' RETURNING *",[req.params.id]);
 if(!r.rowCount)return res.status(409).json({error:"Pack the shipment before dispatch."});
 await pool.query("INSERT INTO logistics_order_meta(order_id,tracking_number) VALUES($1,$2) ON CONFLICT(order_id) DO UPDATE SET tracking_number=EXCLUDED.tracking_number",[req.params.id,tracking]);
 await pool.query("INSERT INTO shipment_events(event_id,shipment_id,status,event_at) VALUES($1,$2,'IN_TRANSIT',NOW()::text)",[r.rows[0].shipment_id+"-"+Date.now(),r.rows[0].shipment_id]);
 res.json({...r.rows[0],tracking_number:tracking});
}));
app.post("/api/orders/:id/deliver",route(async(req,res)=>{
 const r=await pool.query("UPDATE shipments SET status='DELIVERED',reason='SIMULATED' WHERE order_id=$1 AND status='IN_TRANSIT' RETURNING *",[req.params.id]);
 if(!r.rowCount)return res.status(409).json({error:"Only an IN_TRANSIT shipment can be marked delivered."});
 await pool.query("INSERT INTO shipment_events(event_id,shipment_id,status,event_at) VALUES($1,$2,'DELIVERED',NOW()::text)",[r.rows[0].shipment_id+"-"+Date.now(),r.rows[0].shipment_id]);res.json(r.rows[0]);
}));
app.post("/api/orders/:id/delay-alert",route(async(req,res)=>{
 await pool.query("INSERT INTO logistics_order_meta(order_id) VALUES($1) ON CONFLICT DO NOTHING",[req.params.id]);
 const r=await pool.query("UPDATE logistics_order_meta SET delay_alert=$2 WHERE order_id=$1 AND EXISTS(SELECT 1 FROM shipments WHERE order_id=$1 AND status IN ('PACKED','IN_TRANSIT')) RETURNING *",[req.params.id,"Simulated delivery delay. Customer notification prepared for review; not sent."]);
 if(!r.rowCount)return res.status(409).json({error:"Delay alerts require a packed or in-transit shipment."});res.json(r.rows[0]);
}));
app.post("/api/orders/:id/return",route(async(req,res)=>{
 await pool.query("INSERT INTO logistics_order_meta(order_id) VALUES($1) ON CONFLICT DO NOTHING",[req.params.id]);
 const r=await pool.query(`UPDATE logistics_order_meta m SET return_requested_at=NOW(),return_tag='BB-RETURN-'||o.order_id,return_reason=$2
 FROM orders o JOIN shipments s USING(order_id) WHERE m.order_id=o.order_id AND o.order_id=$1 AND s.status='DELIVERED'
 AND EXISTS(SELECT 1 FROM shipment_events e WHERE e.shipment_id=s.shipment_id AND e.status='DELIVERED' AND e.event_at::timestamptz>=NOW()-INTERVAL '7 days') RETURNING m.*`,[req.params.id,String(req.body.reason||"Customer requested a return")]);
 if(!r.rowCount)return res.status(409).json({error:"Return requires a delivery event recorded within the last seven days."});res.json(r.rows[0]);
}));
app.post("/api/orders/:id/inspect",route(async(req,res)=>{
 const decision=req.body.result;if(!["APPROVED","REJECTED"].includes(decision))return res.status(400).json({error:"Inspection must be APPROVED or REJECTED."});
 const r=await pool.query("UPDATE logistics_order_meta SET inspection_status=$2 WHERE order_id=$1 AND return_requested_at IS NOT NULL RETURNING *",[req.params.id,decision]);
 if(!r.rowCount)return res.status(409).json({error:"Only a requested return can be inspected."});res.json(r.rows[0]);
}));
app.post("/api/orders/:id/refund",route(async(req,res)=>{
 const r=await pool.query(`UPDATE logistics_order_meta m SET refund_demo_status='DEMO_REFUND_RECORDED',refund_demo_amount=c.amount
 FROM orders o JOIN checkouts c USING(checkout_id) WHERE m.order_id=o.order_id AND o.order_id=$1 AND m.inspection_status='APPROVED' RETURNING m.*`,[req.params.id]);
 if(!r.rowCount)return res.status(409).json({error:"An approved return inspection is required."});
 res.json({...r.rows[0],note:"Demo record only. No money was transferred."});
}));
registerLogisticsRoutes(app,pool);
app.use("/api",(_req,res)=>res.status(404).json({error:"API endpoint not found."}));
app.use((err,_req,res,_next)=>{console.error(err);res.status(500).json({error:"Server error. Check Render logs."})});
initDb().then(()=>app.listen(PORT,()=>console.log("BuyBuddy Logistics Agent on "+PORT))).catch(e=>{console.error(e);process.exit(1)});
