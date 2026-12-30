"""Deterministic policy checks independent of retrieval and model decisions."""
from datetime import datetime, timezone, timedelta
import re
from .conversation import topic
from .support_actions import ACTION_INFO, ISSUE_ACTION

POLICY_VERSION = "demo-v1"  # compatible with the deployed, guarded playbook
LEARNING_TTL_DAYS = 90

def action_intent(message, issue):
    """Status/negation wins over support-issue language; an issue report may request help.

    Neither intent nor a memory record is transaction authority. The fixed tools
    independently check session ownership, current facts and synthetic authorization.
    """
    text = re.sub(r"\b(?:CHK|ORD|SUP)-[A-Z0-9]{5,12}\b|\bBB-\d{4}\b", "", message, flags=re.I).strip().lower()
    if not text:
        return "read_only"
    if re.search(r"\b(?:do not|don't|dont|never|without)\s+(?:\w+\s+){0,2}(?:fix|change|refund|restore|repair|dispatch|release|execute|retry|act|modify)\b|\b(?:read.only|only (?:check|tell|show)|just (?:check|tell|show)|status only|no (?:changes|action)|leave (?:it|everything) unchanged)\b", text):
        return "read_only"
    if re.search(r"\b(?:human|representative|specialist|escalate)\b", text):
        return "human"
    explicit = bool(re.search(r"\b(?:fix|repair|restore|reconcile|resolve|correct|release|dispatch|refresh|help|investigate|troubleshoot)\b",text))
    if re.search(r"\b(?:status|where is|when (?:will|can|is)|how long|how much|has (?:it|my)|is (?:it|my)|what (?:is|happened)|track(?:ing)?|why)\b", text) and not explicit:
        return "read_only"
    expected = {"payment_order_mismatch":{"payment","technical"},
                "refund_pending":{"refund"}, "paid_order_unshipped":{"delivery"},
                "checkout_502":{"technical"}}.get(issue,set())
    actual = topic(text)
    if actual != "general" and actual not in expected:
        return "read_only"
    if explicit or (actual in expected and re.search(r"\b(?:pending|stuck|failed|fail|deducted|paid|waiting|missing|no order|not working|isn.t working|error|not shipped|not dispatched|502|hasn.t)\b",text)):
        return "support_request"
    return "read_only"

def resolution_state(case, path, action, human_required):
    if path == "retrieval_error":
        return "blocked_evidence"
    if action:
        return "verified_action"
    if human_required:
        return "human_review"
    if case.issue in {"refund_pending","delivery_delay","paid_order_unshipped"}:
        return "pending_outcome"
    if case.issue in {"existing_order","failed_payment"}:
        return "verified_status"
    return "diagnosed"

def versioned_learning(learning, existing, now=None):
    now = now or datetime.now(timezone.utc)
    out = {**learning,"governance_version":1, "approved_at":now.isoformat(),
           "valid_until":(now+timedelta(days=LEARNING_TTL_DAYS)).isoformat(),
           "provenance":"human_review_of_scoped_synthetic_evidence",
           "supersedes":existing["resolution_id"] if existing else None}
    return out

def usable(record, case, now=None):
    if record.get("policy_version") != POLICY_VERSION:
        return False
    if "next_step" in record:
        from .cases import NEXT_STEPS
        if type(record["next_step"]) is not int or not 0 <= record["next_step"] < len(NEXT_STEPS[case.issue]):
            return False
    if "verified_action" in record:
        kind = ISSUE_ACTION.get(case.issue)
        if not kind or record["verified_action"] != ACTION_INFO[kind][2]:
            return False
    if record.get("governance_version") is None:
        # Pre-existing playbooks remain compatible; existing strict applicability still applies.
        return not any(k in record for k in ("approved_at","valid_until","supersedes"))
    if record.get("governance_version") != 1 or record.get("provenance") != "human_review_of_scoped_synthetic_evidence":
        return False
    if record.get("supersedes") is not None and (not isinstance(record["supersedes"],str) or record["supersedes"]==record.get("resolution_id")):
        return False
    try:
        approved = datetime.fromisoformat(record["approved_at"])
        valid_until = datetime.fromisoformat(record["valid_until"])
        return approved <= (now or datetime.now(timezone.utc)) < valid_until and valid_until > approved
    except (KeyError, TypeError, ValueError):
        return False
