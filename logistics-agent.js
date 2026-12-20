// Logistics Agent uses BuyBuddy's existing operational tables.
// logistics_order_meta is the only additive table and stores logistics-only fields.
function registerLogisticsRoutes(app,pool){
 const route=fn=>(req,res,next)=>Promise.resolve(fn(req,res,next)).catch(next);
 app.get("/api/logistics/summary",route(async(_req,res)=>{
  const r=await pool.query(`SELECT COUNT(*)::int total_orders,
   COUNT(*) FILTER(WHERE s.status IN('NOT_DISPATCHED','PACKED'))::int awaiting_dispatch,
   COUNT(*) FILTER(WHERE s.status='IN_TRANSIT')::int in_transit,
   COUNT(*) FILTER(WHERE s.status='DELIVERED')::int delivered,
   COUNT(*) FILTER(WHERE m.delay_alert IS NOT NULL)::int delayed,
   COUNT(*) FILTER(WHERE m.return_requested_at IS NOT NULL AND m.inspection_status IS NULL)::int returns_pending,
   COUNT(*) FILTER(WHERE m.inspection_status='APPROVED')::int inspections_approved,
   COUNT(*) FILTER(WHERE m.refund_demo_status='DEMO_REFUND_RECORDED')::int refunded
   FROM orders o LEFT JOIN shipments s USING(order_id) LEFT JOIN logistics_order_meta m USING(order_id)`);
  res.json(r.rows[0]);
 }));
 app.get("/api/logistics/tracking/:trackingNumber",route(async(req,res)=>{
  const r=await pool.query(`SELECT o.order_id id,s.status,s.carrier,s.estimated_date,m.tracking_number,m.delay_alert
   FROM logistics_order_meta m JOIN orders o USING(order_id) LEFT JOIN shipments s USING(order_id)
   WHERE UPPER(m.tracking_number)=UPPER($1)`,[req.params.trackingNumber]);
  if(!r.rowCount)return res.status(404).json({error:"Tracking number not found."});
  res.json(r.rows[0]);
 }));
 app.post("/api/logistics/agent",route(async(req,res)=>{
  const msg=String(req.body.message||"").trim(),q=msg.toLowerCase();
  if(!msg)return res.status(400).json({error:"Enter a message."});
  if(/help|options|what can you do/.test(q))return res.json({reply:"I can show logistics metrics, check an order, track a shipment, explain the seven-day return window, and guide simulated packing, dispatch, delivery and inspection. Use an order ID such as ORD-00001."});
  if(/summary|dashboard|metrics|overview/.test(q)){
   const r=await pool.query("SELECT COUNT(*)::int total,COUNT(*) FILTER(WHERE s.status='IN_TRANSIT')::int in_transit,COUNT(*) FILTER(WHERE m.delay_alert IS NOT NULL)::int delayed FROM orders o LEFT JOIN shipments s USING(order_id) LEFT JOIN logistics_order_meta m USING(order_id)");
   const x=r.rows[0];return res.json({data:x,reply:`There are ${x.total} orders, ${x.in_transit} in transit and ${x.delayed} delayed.`});
  }
  if(/seven.?day|return polic|return window/.test(q))return res.json({reply:"Returns are accepted within seven days of a recorded delivery event. Inspection must be approved before a demo refund record is created. No payment provider is contacted."});
  const m=msg.match(/ORD-[A-Z0-9-]+/i);if(!m)return res.json({reply:"Please include the order ID, for example: status of order ORD-00001."});
  const id=m[0].toUpperCase();
  const r=await pool.query(`SELECT o.order_id id,o.status order_status,s.status,m.tracking_number,m.delay_alert,m.return_tag,m.inspection_status,m.refund_demo_status
   FROM orders o LEFT JOIN shipments s USING(order_id) LEFT JOIN logistics_order_meta m USING(order_id) WHERE o.order_id=$1`,[id]);
  if(!r.rowCount)return res.status(404).json({error:"Order not found."});
  const o=r.rows[0];return res.json({order:o,reply:`Order ${id}: order ${o.order_status}; shipment ${o.status||"not created"}; tracking ${o.tracking_number||"not generated"}.${o.delay_alert?" Delay: "+o.delay_alert:""}`});
 }));
}
module.exports={registerLogisticsRoutes};
