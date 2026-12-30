"""Account-scoped synthetic action, receipt, learning, and conversation regressions."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from buybuddy.app import create_app
from buybuddy.memory import SearchResult

class MultiAgentActions(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.env=patch.dict(os.environ,{"MEMORY_MODE":"local","REVIEW_TOKEN":"test-reviewer","GUEST_SIGNING_KEY":"test-signing","LLM_API_KEY":""})
        self.env.start();self.app=create_app(Path(self.tmp.name)/"test.sqlite")
        self.client=TestClient(self.app);self.client.post("/api/customer/session")
        self.other=TestClient(self.app);self.other.post("/api/customer/session")
        self.headers={"X-Review-Token":"test-reviewer"}
        for c,name in ((self.client,"actions_a"),(self.other,"actions_b")):
            self.assertEqual(c.post("/api/customer/enter",json={"username":name}).status_code,200)
    def tearDown(self):
        self.client.close();self.other.close();self.env.stop();self.tmp.cleanup()
    def purchase(self,outcome,client=None):
        r=(client or self.client).post("/api/customer/checkout",json={"items":[{"product_id":"P-001","quantity":2}],"outcome":outcome,"city":"Jaipur"})
        self.assertEqual(r.status_code,200,r.text);return r.json()
    def ask(self,ref,message,ticket=None,client=None):
        r=(client or self.client).post("/api/customer/chat",json={"message":message,"checkout_id":ref,"ticket_id":ticket})
        self.assertEqual(r.status_code,200,r.text);return r.json()
    def row(self,ref,client=None):
        return next(r for r in (client or self.client).get("/api/customer/orders").json()["orders"] if r["checkout_id"]==ref)
    def investigation(self,tid):
        return next(r for r in self.client.get("/api/investigations",headers=self.headers).json() if r["ticket_id"]==tid)
    def approve(self,tid):
        r=self.client.post("/api/review/"+tid,headers=self.headers,json={"approve":True,"verified":True}).json()
        self.assertTrue(r["ok"],r);self.assertIn("verified_action",r["memory"]);return r
    def test_finance_refund_reconciled_then_reused(self):
        ref=self.purchase("refund_issue")["checkout_id"]
        self.assertEqual(self.row(ref)["refunds"][0]["settlement"],"PENDING")
        r=self.ask(ref,"I've been waiting for my money back. Can you help?")
        self.assertEqual(r["corrective_action"]["type"],"reconcile_refund",r)
        self.assertEqual(r["corrective_action"]["amount"],4998)
        self.assertEqual(self.row(ref)["refunds"],[{"status":"COMPLETED","amount":4998,"settlement":"CREDITED"}])
        self.assertEqual(len(self.row(ref)["payments"]),1)
        trace=self.investigation(r["ticket_id"])
        self.assertEqual((trace["agent"],trace["path"]),("finance","first_time"))
        self.assertTrue(trace["metrics"]["action_completed"])
        self.approve(r["ticket_id"])
        follow=self.ask(ref,"When will it be credited?",r["ticket_id"])
        self.assertEqual(follow["kind"],"followup")
        self.assertIn("completed",follow["reply"])
        self.assertNotIn("corrective_action",follow)
        repeat=self.purchase("refund_issue",self.other)["checkout_id"]
        warm=self.ask(repeat,"My refund is pending",client=self.other)
        self.assertEqual(self.investigation(warm["ticket_id"])["path"],"memory")
        self.assertEqual(self.investigation(warm["ticket_id"])["metrics"]["tokens"],0)
        self.assertEqual(self.row(repeat,self.other)["refunds"][0]["settlement"],"CREDITED")
    def test_logistics_dispatch_with_verified_release_and_cross_agent(self):
        ref=self.purchase("delivery_issue")["checkout_id"]
        self.assertEqual(self.row(ref)["shipment_status"],"NOT_DISPATCHED")
        r=self.ask(ref,"Please investigate and release my stuck dispatch.")
        self.assertEqual(r["corrective_action"]["type"],"release_dispatch",r)
        self.assertFalse(r["human_required"])
        self.assertEqual(self.row(ref)["shipment_status"],"IN_TRANSIT")
        tr=self.investigation(r["ticket_id"])
        self.assertEqual(tr["agent"],"logistics")
        self.assertTrue(tr["metrics"]["resolved"])
        self.assertIn("estimated",self.ask(ref,"When will it arrive?",r["ticket_id"])["reply"])
        self.assertTrue(set(["finance","technical","logistics"])<=set(e["agent"] for e in tr["events"]))
        self.approve(r["ticket_id"])
        # A previously approved Logistics outcome can be retrieved by Finance on the same type.
        repeat=self.purchase("delivery_issue",self.other)["checkout_id"]
        # Execute using the other eligible primary agent at the engine boundary.
        import asyncio
        cid=self.app.state.engine.operational.connect(True)
        try:owner=cid.execute("SELECT customer_id FROM checkouts WHERE checkout_id=?",(repeat,)).fetchone()[0]
        finally:cid.close()
        direct=asyncio.run(self.app.state.engine.chat("Please release dispatch "+repeat,category="finance",customer_session=owner))
        self.assertEqual(direct["path"],"memory")
        self.assertEqual(direct["memory"]["source_agent"],"logistics")
        self.assertEqual(direct["corrective_action"]["action_type"],"release_dispatch")
    def test_technical_repair_and_explicit_idempotent_retry(self):
        ref=self.purchase("technical_issue")["checkout_id"]
        self.assertFalse(self.row(ref)["payments"])
        self.assertEqual(self.client.post("/api/customer/retry-checkout",json={"checkout_id":ref}).status_code,409)
        r=self.ask(ref,"The coupon page keeps giving me a 502 error")
        self.assertEqual(r["corrective_action"]["type"],"repair_checkout",r)
        self.assertTrue(self.row(ref)["retry_ready"])
        self.assertFalse(self.row(ref)["payments"])
        self.assertEqual(self.investigation(r["ticket_id"])["agent"],"technical")
        self.assertEqual(self.other.post("/api/customer/retry-checkout",json={"checkout_id":ref}).status_code,404)
        self.assertTrue(self.ask(ref,"Can I retry now?",r["ticket_id"])["retry_ready"])
        retry=self.client.post("/api/customer/retry-checkout",json={"checkout_id":ref}).json()
        self.assertTrue(retry["order_id"])
        again=self.client.post("/api/customer/retry-checkout",json={"checkout_id":ref}).json()
        self.assertTrue(again["already_completed"])
        self.assertEqual(retry["order_id"],again["order_id"])
        self.assertEqual(len(self.row(ref)["payments"]),1)
        self.approve(r["ticket_id"])
        self.assertIn("one simulated payment",self.ask(ref,"Did you fix it?",r["ticket_id"])["reply"])
    def test_no_authority_no_mutation_and_readonly_conversation(self):
        ref=self.purchase("refund_issue")["checkout_id"]
        for q in ["Hi","Don't refund me","When will the parcel arrive?"]:
            self.assertEqual(self.ask(ref,q)["kind"],"followup")
        self.assertEqual(self.row(ref)["refunds"][0]["settlement"],"PENDING")
        with self.app.state.engine.operational.connect() as db:
            db.execute("DELETE FROM webhook_events WHERE checkout_id=? AND event_type='REFUND_SETTLEMENT'",(ref,))
        r=self.ask(ref,"Please reconcile my pending refund")
        self.assertNotIn("corrective_action",r)
        self.assertTrue(r["human_required"])
        self.assertEqual(self.row(ref)["refunds"][0]["settlement"],"PENDING")
        self.assertTrue(self.ask(ref,"I need a human",r["ticket_id"])["feedback_recorded"])
    def test_stock_guard_and_stale_receipt_blocks_learning(self):
        ref=self.purchase("delivery_issue")["checkout_id"]
        with self.app.state.engine.operational.connect() as db:
            db.execute("UPDATE inventory SET available=0 WHERE product_id='P-001'")
        r=self.ask(ref,"My order is stuck before dispatch")
        self.assertNotIn("corrective_action",r)
        self.assertEqual(self.row(ref)["shipment_status"],"NOT_DISPATCHED")
        with self.app.state.engine.operational.connect() as db:
            db.execute("UPDATE inventory SET available=50 WHERE product_id='P-001'")
        ref2=self.purchase("technical_issue")["checkout_id"]
        r2=self.ask(ref2,"Checkout isn't working")
        self.assertIn("corrective_action",r2)
        with self.app.state.engine.operational.connect() as db:
            db.execute("UPDATE technical_logs SET http_status=502 WHERE checkout_id=?",(ref2,))
        review=self.client.post("/api/review/"+r2["ticket_id"],headers=self.headers,json={"approve":True,"verified":True}).json()
        self.assertFalse(review["ok"])
    def test_meko_failure_blocks_actions(self):
        ref=self.purchase("refund_issue")["checkout_id"]
        async def unavailable(*args,**kwargs):return SearchResult(status="error",error="unavailable")
        with patch.object(self.app.state.engine.memory,"search",side_effect=unavailable):
            r=self.ask(ref,"Where is my refund?")
        self.assertNotIn("corrective_action",r)
        self.assertEqual(self.row(ref)["refunds"][0]["settlement"],"PENDING")
