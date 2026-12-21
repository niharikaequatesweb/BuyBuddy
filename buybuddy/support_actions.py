"""Fixed transactional corrective tools for owned, explicitly simulated purchases.

No model-produced SQL, gateway calls, real money, real carrier operations or
authority from customer text. Each action checks an independently seeded mock
authorization event and current records inside a serialized transaction.
"""
from contextlib import closing
from .destinations import destination, eta_for_checkout
from datetime import datetime, timezone, date, timedelta

ACTION_INFO={
    "restore_paid_order":("technical","Recreate missing order; independently verify order, items and payment",
        "Restored the missing synthetic order from exactly one verified captured payment; matched original line items and confirmed no new charge."),
    "reconcile_refund":("finance","Reconcile confirmed mock gateway settlement and verify the refund ledger",
        "Matched one initiated refund to its verified captured payment and confirmed synthetic gateway settlement; reconciled the refund ledger without issuing a second refund."),
    "release_dispatch":("logistics","Release authorized dispatch hold and verify carrier booking and tracking",
        "Verified captured payment, confirmed order, matching line items, stock and explicit synthetic warehouse release approval; dispatched in the demo and recorded tracking without claiming delivery."),
    "repair_checkout":("technical","Refresh authorized mock promo cache and verify checkout health",
        "Verified the checkout service error and stale promo cache with no order or payment; refreshed the authorized synthetic cache and verified the service response before offering an explicit retry."),
}
ISSUE_ACTION={"payment_order_mismatch":"restore_paid_order","refund_pending":"reconcile_refund",
              "paid_order_unshipped":"release_dispatch","checkout_502":"repair_checkout"}
AUTH={"reconcile_refund":("REFUND_SETTLEMENT","CONFIRMED"),"release_dispatch":("WAREHOUSE_RELEASE","APPROVED"),
      "repair_checkout":("PROMO_CACHE_REFRESH","APPROVED")}
TEMPLATES={"reconcile_refund":"BB-4001","release_dispatch":"BB-7002","repair_checkout":"BB-8007"}


def action_reply(r):
    kind=r["action_type"]
    if kind=="restore_paid_order":
        return f"I verified the captured payment against the records, corrected the payment status and restored your missing demo order {r['order_id']} using the payment already captured. No new charge was made. Your order is confirmed and ready for dispatch processing."
    if kind=="reconcile_refund":
        return f"I found the confirmed settlement in the simulated payment gateway and updated your refund record. Your demo refund of ₹{r['amount']:,} is now completed (reference {r['reference']}). I didn't request a second refund."
    if kind=="release_dispatch":
        city=f" to {r['destination_city']}" if r.get("destination_city") else ""
        return f"I checked the payment, stock and warehouse release approval. The warehouse review had held up your parcel. I released the dispatch hold; your demo order is now in transit{city} with tracking reference {r['reference']}. The current estimated delivery date is {r['estimated_date']}. This isn't a confirmation of delivery."
    if kind=="repair_checkout":
        if r.get("order_id"):
            return f"The demo checkout was repaired and your retry created order {r['order_id']}. There is one simulated payment for it."
        return "I found a stale promotion cache causing the checkout error. I refreshed the simulated service and verified a successful response. No payment was taken and no order exists yet. You can now retry the same demo checkout."
    raise ValueError("Unsupported corrective action")


class SupportActions:
    def __init__(self, operational):
        self.op=operational

    def _state(self,db,ref,kind):
        c=db.execute("SELECT c.*,s.template_id FROM checkouts c JOIN support_tickets s USING(checkout_id) WHERE c.checkout_id=? AND c.source='store'",(ref,)).fetchone()
        if not c or c["template_id"]!=TEMPLATES[kind]:return None
        token=AUTH[kind]
        if not db.execute("SELECT 1 FROM webhook_events WHERE checkout_id=? AND event_type=? AND status=?",(ref,*token)).fetchone():return None
        p=self.op._rows(db,'SELECT * FROM payments WHERE checkout_id=?',ref)
        items=self.op._rows(db,'SELECT product_id,quantity,unit_price FROM checkout_items WHERE checkout_id=? ORDER BY product_id',ref)
        if not items or sum(x["quantity"]*x["unit_price"] for x in items)!=c["amount"]:return None
        orders=self.op._rows(db,'SELECT * FROM orders WHERE checkout_id=?',ref)
        order=orders[0] if len(orders)==1 else None
        order_items=self.op._rows(db,'SELECT product_id,quantity,unit_price FROM order_items WHERE order_id=? ORDER BY product_id',order["order_id"]) if order else []
        refunds=self.op._rows(db,'SELECT r.* FROM refunds r JOIN payments p USING(payment_id) WHERE p.checkout_id=?',ref)
        shipments=self.op._rows(db,'SELECT * FROM shipments WHERE order_id=?',order["order_id"]) if order else []
        logs=self.op._rows(db,'SELECT * FROM technical_logs WHERE checkout_id=?',ref)
        gateway=db.execute("SELECT status,amount FROM gateway_transactions WHERE checkout_id=?",(ref,)).fetchone()
        if gateway and gateway["amount"]!=c["amount"]:return None
        if gateway and gateway["status"] != ("NOT_CHARGED" if kind=="repair_checkout" and c["reconciliation"]!="RETRIED" else "CAPTURED"):return None
        paid=(len(p)==1 and p[0]["status"]=="CAPTURED" and p[0]["authorization"]=="VERIFIED" and p[0]["amount"]==c["amount"] and p[0]["refund_eligibility"]=="NOT_REQUESTED")
        confirmed=bool(order and order["status"]=="CONFIRMED" and items==order_items)
        return c,p,items,order,refunds,shipments,logs,paid,confirmed

    def _stock_ok(self,db,items):
        return all((r:=db.execute("SELECT available FROM inventory WHERE product_id=?",(x["product_id"],)).fetchone()) and r["available"]>=x["quantity"] for x in items)

    def execute(self,ref,customer_id,tid,issue):
        kind=ISSUE_ACTION.get(issue)
        if kind=="restore_paid_order":
            r=self.op.restore_paid_order(ref,customer_id,tid)
            return self.op.repair_receipt(ref,tid) if r and r["ticket_id"]==tid else None
        if kind not in AUTH:return None
        with closing(self.op.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM support_action_receipts WHERE checkout_id=?",(ref,)).fetchone():return None
            state=self._state(db,ref,kind)
            if not state:return None
            c,p,items,order,refunds,shipments,logs,paid,confirmed=state
            if c["customer_id"]!=customer_id:return None
            now=datetime.now(timezone.utc).isoformat()
            if kind=="reconcile_refund":
                if not (paid and confirmed and len(refunds)==1 and refunds[0]["payment_id"]==p[0]["payment_id"] and refunds[0]["amount"]==c["amount"] and refunds[0]["status"]=="INITIATED" and refunds[0]["settlement"]=="PENDING"):return None
                target=refunds[0]["refund_id"]
                db.execute("UPDATE refunds SET status='COMPLETED',settlement='CREDITED' WHERE refund_id=?",(target,))
            elif kind=="release_dispatch":
                if not (paid and confirmed and not refunds and len(shipments)==1 and shipments[0]["status"]=="NOT_DISPATCHED" and shipments[0]["reason"]=="MANUAL_REVIEW_PENDING" and self._stock_ok(db,items)):return None
                target=shipments[0]["shipment_id"]
                eta=eta_for_checkout(db,ref)
                db.execute("UPDATE shipments SET status='IN_TRANSIT',reason='RELEASED',estimated_date=? WHERE shipment_id=?",(eta,target))
                db.execute("INSERT INTO shipment_events VALUES (?,?,?,?)",(target+"-release",target,"IN_TRANSIT",now))
            else:
                if p or order or refunds or shipments or len(logs)!=1:return None
                log=logs[0]
                if not (log["service"]=="promo" and log["endpoint"]=="/api/v2/promo/validate" and log["http_status"]==502 and log["cache_stale"]==1):return None
                target=log["log_id"]
                db.execute("UPDATE technical_logs SET http_status=200,cache_stale=0 WHERE log_id=?",(target,))
                db.execute("UPDATE checkouts SET reconciliation='READY_TO_RETRY' WHERE checkout_id=?",(ref,))
            db.execute("INSERT INTO support_action_receipts VALUES (?,?,?,?,?)",(ref,tid,kind,target,now))
        return self.receipt(ref,tid)

    def receipt(self,ref,tid=None):
        legacy=self.op.repair_receipt(ref,tid)
        if legacy:return legacy
        with closing(self.op.connect(True)) as db:
            record=self.op._resolve(db,ref)
            if not record:return None
            ref=record["checkout_id"]
            row=db.execute("SELECT * FROM support_action_receipts WHERE checkout_id=?",(ref,)).fetchone()
            if not row or (tid and row["ticket_id"]!=tid):return None
            r=dict(row);kind=r["action_type"]
            if kind not in AUTH:return None
            state=self._state(db,ref,kind)
            if not state:return None
            c,p,items,order,refunds,shipments,logs,paid,confirmed=state
            r["amount"]=c["amount"];r["order_id"]=order["order_id"] if order else None
            if kind=="reconcile_refund":
                if not (paid and confirmed and len(refunds)==1 and refunds[0]["refund_id"]==r["reference"] and refunds[0]["payment_id"]==p[0]["payment_id"] and refunds[0]["amount"]==c["amount"] and refunds[0]["status"]=="COMPLETED" and refunds[0]["settlement"]=="CREDITED"):return None
            elif kind=="release_dispatch":
                if not (paid and confirmed and not refunds and len(shipments)==1 and shipments[0]["shipment_id"]==r["reference"] and shipments[0]["status"]=="IN_TRANSIT" and shipments[0]["reason"]=="RELEASED" and db.execute("SELECT 1 FROM shipment_events WHERE event_id=? AND status='IN_TRANSIT'",(r["reference"]+"-release",)).fetchone()):return None
                r["estimated_date"]=shipments[0]["estimated_date"]
                r["destination_city"]=destination(db,ref).get("city")
            else:
                if not (len(logs)==1 and logs[0]["log_id"]==r["reference"] and logs[0]["service"]=="promo" and logs[0]["endpoint"]=="/api/v2/promo/validate" and logs[0]["http_status"]==200 and logs[0]["cache_stale"]==0 and not refunds):return None
                if c["reconciliation"]=="READY_TO_RETRY" and not p and not order and not shipments:r["retry_ready"]=True
                elif c["reconciliation"]=="RETRIED" and paid and confirmed and len(shipments)==1:r["retry_ready"]=False
                else:return None
            return r

    def retry_checkout(self,ref,customer_id):
        """Explicit user-confirmed, idempotent demo checkout after technical repair."""
        with closing(self.op.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            receipt=db.execute("SELECT * FROM support_action_receipts WHERE checkout_id=? AND action_type='repair_checkout'",(ref,)).fetchone()
            state=self._state(db,ref,"repair_checkout")
            if not receipt or not state:raise ValueError("This demo checkout is not ready to retry.")
            c,p,items,order,refunds,shipments,logs,paid,confirmed=state
            if c["customer_id"]!=customer_id:raise ValueError("This demo checkout is not available.")
            if not (len(logs)==1 and logs[0]["log_id"]==receipt["reference"] and logs[0]["service"]=="promo" and logs[0]["endpoint"]=="/api/v2/promo/validate" and logs[0]["http_status"]==200 and logs[0]["cache_stale"]==0 and not refunds):raise ValueError("Checkout health could not be verified.")
            if c["reconciliation"]=="RETRIED" and paid and confirmed and len(shipments)==1:
                return {"checkout_id":ref,"order_id":order["order_id"],"amount":c["amount"],"synthetic":True,"already_completed":True}
            if c["reconciliation"]!="READY_TO_RETRY" or p or order or shipments or not self._stock_ok(db,items):raise ValueError("Checkout is not safe to retry. Contact support.")
            order_id="ORD-"+ref[4:];shipment_id="SHP-"+ref[4:]
            now=datetime.now(timezone.utc).isoformat()
            db.execute("INSERT INTO orders VALUES (?,?,?,?)",(order_id,ref,"CONFIRMED",now))
            db.execute("INSERT INTO order_items SELECT ?,product_id,quantity,unit_price FROM checkout_items WHERE checkout_id=?",(order_id,ref))
            db.execute("INSERT INTO payments VALUES (?,?,?,?,?,?,?)",("PAY-"+ref[4:]+"-1",ref,c["amount"],"CAPTURED","VERIFIED","NOT_REQUESTED",now))
            db.execute("INSERT INTO shipments VALUES (?,?,?,?,?,?)",(shipment_id,order_id,"Demo carrier","NOT_DISPATCHED",eta_for_checkout(db,ref),"NONE"))
            db.execute("INSERT INTO shipment_events VALUES (?,?,?,?)",(shipment_id+"-0",shipment_id,"BOOKED",now))
            db.execute("UPDATE gateway_transactions SET status='CAPTURED' WHERE checkout_id=? AND status='NOT_CHARGED'",(ref,))
            db.execute("UPDATE checkouts SET reconciliation='RETRIED' WHERE checkout_id=?",(ref,))
            return {"checkout_id":ref,"order_id":order_id,"amount":c["amount"],"synthetic":True,"already_completed":False}
