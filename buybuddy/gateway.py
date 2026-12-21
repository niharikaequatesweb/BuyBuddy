"""Fictional payment gateway with signed quotes and durable idempotency.

The gateway captures no real money and never accepts banking details. Its own
ledger is the source of truth. The storefront projection is deliberately stale
only when the customer explicitly chooses the payment synchronization demo.
"""
from contextlib import closing
from datetime import datetime, timezone
import base64
import hashlib
import hmac
import json
import time
import uuid

from .destinations import CITY_TIERS

SCENARIOS={"normal":"existing_order","payment_issue":"payment_order_mismatch",
           "refund_issue":"refund_pending","delivery_issue":"paid_order_unshipped",
           "technical_issue":"checkout_502"}
METHODS={"upi","card","netbanking"}

class MockGateway:
    def __init__(self,op,key):
        self.op,self.key=op,key

    def _sign(self,payload):
        raw=base64.urlsafe_b64encode(json.dumps(payload,separators=(",",":")).encode()).decode().rstrip("=")
        return raw+"."+hmac.new(self.key,("buybuddy-mock-payment-v1:"+raw).encode(),hashlib.sha256).hexdigest()

    def _decode(self,token,owner):
        try:
            raw,sig=token.split(".")
            expected=hmac.new(self.key,("buybuddy-mock-payment-v1:"+raw).encode(),hashlib.sha256).hexdigest()
            if not hmac.compare_digest(expected,sig):raise ValueError
            d=json.loads(base64.urlsafe_b64decode(raw+"="*(-len(raw)%4)))
            if d["owner"]!=owner or type(d["expires"]) is not int or d["expires"]<time.time():raise ValueError
            return d
        except Exception:
            raise ValueError("This demo payment session is invalid or expired. Start a new checkout.") from None

    def _lines(self,db,items):
        qty={}
        if not 1<=len(items)<=10:raise ValueError("Choose one to ten demo products.")
        for item in items:
            key,q=item["product_id"],item["quantity"]
            if type(q) is not int or not 1<=q<=10:raise ValueError("Invalid quantity.")
            qty[key]=qty.get(key,0)+q
        lines=[]
        for key,q in sorted(qty.items()):
            row=db.execute("SELECT p.product_id,p.name,p.price,i.available FROM products p JOIN inventory i USING(product_id) WHERE p.product_id=?",(key,)).fetchone()
            if not row or q>min(10,row["available"]):raise ValueError("Product or quantity is no longer available.")
            lines.append((key,q,row["price"]))
        return lines

    def quote(self,owner,items,city,outcome):
        if city not in CITY_TIERS or outcome not in SCENARIOS:raise ValueError("Choose a supported destination and demo scenario.")
        with closing(self.op.connect(True)) as db:
            lines=self._lines(db,items)
        total=sum(q*p for _,q,p in lines)
        intent=uuid.uuid4().hex
        payload={"intent":intent,"owner":owner,"items":items,"city":city,"outcome":outcome,"amount":total,"expires":int(time.time())+900}
        return {"payment_token":self._sign(payload),"amount":total,"currency":"INR","city":city,"tier":CITY_TIERS[city],"synthetic":True}

    def confirm(self,owner,token,method):
        if method not in METHODS:raise ValueError("Choose a supported simulated payment method.")
        d=self._decode(token,owner)
        with closing(self.op.connect()) as db,db:
            db.execute("BEGIN IMMEDIATE")
            prior=db.execute("SELECT g.*,o.order_id,c.customer_id FROM gateway_transactions g JOIN checkouts c USING(checkout_id) LEFT JOIN orders o USING(checkout_id) WHERE intent_id=?",(d["intent"],)).fetchone()
            if prior:
                if prior["customer_id"]!=owner:raise ValueError("This payment is not available in your account.")
                return self._result(prior,True)
            if db.execute("SELECT COUNT(*) FROM checkouts WHERE source='store'").fetchone()[0]>=1000:raise ValueError("Demo order limit reached.")
            lines=self._lines(db,d["items"])
            if sum(q*p for _,q,p in lines)!=d["amount"]:raise ValueError("The cart price changed. Start checkout again.")
            checkout_id="CHK-"+uuid.uuid4().hex[:12].upper()
            issue=SCENARIOS[d["outcome"]]
            from .operational import STORE_SCENARIOS
            # Simulate a successful gateway charge and independently write the
            # merchant's local records. A selected failure causes a deliberately
            # incorrect commerce payment projection, not a second capture.
            self.op.insert_checkout(db,checkout_id,owner,lines,issue,"store",checkout_id,STORE_SCENARIOS[issue],city=d["city"])
            status="NOT_CHARGED" if issue=="checkout_502" else "CAPTURED"
            gid="GW-"+uuid.uuid4().hex[:12].upper()
            now=datetime.now(timezone.utc).isoformat()
            db.execute("INSERT INTO gateway_transactions VALUES (?,?,?,?,?,?,?)",(gid,d["intent"],checkout_id,method,d["amount"],status,now))
            if issue=="payment_order_mismatch":
                db.execute("UPDATE payments SET status='FAILED' WHERE checkout_id=?",(checkout_id,))
                db.execute("UPDATE checkouts SET reconciliation='GATEWAY_CHECK_REQUIRED' WHERE checkout_id=?",(checkout_id,))
                db.execute("UPDATE webhook_events SET status='FAILED_SYNC' WHERE checkout_id=? AND event_type='ORDER_CREATE'",(checkout_id,))
            row=db.execute("SELECT g.*,o.order_id FROM gateway_transactions g LEFT JOIN orders o USING(checkout_id) WHERE intent_id=?",(d["intent"],)).fetchone()
            return self._result(row,False)

    @staticmethod
    def _result(row,again):
        return {"checkout_id":row["checkout_id"],"gateway_reference":row["gateway_id"],
                "gateway_status":row["status"],"method":row["method"],"amount":row["amount"],
                "order_id":row["order_id"],"currency":"INR","synthetic":True,"already_completed":again}
