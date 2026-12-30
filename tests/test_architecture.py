"""New evidence-first architecture regression tests on isolated SQLite."""
import sqlite3
import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timezone, timedelta
from buybuddy.cases import CASES, learning_for
from buybuddy.engine import Engine, best_match
from buybuddy.memory import LocalMemory
from buybuddy.store import Store
from buybuddy.governance import versioned_learning

class ArchitectureTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.store=Store(Path(self.tmp.name)/"test.sqlite")
        self.engine=Engine(self.store,LocalMemory(self.store))
    def tearDown(self):
        self.tmp.cleanup()

    async def test_graph_and_three_agent_contract(self):
        r=await self.engine.chat("BB-7001")
        self.assertEqual({x["agent"] for x in r["decision"]["participants"]},{"finance","technical","logistics"})
        self.assertEqual(len(r["decision"]["handoffs"]),2)
        graph=r["operational"]["graph"]
        ids={n["id"] for n in graph["nodes"]}
        self.assertTrue(all(e["source"] in ids and e["target"] in ids for e in graph["edges"]))
        self.assertTrue({"has_payment","creates_order","fulfilled_by"} <= {e["relation"] for e in graph["edges"]})
        self.assertFalse(r["metrics"]["resolved"])
        self.assertEqual(r["decision"],self.store.read_investigation(r["ticket_id"])["decision"])

    async def test_read_only_then_explicit_correction(self):
        ref=self.engine.operational.simulate([{"product_id":"P-001","quantity":1}],"C-0001","payment_order_mismatch")["checkout_id"]
        for q in ("What is my order status?", "Only check my payment, do not restore the order", "Where is my order?"):
            r=await self.engine.chat(q+" "+ref,customer_session="C-0001")
            self.assertNotIn("corrective_action",r)
            self.assertIsNone(self.engine.operational.resolve(ref)["order_id"])
            self.assertFalse(r["metrics"]["resolved"])
        done=await self.engine.chat("Please restore my missing order "+ref,customer_session="C-0001")
        self.assertEqual(done["metrics"]["resolution_state"],"verified_action")
        self.assertTrue(self.engine.operational.repair_receipt(ref,done["ticket_id"]))

    async def test_pending_and_status_are_not_same_as_fix(self):
        delay=await self.engine.chat("BB-3001")
        refund=await self.engine.chat("BB-4001")
        existing=await self.engine.chat("BB-1003")
        self.assertFalse(delay["metrics"]["resolved"])
        self.assertFalse(refund["metrics"]["resolved"])
        self.assertTrue(delay["human_required"])
        self.assertEqual(refund["metrics"]["resolution_state"],"pending_outcome")
        self.assertEqual(existing["metrics"]["resolution_state"],"verified_status")
        self.assertEqual(self.engine.metrics()["verified_actions"],0)

    async def test_versioned_human_correction_retires_old_record(self):
        cold=await self.engine.chat("BB-1001")
        initial=await self.engine.review(cold["ticket_id"],True,True,0)
        old=initial["memory"]
        with self.store.connect() as db:
            db.execute("DELETE FROM learning WHERE id=?",(old["resolution_id"],))
        # New cold ticket created before the provider exposes the old record.
        review=await self.engine.chat("BB-1002")
        self.store.save_local(old)
        updated=await self.engine.review(review["ticket_id"],True,True,1,"Check the original checkout before repeating.")
        self.assertEqual(updated["status"],"approved")
        new=updated["memory"]
        self.assertEqual(new["supersedes"],old["resolution_id"])
        retired=self.store.superseded_learning("local","payment_order_mismatch")
        self.assertIsNone(best_match([old],CASES["BB-1001"],retired))
        self.assertEqual(best_match([old,new],CASES["BB-1001"],retired)["resolution_id"],new["resolution_id"])
        expired=versioned_learning(learning_for(CASES["BB-1001"],"finance","expired"),None,
                                   datetime.now(timezone.utc)-timedelta(days=100))
        self.assertIsNone(best_match([expired],CASES["BB-1001"]))

    async def test_atomic_dashboard_publish_rolls_back(self):
        with self.store.connect() as db:
            db.execute("INSERT INTO investigations(id,payload) VALUES (?,?)",("collision","{}"))
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.finalize_investigation("collision",{"metrics":{}},{"example":True})
        self.assertEqual(self.store.read_ticket("collision"),(None,None))
        self.assertEqual(self.store.metrics(),[])

if __name__=="__main__": unittest.main()
