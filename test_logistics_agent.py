import asyncio
import os
import tempfile

# Must be set before the package is imported (settings are read at import time).
os.environ["MEMORY_MODE"] = "local"
os.environ["LOGISTICS_STATE_DB"] = os.path.join(tempfile.mkdtemp(), "logistics_test.sqlite3")
os.environ.pop("LLM_API_KEY", None)

import pytest

from logistics_agent import agent, store
from logistics_agent.tickets import PLAYBOOKS, TICKETS, TICKETS_BY_ID


@pytest.fixture(autouse=True)
def fresh_db():
    store.init_db()
    store.reset_all()
    yield


def run(coro):
    return asyncio.run(coro)


def test_data_shape():
    assert len(TICKETS) == 32 and len(PLAYBOOKS) == 13
    assert all(t["issue_type"] in PLAYBOOKS for t in TICKETS)
    assert {k for k, v in PLAYBOOKS.items() if v["escalate"]} == {"ship_lost", "claim_high_value", "customs_hold", "return_abuse"}


@pytest.mark.parametrize("ticket", TICKETS, ids=lambda t: t["id"])
def test_classifier_matches_every_ticket(ticket):
    assert agent.classify_issue(ticket["query"]) == ticket["issue_type"]


def test_unknown_message_falls_back_to_stuck_shipment():
    assert agent.classify_issue("hello there") == "ship_stuck"


def test_first_time_then_memory_reuse_after_approval():
    first = run(agent.solve_ticket("LOG-1001"))
    assert first["path"] == "first_time" and first["status"] == "awaiting_review"
    assert "Pull the latest scan history" in first["response_text"]

    review = run(agent.review_run(first["run_id"], approve=True))
    assert review["ok"] and review["source"] == "local"

    second = run(agent.solve_ticket("LOG-1002"))
    assert second["path"] == "memory" and second["tokens"] == 0
    assert second["status"] == "resolved_from_memory"


def test_rejected_learning_is_not_saved():
    first = run(agent.solve_ticket("LOG-1005"))
    assert run(agent.review_run(first["run_id"], approve=False))["status"] == "rejected"
    assert run(agent.solve_ticket("LOG-1005"))["path"] == "first_time"


def test_escalation_cases_never_auto_resolve():
    first = run(agent.solve_ticket("LOG-2002"))
    assert "Escalated" in first["response_text"]
    run(agent.review_run(first["run_id"], approve=True))
    again = run(agent.solve_ticket(custom_query="High value phone arrived damaged, high-value claim"))
    assert again["status"] == "escalated"
    assert "No automatic refund or reshipment" in again["response_text"]


def test_custom_query_and_empty_query():
    r = run(agent.solve_ticket(custom_query="The courier never came for pickup"))
    assert r["issue_type"] == "pickup_failed"
    with pytest.raises(ValueError):
        run(agent.solve_ticket())


def test_metrics_show_memory_saves_steps():
    first = run(agent.solve_ticket("LOG-1014"))
    run(agent.review_run(first["run_id"], approve=True))
    run(agent.solve_ticket("LOG-1015"))
    m = store.compute_metrics()
    assert m["total_runs"] == 2 and m["learnings_count"] == 1 and m["memory"]["count"] == 1
