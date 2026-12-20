"""Signed, limited synthetic guest sessions, separate from employee credentials."""
import hashlib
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
    def sign(self, identity, expires):
        body=f"{identity}.{expires}"
        sig=hmac.new(self.key,b"buybuddy-guest-v1:"+body.encode(),hashlib.sha256).hexdigest()
        return f"{body}.{sig}"
    def read(self, request:Request):
        token=request.cookies.get(COOKIE,"")
        match=re.fullmatch(r"(G-[a-f0-9]{24})\.(\d{10})\.([a-f0-9]{64})",token)
        if not match:return None
        identity,expiry,_=match.groups()
        if int(expiry)<time.time() or not hmac.compare_digest(token,self.sign(identity,expiry)):return None
        return identity
    def issue(self,request,response,secure):
        identity=self.read(request) or "G-"+secrets.token_hex(12)
        response.set_cookie(COOKIE,self.sign(identity,int(time.time())+TTL),max_age=TTL,
                            httponly=True,secure=secure,samesite="strict",path="/api/customer")
        return identity
    def require(self,request):
        identity=self.read(request)
        if not identity:raise HTTPException(401,"Start or renew your demo guest session.")
        return identity
    def consume(self,identity,snapshots=None):
        # Bounded, single-process global and per-guest limits; do not trust forwarded IP.
        now=time.monotonic()
        while self.events and self.events[0][0]<now-3600:self.events.popleft()
        if len(self.events)>=16 or sum(i==identity for _,i in self.events)>=6:
            raise HTTPException(429,"Demo support limit reached; please try again later.")
        self.ensure_capacity(snapshots)
        self.events.append((now,identity))
    def ensure_capacity(self,snapshots):
        if snapshots and snapshots.status()["snapshots"]>=35:
            raise HTTPException(429,"The free demo storage budget is nearly full. Please contact the demo owner.")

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
        if not result.get("reported_charge_count"):
            reply=customer_copy.get(issue,"I've checked the available purchase records. A support specialist can help with the next step if the issue continues.")
    if result.get("customer_feedback"):fields["feedback_recorded"]=True
    fields["reply"]=reply
    if "backup" in result:
        fields["saved"]=result["backup"]["state"]=="verified"
        if not fields["saved"]:fields["save_warning"]="Saved locally; cloud backup is pending. Please don't repeat the operation."
    return fields
