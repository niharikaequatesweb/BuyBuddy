import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from buybuddy.app import create_app

class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.env=patch.dict(os.environ,{"MEMORY_MODE":"local","REVIEW_TOKEN":"test-reviewer","GUEST_SIGNING_KEY":"test-signing","LLM_API_KEY":""})
        self.env.start()
        self.app=create_app(Path(self.tmp.name)/"gateway.sqlite")
        self.a=TestClient(self.app);self.b=TestClient(self.app)
        self.purchase={"items":[{"product_id":"P-001","quantity":1}],"city":"Jaipur","outcome":"payment_issue"}
        for c in (self.a,self.b):c.post("/api/customer/session")
    def tearDown(self):
        self.a.close();self.b.close();self.env.stop();self.tmp.cleanup()
    def login(self,c,name):self.assertEqual(c.post("/api/customer/enter",json={"username":name}).status_code,200)
    def quote(self,c,outcome="payment_issue"):return c.post("/api/customer/payment/quote",json={**self.purchase,"outcome":outcome}).json()["payment_token"]
    def confirm(self,c,t):return c.post("/api/customer/payment/confirm",json={"payment_token":t,"method":"upi"})
    def test_payment_success_stale_order_projection_repaired_exactly_once(self):
        self.assertEqual(self.a.post("/api/customer/payment/quote",json=self.purchase).status_code,403)
        self.login(self.a,"gateway_a");self.login(self.b,"gateway_b")
        token=self.quote(self.a)
        self.assertEqual(self.confirm(self.b,token).status_code,400)
        self.assertEqual(self.confirm(self.a,token[:-1]+("a" if token[-1]!="a" else "b")).status_code,400)
        r=self.confirm(self.a,token).json()
        self.assertEqual(r["gateway_status"],"CAPTURED");self.assertIsNone(r["order_id"])
        repeat=self.confirm(self.a,token).json()
        self.assertTrue(repeat["already_completed"]);self.assertEqual(r["gateway_reference"],repeat["gateway_reference"])
        ref=r["checkout_id"]
        o=self.a.get("/api/customer/orders").json()["orders"][0]
        self.assertEqual(o["payments"][0]["status"],"FAILED");self.assertIsNone(o["order_id"])
        self.assertEqual(self.b.post("/api/customer/chat",json={"checkout_id":ref,"message":"fix payment"}).status_code,404)
        result=self.a.post("/api/customer/chat",json={"checkout_id":ref,"message":"I paid but the order shows payment failed"}).json()
        self.assertEqual(result["corrective_action"]["type"],"restore_paid_order",result)
        o=self.a.get("/api/customer/orders").json()["orders"][0]
        self.assertEqual(o["order_id"],result["corrective_action"]["order_id"])
        self.assertEqual(o["payments"],[{"status":"CAPTURED","amount":2499}])
        self.assertEqual(o["destination_city"],"Jaipur")
        with self.app.state.engine.operational.connect(True) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM gateway_transactions WHERE checkout_id=? AND status='CAPTURED'",(ref,)).fetchone()[0],1)
    def test_gateway_amount_or_status_mismatch_blocks_action(self):
        self.login(self.a,"gateway_a")
        r=self.confirm(self.a,self.quote(self.a)).json()
        with self.app.state.engine.operational.connect() as db:
            db.execute("UPDATE gateway_transactions SET amount=amount+1 WHERE checkout_id=?",(r["checkout_id"],))
        result=self.a.post("/api/customer/chat",json={"checkout_id":r["checkout_id"],"message":"I paid but no order"}).json()
        self.assertTrue(result["human_required"]);self.assertNotIn("corrective_action",result)
        self.assertIsNone(self.a.get("/api/customer/orders").json()["orders"][0]["order_id"])
    def test_normal_purchase_and_benchmark_permission(self):
        self.login(self.a,"gateway_a")
        r=self.confirm(self.a,self.quote(self.a,"normal")).json()
        self.assertEqual(r["gateway_status"],"CAPTURED");self.assertTrue(r["order_id"])
        self.assertEqual(self.a.get("/api/benchmark").status_code,403)
        self.assertEqual(self.a.get("/api/benchmark",headers={"X-Review-Token":"test-reviewer"}).status_code,200)
