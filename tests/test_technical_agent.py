"""Unit tests for the BuyBuddy Technical Agent."""
import asyncio
import os
import tempfile
import unittest
from pathlib import Path

from technical_agent import config, store, agent
from technical_agent.tickets import TICKETS


class TestTechnicalAgent(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.orig_db = config.settings.state_db
        object.__setattr__(config.settings, "state_db", str(Path(self.tmpdir.name) / "test.sqlite3"))
        object.__setattr__(config.settings, "memory_mode", "local")
        store.init_db()

    def tearDown(self):
        object.__setattr__(config.settings, "state_db", self.orig_db)
        self.tmpdir.cleanup()

    def test_ticket_dataset_has_30_plus_tickets(self):
        self.assertGreaterEqual(len(TICKETS), 30)

    def test_cold_miss_then_approve_then_memory_hit(self):
        # First ticket should be a cold miss
        run1 = asyncio.run(agent.solve_ticket(ticket_id="TECH-1001"))
        self.assertEqual(run1["path"], "first_time")
        self.assertIsNotNone(run1["pending_learning"])

        # Approve and save to shared memory
        rev = asyncio.run(agent.review_run(run1["run_id"], approve=True))
        self.assertTrue(rev["ok"])
        self.assertEqual(rev["status"], "approved")

        # Repeat ticket should be a memory hit
        run2 = asyncio.run(agent.solve_ticket(ticket_id="TECH-1002"))
        self.assertEqual(run2["path"], "memory")
        self.assertEqual(run2["tokens"], 0)
        self.assertLess(run2["latency_ms"], run1["latency_ms"])
        self.assertEqual(run2["reused_learning_id"], rev["learning"]["learning_id"])

        metrics = store.compute_metrics()
        self.assertEqual(metrics["first_time"]["count"], 1)
        self.assertEqual(metrics["memory"]["count"], 1)
        self.assertEqual(metrics["savings"]["tokens_pct"], 100.0)


if __name__ == "__main__":
    unittest.main()
