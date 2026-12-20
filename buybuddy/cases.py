"""Fictional, read-only commerce fixtures; no real actions or customer records."""
from dataclasses import dataclass
from .technical_fixtures import TECH_FIXTURES, TECH_PLAYBOOKS, TECH_NEXT_STEPS

@dataclass(frozen=True)
class Case:
    id: str
    issue: str
    agent: str
    evidence: tuple[str, ...]
    conditions: tuple[str, ...]
    verified: bool
    response: str
    handoff: str | None = None
    collaborators: tuple[str,...] = ()

CASES = {c.id: c for c in [
    Case("BB-1001","payment_order_mismatch","finance",
         ("Synthetic payment: CAPTURED", "Synthetic checkout: NO_ORDER", "Mock reconciliation: VERIFIED"),
         ("captured", "missing_order", "reconciliation_verified"), True,
         "The demo payment was captured, but no order record existed. Finance and Technical verified the mismatch and the synthetic reconciliation result. Do not pay again. This is a simulated support outcome.", "technical"),
    Case("BB-1002","payment_order_mismatch","technical",
         ("Synthetic checkout: NO_ORDER", "Synthetic payment: CAPTURED", "Mock reconciliation: VERIFIED"),
         ("captured", "missing_order", "reconciliation_verified"), True,
         "The demo checkout has no order despite a captured payment. The current case meets the approved reconciliation conditions; the synthetic reconciliation result was verified. Do not make another payment.", "finance"),
    Case("BB-1003","existing_order","technical",
         ("Synthetic payment: CAPTURED", "Synthetic order: CONFIRMED"),
         ("captured", "order_exists"), True,
         "This demo order already exists and its payment is captured. No duplicate order or reconciliation is needed."),
    Case("BB-2001","duplicate_charge","finance",
         ("Synthetic payment audit: TWO_CAPTURED", "Automatic refund eligibility: UNKNOWN"),
         ("duplicate_charge", "manual_review_required"), False,
         "Two captured entries appear in the synthetic audit. A human reviewer must verify refund eligibility. No refund has been issued."),
    Case("BB-2002","duplicate_charge","finance",
         ("Synthetic payment audit: TWO_CAPTURED", "Automatic refund eligibility: UNKNOWN"),
         ("duplicate_charge", "manual_review_required"), False,
         "The synthetic audit shows two captured entries. This requires manual review; no refund has been issued."),
    Case("BB-4001","refund_pending","finance",
         ("Synthetic refund: INITIATED", "Gateway settlement: PENDING", "Refund completion: NOT VERIFIED"),
         ("refund_initiated","settlement_pending"), True,
         "Your demo refund has been initiated and is awaiting settlement. It has not been confirmed as credited. You do not need to submit a second refund request."),
    Case("BB-4002","refund_pending","finance",
         ("Synthetic refund: INITIATED", "Gateway settlement: PENDING", "Refund completion: NOT VERIFIED"),
         ("refund_initiated","settlement_pending"), True,
         "The synthetic refund is still awaiting settlement. No second refund request is needed; credit is not yet confirmed."),
    Case("BB-5001","failed_payment","finance",
         ("Synthetic payment: FAILED", "Gateway capture: NONE", "Order: NOT CREATED"),
         ("payment_failed","no_capture","missing_order"), True,
         "The demo payment failed and no captured charge or order was found. Verify the payment status in your account before trying checkout again."),
    Case("BB-6001","payment_dispute","finance",
         ("Synthetic charge: CAPTURED", "Customer authorization: UNVERIFIED", "Refund eligibility: UNKNOWN"),
         ("captured","authorization_unverified","manual_review_required"), False,
         "The demo payment requires a human payment-dispute review. No refund or dispute outcome has been confirmed. Never share card details or one-time codes."),
    Case("BB-7001","paid_order_unshipped","finance",
         ("Synthetic payment: CAPTURED","Synthetic order: CONFIRMED","Synthetic fulfillment: NOT_DISPATCHED","Synthetic fulfillment reason: MANUAL_REVIEW_PENDING"),
         ("captured","order_exists","not_dispatched","fulfillment_review_pending"),False,
         "The demo payment is captured and the order is confirmed. Logistics has no dispatch confirmation; fulfillment is pending manual review. No additional payment is needed, and delivery cannot yet be promised.","technical",("logistics",)),
    Case("BB-7002","paid_order_unshipped","logistics",
         ("Synthetic payment: CAPTURED","Synthetic order: CONFIRMED","Synthetic fulfillment: NOT_DISPATCHED","Synthetic fulfillment reason: MANUAL_REVIEW_PENDING"),
         ("captured","order_exists","not_dispatched","fulfillment_review_pending"),False,
         "This demo order is paid and confirmed, but dispatch is not verified. A fulfillment specialist must review the delay. Do not pay again.","finance",("technical",)),
    Case("BB-3001","delivery_delay","logistics",
         ("Synthetic shipment: IN_TRANSIT", "Estimated delivery: OVERDUE"),
         ("in_transit", "overdue"), True,
         "The demo parcel is still in transit and past its estimated date. The verified status supports a carrier investigation, not a claim that the parcel was delivered."),
    Case("BB-3002","delivery_delay","logistics",
         ("Synthetic shipment: IN_TRANSIT", "Estimated delivery: OVERDUE"),
         ("in_transit", "overdue"), True,
         "This demo parcel is overdue but still in transit. The appropriate follow-up is a carrier investigation."),
]}
TECH_FIELDS = ("id", "issue", "agent", "evidence", "conditions", "verified", "response", "handoff", "collaborators")
CASES.update({r["id"]: Case(**{k:r[k] for k in TECH_FIELDS}) for r in TECH_FIXTURES})
TECH_METADATA = {r["id"]: {k:r[k] for k in ("source_id","title","priority","variant","example")} for r in TECH_FIXTURES}

# Approved, generalized playbooks — the application only writes one after review.
PLAYBOOKS = {
    "paid_order_unshipped":{
        "conditions":["captured","order_exists","not_dispatched","fulfillment_review_pending"],
        "resolution":"Verify capture with Finance, confirmed order with Technical, and missing dispatch with Logistics. Request manual fulfillment review without duplicate payment or delivery promises.",
        "query":"paid confirmed order not dispatched fulfillment manual review finance technical logistics",
    },
    "payment_order_mismatch": {
        "conditions":["captured","missing_order","reconciliation_verified"],
        "resolution":"Verify captured payment and missing order using the same checkout reference. Do not charge again; hand off the mismatch to authorized reconciliation and confirm the result.",
        "query":"captured payment successful checkout missing order confirmation order reconciliation",
    },
    "delivery_delay": {
        "conditions":["in_transit","overdue"],
        "resolution":"Verify current in-transit and overdue statuses. Initiate the authorized carrier investigation; do not claim delivery or loss without evidence.",
        "query":"shipment still in transit overdue missing delivery carrier investigation",
    },
    "duplicate_charge":{
        "conditions":["duplicate_charge","manual_review_required"],
        "resolution":"Verify both captured charge records and hand off to a human to determine refund eligibility; no automatic refund or promise.",
        "query":"duplicate charge two captured payment records manual refund eligibility review",
    },
    "refund_pending":{
        "conditions":["refund_initiated","settlement_pending"],
        "resolution":"Verify initiated refund and pending settlement. Do not duplicate the request or claim credit before settlement is confirmed.",
        "query":"refund initiated pending settlement not credited duplicate refund request",
    },
    "failed_payment":{
        "conditions":["payment_failed","no_capture","missing_order"],
        "resolution":"Verify failed payment, no capture and no order. Advise checking account status before retrying checkout; do not claim refund.",
        "query":"failed payment no capture missing order retry checkout",
    },
    "payment_dispute":{
        "conditions":["captured","authorization_unverified","manual_review_required"],
        "resolution":"Refer unverified authorization on a captured payment to human dispute review. Do not promise refund or request credentials.",
        "query":"captured payment unrecognized transaction authorization dispute manual review",
    },
    "existing_order":{
        "conditions":["captured","order_exists"],
        "resolution":"Verify the existing confirmed order; do not recreate or reconcile a duplicate order.",
        "query":"captured payment existing confirmed order avoid duplicate order",
    },
}

PLAYBOOKS.update(TECH_PLAYBOOKS)

def learning_for(case: Case, agent: str, ticket_id: str) -> dict:
    playbook=PLAYBOOKS[case.issue]
    return {"schema":"BuyBuddy/v1","resolution_id":"RES-"+ticket_id,
            "issue":case.issue,"conditions":playbook["conditions"],
            "resolution":playbook["resolution"],"validation":"approved",
            "policy_version":"demo-v1","source_agent":agent,
            "source_ticket":ticket_id}

def is_applicable(record: dict, case: Case) -> bool:
    conditions=record.get("conditions")
    if not isinstance(conditions,list) or not all(isinstance(c,str) for c in conditions):
        return False
    return (
        record.get("schema")=="BuyBuddy/v1" and record.get("validation")=="approved"
        and record.get("policy_version")=="demo-v1" and record.get("issue")==case.issue
        and record.get("resolution")==PLAYBOOKS[case.issue]["resolution"]
        and set(conditions)==set(case.conditions)
        and isinstance(record.get("resolution_id"),str)
        and record.get("source_agent") in {"finance","technical","logistics"}
    )


# Human reviewers and the model can select only evidence-grounded, read-only
# next steps. The safety-critical case response is never replaced.
NEXT_STEPS = {
    "paid_order_unshipped":("Ask Logistics to review the dispatch exception using the confirmed order and payment evidence.","Escalate the fulfillment review without creating a second order or charge."),
    "payment_order_mismatch": ("Check the captured payment and order against the same checkout reference.", "Request a synthetic order-reconciliation status check; do not pay again."),
    "existing_order": ("Review the confirmed order status.", "Keep the existing order reference; no second order is needed."),
    "duplicate_charge": ("Ask a human specialist to compare the two captured records.", "Request a human refund-eligibility review; no refund is promised."),
    "refund_pending": ("Check the settlement status before reporting credit.", "Wait for verified settlement; do not submit another refund request."),
    "failed_payment": ("Verify account payment status before retrying.", "Check that there is no captured charge or order before another checkout attempt."),
    "payment_dispute": ("Request a human authorization review.", "Ask a human specialist to determine dispute and refund eligibility without collecting credentials."),
    "delivery_delay": ("Request a synthetic carrier investigation.", "Check the current shipment status without claiming delivery or loss."),
}

NEXT_STEPS.update(TECH_NEXT_STEPS)

def guidance(case, choice=0):
    options = NEXT_STEPS[case.issue]
    return options[choice] if type(choice) is int and 0 <= choice < len(options) else options[0]

def infer_case(message, active_case=None):
    """Select explicitly fictional fixtures; never infer a real customer record."""
    import re
    text = message.lower()
    ids = re.findall(r"\bBB-\d{4}\b", message.upper())
    if ids:
        return CASES.get(ids[0]), False
    patterns = [
        ("payment_dispute", r"unauthori[sz]ed|unrecogni[sz]ed|dispute|fraud|don.t recogni[sz]e"),
        ("duplicate_charge", r"twice|thrice|duplicate|double charg|triple charg|(?:two|three|four|[2-9]) (?:times|charges)"),
        ("paid_order_unshipped", r"(?:paid|payment|confirmed).*(?:not shipped|not dispatched|never shipped|hasn.t shipped|no shipment)"),
        ("refund_pending", r"refund|money back|credited back"),
        ("sso_saml_error", r"\bsso\b|\bsaml\b|identity provider|assertion signature"),
        ("checkout_502", r"\b502\b|bad gateway|promo|coupon|voucher|discount code"),
        ("auth_otp", r"\botp\b|magic.link|password.reset|verification code"),
        ("cart_stale", r"cart.*(?:disappear|empty|revert|quantity|lost|missing|stale)|(?:disappear|lost|missing|empty).*cart|guest cart"),
        ("app_crash_ios", r"(?:ios|iphone|app|order details).*crash|crash.*(?:ios|iphone|app|order details)"),
        ("api_timeout_search", r"(?:search|filter|catalog).*(?:slow|timeout|timed out|hang|504)|(?:slow|timeout|504).*search"),
        ("webhook_order_sync", r"webhook|dead.letter|order.sync"),
        ("failed_payment", r"payment.*fail|fail.*payment|declined|payment.*unsuccessful"),
        ("payment_order_mismatch", r"no order|missing order|order.*not.*confirm|paid.*not|payment.*deduct|checkout.*no|debited.*not"),
        ("delivery_delay", r"parcel|shipment|delivery|package|courier"),
        ("existing_order", r"existing order|confirmed order|order status"),
    ]
    if active_case in CASES and re.search(r"\b(why|when|what next|how long|status|again|update|should i|what now)\b",text):
        return CASES[active_case], True
    for issue, pattern in patterns:
        if re.search(pattern,text):
            if active_case in CASES and CASES[active_case].issue==issue:
                return CASES[active_case], True
            return next(c for c in CASES.values() if c.issue==issue), False
    if active_case in CASES:
        return CASES[active_case], True
    return None, False
