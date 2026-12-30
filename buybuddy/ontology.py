"""Typed, read-only support ontology and explicit specialist handoff contracts.

The graph is derived from a single scoped operational snapshot. It is not a
second database and never supplies authorization to a write tool.
"""
from dataclasses import asdict, dataclass
from enum import Enum
from .support_actions import ISSUE_ACTION, ACTION_INFO
from .cases import PLAYBOOKS

class Agent(str, Enum):
    FINANCE = "finance"
    TECHNICAL = "technical"
    LOGISTICS = "logistics"

class Entity(str, Enum):
    CHECKOUT = "checkout"
    PAYMENT = "payment"
    ORDER = "order"
    REFUND = "refund"
    SHIPMENT = "shipment"
    TECHNICAL_EVENT = "technical_event"

@dataclass(frozen=True)
class Contract:
    responsibility: str
    reads: tuple[str, ...]
    writes: tuple[str, ...]

CONTRACTS = {
    Agent.FINANCE: Contract("Verify payment, gateway and refund evidence",
                           ("checkouts", "payments", "refunds", "gateway_transactions"), ("reconcile_refund",)),
    Agent.TECHNICAL: Contract("Verify order consistency and service health",
                             ("orders", "technical_logs", "webhook_events"), ("restore_paid_order", "repair_checkout")),
    Agent.LOGISTICS: Contract("Verify dispatch, inventory and carrier evidence",
                             ("shipments", "shipment_events", "checkout_items", "products", "inventory"), ("release_dispatch",)),
}

@dataclass(frozen=True)
class Node:
    id: str
    kind: str
    state: str

@dataclass(frozen=True)
class Edge:
    source: str
    relation: str
    target: str

def graph(record, payments, refunds, shipments, logs, hooks, gateway):
    """Only typed identifiers/statuses from scoped SQL; no customer text or PII."""
    nodes, edges = [], []
    def add(identifier, kind, state, parent=None, relation=None):
        nodes.append(Node(identifier, kind.value, str(state)))
        if parent:
            edges.append(Edge(parent, relation, identifier))
    root = record["checkout_id"]
    add(root, Entity.CHECKOUT, record["reconciliation"])
    for row in payments:
        add(row["payment_id"], Entity.PAYMENT, row["status"], root, "has_payment")
    if gateway:
        add(gateway["gateway_id"], Entity.PAYMENT, gateway["status"], root, "has_gateway_transaction")
    order = record["order_id"]
    if order:
        add(order, Entity.ORDER, record["order_status"], root, "creates_order")
    for row in refunds:
        add(row["refund_id"], Entity.REFUND, row["status"] + "/" + row["settlement"],
            row["payment_id"], "has_refund")
    for row in shipments:
        add(row["shipment_id"], Entity.SHIPMENT, row["status"], order, "fulfilled_by")
    for row in logs:
        add(row["log_id"], Entity.TECHNICAL_EVENT, row.get("service") or "unknown", root, "has_service_event")
    for row in hooks:
        add(row["webhook_id"], Entity.TECHNICAL_EVENT, row["event_type"] + "/" + row["status"], root, "has_webhook")
    return {"schema":"BuyBuddy/ontology-v1", "nodes":[asdict(n) for n in nodes], "edges":[asdict(e) for e in edges]}

def trace(case, primary, operational, events, outcome, intent, matched):
    required = list(dict.fromkeys(a for a in (primary, case.agent, case.handoff, *case.collaborators) if a))
    participants = []
    for specialist in required:
        contract = CONTRACTS[Agent(specialist)]
        tables = operational["by_agent"][specialist]["tables"]
        if not set(tables) <= set(contract.reads):
            raise ValueError("Evidence outside specialist contract")
        participants.append({"agent": specialist, "responsibility": contract.responsibility,
            "read_tables":tables, "authorized_tools":list(contract.writes),
            "evidence_status":"verified" if operational["valid"] else "conflict_or_missing"})
    handoffs = [{"from":primary,"to":a,"purpose":CONTRACTS[Agent(a)].responsibility,
                 "status":"evidence_checked" if operational["valid"] else "blocked"} for a in required if a != primary]
    kind = ISSUE_ACTION.get(case.issue)
    return {"schema":"BuyBuddy/decision-v1", "primary":primary, "participants":participants, "handoffs":handoffs,
            "issue":case.issue, "required_conditions":PLAYBOOKS[case.issue]["conditions"], "observed_conditions":list(operational["conditions"]), "missing":operational["missing"],
            "conflict":operational["conflict"], "intent":intent, "outcome":outcome,
            "action_tool":kind, "action_owner":ACTION_INFO[kind][0] if kind else None,
            "memory_resolution_id":matched.get("resolution_id") if matched else None,
            "memory_source_agent":matched.get("source_agent") if matched else None,
            "timeline":[{"sequence":i+1,**event} for i,event in enumerate(events)]}
