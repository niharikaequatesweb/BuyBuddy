"""Signed, limited synthetic guest sessions, separate from employee credentials."""
import hashlib
import json
from contextlib import closing
import hmac
import re
import secrets
import time
from collections import deque
from fastapi import HTTPException, Request

COOKIE = "buybuddy_guest"
TTL = 7 * 86400
SAMPLE_CASES = ("BB-1001","BB-1002","BB-1003","BB-2001","BB-3001","BB-4001","BB-5001","BB-6001","BB-7001","BB-7002","BB-8007")
REFS = re.compile(r"\b(?:CHK|ORD|SUP)-[A-Z0-9]{5,12}\b|\bBB-\d{4}\b", re.I)

class GuestSessions:
    def __init__(self, key):
        self.key = key.encode() if key else secrets.token_bytes(32)
        self.events = deque()
        self.auth_events=deque()
    def sign(self, identity, expires):
        body=f"{identity}.{expires}"
        sig=hmac.new(self.key,b"buybuddy-guest-v1:"+body.encode(),hashlib.sha256).hexdigest()
        return f"{body}.{sig}"
    def read(self, request:Request):
        token=request.cookies.get(COOKIE,"")
        match=re.fullmatch(r"([GA]-[a-f0-9]{24})\.(\d{10})\.([a-f0-9]{64})",token)
        if not match:return None
        identity,expiry,_=match.groups()
        if int(expiry)<time.time() or not hmac.compare_digest(token,self.sign(identity,expiry)):return None
        return identity
    def issue(self,request,response,secure,identity=None):
        identity=identity or self.read(request) or "G-"+secrets.token_hex(12)
        response.set_cookie(COOKIE,self.sign(identity,int(time.time())+TTL),max_age=TTL,
                            httponly=True,secure=secure,samesite="strict",path="/api/customer")
        return identity
    def require(self,request):
        identity=self.read(request)
        if not identity:raise HTTPException(401,"Start or renew your demo guest session.")
        return identity
    def auth_attempt(self, username):
        now=time.monotonic()
        while self.auth_events and self.auth_events[0][0]<now-60:self.auth_events.popleft()
        if len(self.auth_events)>=30 or sum(u==username for _,u in self.auth_events)>=5:
            raise HTTPException(429,"Too many sign-in attempts. Please wait a minute.")
        self.auth_events.append((now,username))
    def consume(self,identity,snapshots=None):
        # Bounded, single-process global and per-guest limits; do not trust forwarded IP.
        now=time.monotonic()
        while self.events and self.events[0][0]<now-3600:self.events.popleft()
        if len(self.events)>=24 or sum(i==identity for _,i in self.events)>=6:
            raise HTTPException(429,"Demo support limit reached; please try again later.")
        self.ensure_capacity(snapshots)
        self.events.append((now,identity))
    def ensure_capacity(self,snapshots):
        if snapshots and not snapshots.can_accept_guest_write():
            raise HTTPException(429,"The free demo storage budget is nearly full. Please contact the demo owner.")

class CustomerAccounts:
    """Demo-only accounts; no email, personal data or real payment credentials."""
    def __init__(self, operational, pepper=""):
        self.db=operational
        self.pepper=pepper.encode()
    def password_hash(self,password,salt):
        secret=hmac.new(self.pepper,password.encode(),hashlib.sha256).digest() if self.pepper else password.encode()
        return hashlib.pbkdf2_hmac("sha256",secret,bytes.fromhex(salt),310000).hex()
    def profile(self,identity):
        if not identity or not identity.startswith("A-"):return {"role":"guest","synthetic":True}
        with closing(self.db.connect(True)) as db:
            row=db.execute("SELECT username FROM customer_accounts WHERE customer_id=?",(identity,)).fetchone()
        return {"role":"customer","username":row[0],"synthetic":True} if row else {"role":"guest","synthetic":True}
    def register(self,username,password,guest):
        identity="A-"+secrets.token_hex(12)
        salt=secrets.token_hex(16) if password else ""
        digest=self.password_hash(password,salt) if password else ""
        with closing(self.db.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM customer_accounts WHERE username=?",(username,)).fetchone():
                raise HTTPException(409,"That demo username is unavailable.")
            if db.execute("SELECT COUNT(*) FROM customer_accounts").fetchone()[0]>=100:
                raise HTTPException(429,"Demo account limit reached.")
            db.execute("INSERT INTO customers VALUES (?,?,?)",(identity,"Demo account","ACTIVE"))
            db.execute("INSERT INTO customer_accounts VALUES (?,?,?,?)",(username,identity,salt,digest))
            if guest and guest.startswith("G-"):
                db.execute("UPDATE checkouts SET customer_id=? WHERE customer_id=? AND source='store'",(identity,guest))
                for row in db.execute("SELECT id,payload FROM investigations").fetchall():
                    payload=json.loads(row["payload"])
                    if payload.get("customer_session")==guest:
                        payload["customer_session"]=identity
                        db.execute("UPDATE investigations SET payload=? WHERE id=?",(json.dumps(payload),row["id"]))
        return identity
    def exists(self,username):
        with closing(self.db.connect(True)) as db:
            return bool(db.execute("SELECT 1 FROM customer_accounts WHERE username=?",(username,)).fetchone())
    def authenticate(self,username,password):
        with closing(self.db.connect(True)) as db:
            row=db.execute("SELECT * FROM customer_accounts WHERE username=?",(username,)).fetchone()
        if row and not row["password_hash"]:
            if password:raise HTTPException(401,"This demo username has no password. Leave the optional password blank.")
            return row["customer_id"]
        if row and not password:
            raise HTTPException(401,"This demo account is password protected. Enter its password.")
        actual=self.password_hash(password,row["salt"] if row else "0"*32)
        if not hmac.compare_digest(actual,row["password_hash"] if row else "0"*64) or not row:
            raise HTTPException(401,"Invalid demo username or password.")
        return row["customer_id"]


def safe_result(result):
    reply=result.get("reply","")
    if result.get("path")=="retrieval_error":
        reply="I couldn't confirm the details right now. A specialist should review this case. No payment or refund has been performed."
    fields={k:result[k] for k in ("kind","ticket_id","case_id","human_required","feedback_recorded","followup","synthetic") if k in result}
    if result.get("kind")=="case" and result.get("path")!="retrieval_error":
        issue=result.get("metrics",{}).get("issue")
        customer_copy={
            "payment_order_mismatch":"Your payment was received, but the order wasn't created. We've confirmed the mismatch. Please don't pay again; our support team can help reconcile it.",
            "existing_order":"Your payment is confirmed and the order is present. You don't need to place it again. Check your purchase card for the latest shipment status.",
            "refund_pending":"Your refund has been initiated, but the money has not yet been confirmed as credited. You don't need to request another refund.",
            "delivery_delay":"Your parcel is still in transit and past its estimated date. A delivery specialist can investigate with the carrier.",
            "paid_order_unshipped":"Your payment and order are confirmed, but the parcel hasn't been dispatched. A delivery specialist must review it. Please don't pay again.",
            "duplicate_charge":"Two captured payments were found. A specialist needs to check refund eligibility. No refund has been issued.",
            "failed_payment":"The payment failed, and no captured charge or order was found. Check your payment status before trying again.",
            "payment_dispute":"The payment needs a specialist's review. No refund or dispute outcome is confirmed. Never share card details or codes.",
            "checkout_502":"The checkout service failed before an order was created. A specialist can investigate. Please check the payment status before retrying."
        }
        if not result.get("reported_charge_count") and not result.get("corrective_action") and not result.get("action_blocked"):
            reply=customer_copy.get(issue,"I've checked the available purchase records. A support specialist can help with the next step if the issue continues.")
    if result.get("customer_feedback"):fields["feedback_recorded"]=True
    if result.get("corrective_action"):
        r=result["corrective_action"]
        fields["corrective_action"]={"status":"completed","type":r["action_type"],**{k:r[k] for k in ("order_id","reference","amount","estimated_date","retry_ready") if k in r}}
    if "retry_ready" in result:fields["retry_ready"]=result["retry_ready"]
    fields["reply"]=reply
    if "backup" in result:
        fields["saved"]=result["backup"]["state"]=="verified"
        if not fields["saved"]:fields["save_warning"]="Saved locally; cloud backup is pending. Please don't repeat the operation."
    return fields
