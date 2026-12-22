"""Employee-only simulated fulfillment, using the single operational ledger.

The existing shipment_events table is the source of truth. Sample map points
are projected from named demo events; no new snapshot tables or GPS claims.
"""
from contextlib import closing
from datetime import datetime, timezone
from uuid import uuid4

ROUTE = {
    "DEMO_PICKED_UP": ("Jodhpur", 26.2389, 73.0243, "Picked up · Demo fulfillment centre"),
    "DEMO_TRANSIT": ("Pali", 25.7711, 73.3234, "In transit · Demo checkpoint"),
    "DEMO_SORTING": ("Ajmer", 26.4499, 74.6399, "Arrived · Demo sorting hub"),
    "DEMO_OUT_FOR_DELIVERY": ("Jaipur", 26.9124, 75.7873, "Out for delivery · Demo hub"),
    "DEMO_DELIVERED": ("Jaipur", 26.9124, 75.7873, "Delivered · Demo completed"),
}

def eligible(db, order_id):
    """Reject uncertain money/fulfillment states; no Logistics money mutations."""
    row=db.execute("""SELECT o.status order_status,s.shipment_id,s.status,s.reason,c.checkout_id,c.amount
        FROM orders o JOIN shipments s USING(order_id) JOIN checkouts c USING(checkout_id)
        WHERE o.order_id=?""",(order_id,)).fetchone()
    if not row:
        raise ValueError("Shipment not found.")
    if row["order_status"]!="CONFIRMED" or row["reason"]=="MANUAL_REVIEW_PENDING":
        raise ValueError("The order requires specialist verification or warehouse approval.")
    payments=db.execute("SELECT status,amount,authorization,refund_eligibility FROM payments WHERE checkout_id=?",(row["checkout_id"],)).fetchall()
    if len(payments)!=1 or payments[0]["status"]!="CAPTURED" or payments[0]["amount"]!=row["amount"] or payments[0]["authorization"]!="VERIFIED" or payments[0]["refund_eligibility"]!="NOT_REQUESTED":
        raise ValueError("Payment evidence is not eligible for dispatch.")
    if db.execute("SELECT 1 FROM refunds r JOIN payments p USING(payment_id) WHERE p.checkout_id=?",(row["checkout_id"],)).fetchone():
        raise ValueError("Refund exists; Finance review required.")
    return row

class LogisticsWorkspace:
    def __init__(self, operational):
        self.operational=operational

    def summary(self):
        with closing(self.operational.connect(True)) as db:
            row=db.execute("""SELECT COUNT(*) total,
                SUM(CASE WHEN status IN ('NOT_DISPATCHED','BOOKED','PACKED') THEN 1 ELSE 0 END) awaiting_dispatch,
                SUM(CASE WHEN status='IN_TRANSIT' THEN 1 ELSE 0 END) in_transit,
                SUM(CASE WHEN status='DELIVERED' THEN 1 ELSE 0 END) delivered
                FROM shipments""").fetchone()
            return {k:int(row[k] or 0) for k in ("total","awaiting_dispatch","in_transit","delivered")} | {"mode":"demo","simulated":True}

    def orders(self,query=""):
        with closing(self.operational.connect(True)) as db:
            pattern="%"+query.strip()+"%"
            rows=db.execute("""SELECT o.order_id,o.status order_status,s.shipment_id,s.carrier,s.status shipment_status,s.reason,
                s.estimated_date,c.amount,c.created_at,COALESCE(d.city,'Demo destination') destination_city
                FROM shipments s JOIN orders o USING(order_id) JOIN checkouts c USING(checkout_id)
                LEFT JOIN checkout_destinations d USING(checkout_id)
                WHERE o.order_id LIKE ? OR s.shipment_id LIKE ? OR COALESCE(d.city,'') LIKE ?
                ORDER BY CASE WHEN s.status='NOT_DISPATCHED' THEN 0 WHEN s.status='PACKED' THEN 1 WHEN s.status='IN_TRANSIT' THEN 2 ELSE 3 END,c.created_at DESC,o.order_id DESC LIMIT 100""",(pattern,pattern,pattern)).fetchall()
            return {"orders":[dict(r) for r in rows],"mode":"demo","simulated":True}

    def _change(self,order_id,action):
        with closing(self.operational.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row=eligible(db,order_id)
            old=row["status"]
            allowed,new,events=(("NOT_DISPATCHED","BOOKED","PACKED"),"IN_TRANSIT",tuple(ROUTE)[:4]) if action=="dispatch" else (("IN_TRANSIT",),"DELIVERED",("DEMO_DELIVERED",))
            if old not in allowed:
                raise ValueError("Shipment status does not allow this demo action.")
            sid=row["shipment_id"]
            changed=db.execute("UPDATE shipments SET status=?,carrier=? WHERE shipment_id=? AND status=?",(new,"BuyBuddy Demo Logistics",sid,old))
            if changed.rowcount!=1:
                raise ValueError("Shipment changed; refresh before retrying.")
            now=datetime.now(timezone.utc).isoformat()
            # One transaction updates both authoritative status and timeline.
            db.execute("INSERT INTO shipment_events VALUES (?,?,?,?)",("DEMO-"+uuid4().hex,sid,new,now))
            for index,event in enumerate(events):
                db.execute("INSERT INTO shipment_events VALUES (?,?,?,?)",(f"ROUTE-{now}-{index}-{uuid4().hex}",sid,event,now))
            return {"order_id":order_id,"shipment_id":sid,"status":new,"mode":"demo","simulated":True}

    def dispatch(self,order_id):
        return self._change(order_id,"dispatch")

    def deliver(self,shipment_id):
        with closing(self.operational.connect(True)) as db:
            row=db.execute("SELECT order_id FROM shipments WHERE shipment_id=?",(shipment_id,)).fetchone()
            if not row: raise ValueError("Shipment not found.")
        return self._change(row["order_id"],"deliver")

    def track(self,ref):
        with closing(self.operational.connect(True)) as db:
            row=db.execute("""SELECT s.shipment_id,s.order_id,s.carrier,s.status,s.estimated_date,d.city destination_city
                FROM shipments s JOIN orders o USING(order_id) LEFT JOIN checkout_destinations d USING(checkout_id)
                WHERE s.shipment_id=? OR s.order_id=? LIMIT 1""",(ref,ref)).fetchone()
            if not row:return None
            records=db.execute("SELECT event_id,status,event_at FROM shipment_events WHERE shipment_id=? ORDER BY event_at,event_id",(row["shipment_id"],)).fetchall()
            events=[]
            for r in records:
                if r["status"] not in ROUTE:continue
                city,lat,lon,label=ROUTE[r["status"]]
                events.append({"status":label,"location":city,"latitude":lat,"longitude":lon,"event_at":r["event_at"]})
            return {"shipment":dict(row),"events":events,"history":[dict(r) for r in records if r["status"] not in ROUTE],"mode":"demo","simulated":True,
                    "notice":"Sample route points are illustrative and may not match the destination. Events are synthetic; no courier booking or live GPS."}

def register(app,workspace,protect,durable_write):
    import asyncio
    from fastapi import Header, Query, HTTPException
    from fastapi.responses import FileResponse
    from pathlib import Path
    root=Path(__file__).resolve().parent.parent
    @app.get("/logistics")
    def page():
        return FileResponse(root/"static/logistics.html")
    @app.get("/api/logistics/summary")
    def summary(x_review_token:str|None=Header(default=None)):
        protect(x_review_token)
        return workspace.summary()
    @app.get("/api/logistics/orders")
    def orders(q:str=Query(default="",max_length=40),x_review_token:str|None=Header(default=None)):
        protect(x_review_token)
        return workspace.orders(q)
    @app.get("/api/logistics/track/{ref}")
    def track(ref:str,x_review_token:str|None=Header(default=None)):
        protect(x_review_token)
        result=workspace.track(ref)
        if result is None:raise HTTPException(404,"Shipment not found.")
        return result
    async def update(fn,ref):
        try:return await durable_write(lambda: asyncio.to_thread(fn,ref))
        except ValueError as exc:raise HTTPException(409,str(exc)) from None
    @app.post("/api/logistics/orders/{order_id}/dispatch-demo")
    async def dispatch(order_id:str,x_review_token:str|None=Header(default=None)):
        protect(x_review_token)
        return await update(workspace.dispatch,order_id)
    @app.post("/api/logistics/shipments/{shipment_id}/deliver-demo")
    async def deliver(shipment_id:str,x_review_token:str|None=Header(default=None)):
        protect(x_review_token)
        return await update(workspace.deliver,shipment_id)
