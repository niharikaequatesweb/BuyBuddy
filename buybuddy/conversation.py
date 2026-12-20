"""Context-sensitive customer conversation with bounded, factual messages.

Common follow-ups are read-only: do not create redundant investigations or
send raw customer text to the external model. Fresh issues still use Engine's
Meko search and bounded LLM decision on a miss.
"""
import re
from .support_actions import action_reply

HUMAN=re.compile(r"\b(human|real (?:person|agent)|representative|speak to|talk to|not helpful|not satisfied|still (?:wrong|unresolved)|unhelpful|escalat\w*|agent please)\b",re.I)
DECLINE=re.compile(r"\b(don.t (?:fix|restore|retry|refund|dispatch|do|change)|do not (?:fix|restore|retry|refund|dispatch|do|change)|stop|cancel this request|just checking)\b",re.I)
THANKS=re.compile(r"^(?:thanks(?: a lot)?|thank you|great|perfect|awesome|okay|ok|got it|thanks,? that works|that works)[.! ]*$",re.I)
GREETING=re.compile(r"^(?:hi|hey|hello|good (?:morning|afternoon|evening))[.! ]*$",re.I)

def topic(message):
    q=message.lower()
    if re.search(r"refund|money back|credited|reimburs|return my money|paisa|paise|wapas",q):return "refund"
    if re.search(r"delivery|parcel|track|dispatch|shipp|where.*order|arriv|late|courier|kab aayega|nahi aaya|nahi mila",q):return "delivery"
    if re.search(r"checkout|coupon|promo|502|error|crash|page.*work|can.t (?:buy|place|check out)|not working|technical|nahi chal|fail ho",q):return "technical"
    if re.search(r"paid|payment|deduct|charg|debit|order.*(?:missing|not created)|no order|didn.t get.*order",q):return "payment"
    return "general"

def opening(message):
    if GREETING.fullmatch(message.strip()):return "Hi! I can help with payments, refunds, deliveries or checkout problems. What happened?"
    if THANKS.fullmatch(message.strip()):return "You're welcome! If something else comes up, just tell me."
    return "I can help. Which purchase is this about? Select a purchase so I can check its actual status, or create a demo issue from your shopping bag."

def followup(message,record,previous,receipt):
    """Return only messages supportable by current scoped records, or None for a new investigation."""
    q=message.strip()
    if HUMAN.search(q):return None # handled durably by the caller
    if GREETING.fullmatch(q):return "Hi again! I have the selected purchase in view. What would you like me to check?"
    if THANKS.fullmatch(q):return "You're welcome! If anything changes, you can come back to this purchase."
    if DECLINE.search(q):return "Of course. I won't take a corrective action on this request. You can ask me to check its status or contact a specialist."
    intent=topic(q)
    if receipt:
        if intent=="refund" and receipt["action_type"]!="reconcile_refund":
            return refund_status(record)
        if intent=="delivery" and receipt["action_type"]!="release_dispatch":
            return delivery_status(record)
        # Answer the new question from the verified state instead of replaying
        # the original investigation. Keep the actual receipt as the source.
        if receipt["action_type"]=="reconcile_refund":
            return refund_status(record)+" There is no need to submit another refund request."
        if receipt["action_type"]=="release_dispatch":
            return delivery_status(record)+f" Your tracking reference is {receipt['reference']}."
        if receipt["action_type"]=="repair_checkout" and receipt.get("retry_ready"):
            return "Yes — the checkout service is healthy now. You can retry the same demo checkout when you're ready. No payment has been taken."
        return action_reply(receipt)
    if previous and re.search(r"\b(when|how long|eta|what next|what now|next step|status|update|why|how much|again|did you|is it|already|what happened|can i|should i)\b",q,re.I):
        if intent=="refund" or record["refunds"]:return refund_status(record)
        if intent=="delivery" or record["shipment_status"]:return delivery_status(record)
        if record["retry_ready"]:return "The simulated service is healthy. No payment has been taken yet; choose Retry demo checkout when you're ready."
        if previous.get("human_required"):return "A specialist needs to review the unresolved details. There is no verified completion time yet; please don't repeat the payment."
        return "I checked this purchase earlier. The verified checkout status hasn't changed. Tell me if the problem is different, or ask for a specialist."
    # The customer may ask about a different aspect of a purchase. Don't run
    # an unrelated automatic fix merely because the currently selected ID is valid.
    if intent=="refund" and not record["refunds"] and record.get("issue") not in {"duplicate_charge","payment_dispute"}:
        return refund_status(record)
    if intent=="delivery" and record.get("issue") not in {"paid_order_unshipped","payment_order_mismatch","delivery_delay","existing_order"}:
        return delivery_status(record)
    if intent=="technical" and record.get("issue") not in {"checkout_502","payment_order_mismatch","auth_otp","cart_stale","webhook_order_sync","api_timeout_search","app_crash_ios","sso_saml_error"}:
        return "This purchase has no verified checkout service error. If you're seeing something else, tell me what happened or select the failed checkout."
    return None

def refund_status(r):
    if not r["refunds"]:return "I don't see a refund request for this purchase. If you want to request one, I can connect you with a specialist to check eligibility."
    f=r["refunds"][0]
    if f["status"]=="COMPLETED" and f["settlement"]=="CREDITED":return f"Your demo refund of ₹{f['amount']:,} is marked completed and credited in the simulated gateway records."
    return f"The ₹{f['amount']:,} demo refund has been initiated, but settlement is still pending. I don't have a verified credit date yet."

def delivery_status(r):
    city=f" to {r['destination_city']}" if r.get("destination_city") else ""
    destination=f" for {r['destination_city']}" if r.get("destination_city") else ""
    if not r["order_id"]:return "There's no confirmed order for this checkout yet"+destination+", so there is no delivery date. I can check the checkout issue first."
    if r["shipment_status"]=="DELIVERED":return "The demo carrier records show this order was delivered"+city+". If you haven't received it, I can record a request for a specialist."
    eta=r.get("shipment_eta")
    if r["shipment_status"]=="IN_TRANSIT":
        from datetime import date
        overdue=bool(eta and eta<date.today().isoformat())
        text="The demo carrier has your parcel in transit"+city+"."
        if overdue:return text+f" The estimated delivery date ({eta}) has passed. The carrier has not provided a verified delay reason; I can connect you with a delivery specialist."
        if eta:text+=f" The current estimated delivery date is {eta}."
        return text+" That is an estimate, not confirmation of delivery."
    text="Your order is confirmed"+destination+" but hasn't been dispatched."
    if r.get("shipment_reason")=="MANUAL_REVIEW_PENDING":text+=" The verified warehouse review is holding up dispatch."
    else:text+=" The carrier booking has not been dispatched yet."
    if eta:text+=f" The current estimated date is {eta}, but dispatch is not yet confirmed."
    return text
