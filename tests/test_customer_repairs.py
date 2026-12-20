"""End-to-end API coverage for the demo account and guarded corrective action."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from buybuddy.app import create_app

class RepairTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.env=patch.dict(os.environ,{"MEMORY_MODE":"local","REVIEW_TOKEN":"test-reviewer","GUEST_SIGNING_KEY":"test-signing","LLM_API_KEY":""})
        self.env.start()
        self.path=Path(self.tmp.name)/"test.sqlite"
        self.app=create_app(self.path)
        self.a=TestClient(self.app);self.b=TestClient(self.app)
        self.headers={"X-Review-Token":"test-reviewer"}
        for client in (self.a,self.b):client.post("/api/customer/session")
    def tearDown(self):
        self.a.close();self.b.close();self.env.stop();self.tmp.cleanup()
    def checkout(self,client):
        if client.post("/api/customer/session").json()["role"]=="guest":
            self.assertEqual(client.post("/api/customer/enter",json={"username":"repair_a" if client is self.a else "repair_b"}).status_code,200)
        r=client.post("/api/customer/checkout",json={"items":[{"product_id":"P-001","quantity":2}],"outcome":"payment_issue","city":"Jaipur"})
        self.assertEqual(r.status_code,200,r.text)
        return r.json()["checkout_id"]
    def chat(self,client,ref,msg):
        r=client.post("/api/customer/chat",json={"checkout_id":ref,"message":msg})
        self.assertEqual(r.status_code,200,r.text)
        return r.json()
    def test_verified_repair_then_cross_agent_reuse(self):
        first=self.checkout(self.a)
        response=self.chat(self.a,first,"Payment deducted but no order")
        self.assertEqual(response["corrective_action"]["status"],"completed",response)
        orders=self.a.get("/api/customer/orders").json()["orders"]
        self.assertEqual(orders[0]["order_id"],response["corrective_action"]["order_id"])
        self.assertEqual(len(orders[0]["payments"]),1)
        self.assertEqual(orders[0]["items"][0]["quantity"],2)
        review=self.a.post("/api/review/"+response["ticket_id"],headers=self.headers,json={"approve":True,"verified":True}).json()
        self.assertTrue(review["ok"],review)
        second=self.checkout(self.b)
        repeat=self.chat(self.b,second,"Technical checkout failed after payment")
        self.assertEqual(repeat["corrective_action"]["status"],"completed")
        records=self.a.get("/api/investigations",headers=self.headers).json()
        record=next(x for x in records if x["ticket_id"]==repeat["ticket_id"])
        self.assertEqual(record["path"],"memory")
        self.assertEqual(record["memory"]["source_agent"],"finance")
        self.assertEqual(record["agent"],"technical")
        self.assertEqual(record["metrics"]["tokens"],0)
        self.assertEqual(self.a.post("/api/customer/chat",json={"checkout_id":second,"message":"repair"}).status_code,404)
        again=self.chat(self.a,first,"Check order status")
        self.assertNotIn("corrective_action",again)
        row=self.a.get("/api/customer/orders").json()["orders"][0]
        self.assertEqual(len(row["payments"]),1)
        self.assertEqual(row["order_id"],orders[0]["order_id"])
    def test_account_registration_signin_and_restart(self):
        # Legacy guest purchases from before the new customer-only gate are retained.
        guest_id=self.a.cookies.get("buybuddy_guest").split(".")[0]
        ref=self.app.state.engine.operational.simulate([{"product_id":"P-001","quantity":2}],guest_id)["checkout_id"]
        credentials={"username":"demo_user","password":"fictional-demo-password"}
        r=self.a.post("/api/customer/register",json=credentials)
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()["role"],"customer")
        self.assertEqual(self.a.get("/api/customer/orders").json()["orders"][0]["checkout_id"],ref)
        self.assertEqual(self.a.post("/api/customer/logout").json()["role"],"guest")
        self.assertFalse(self.a.get("/api/customer/orders").json()["orders"])
        self.assertEqual(self.b.post("/api/customer/login",json={**credentials,"password":"wrong-pass"}).status_code,401)
        restart=TestClient(create_app(self.path))
        self.assertEqual(restart.post("/api/customer/login",json=credentials).status_code,200)
        self.assertEqual(restart.get("/api/customer/orders").json()["orders"][0]["checkout_id"],ref)
        self.assertEqual(restart.get("/api/investigations").status_code,403)
        restart.close()
        with self.app.state.engine.store.connect() as db:
            salt,digest=db.execute("SELECT salt,password_hash FROM customer_accounts").fetchone()
            self.assertEqual(len(salt),32)
            self.assertEqual(len(digest),64)
            self.assertNotIn(credentials["password"],digest)
    def test_guarded_repair_does_not_change_sample_or_unverified_payment(self):
        ref=self.checkout(self.a)
        with self.app.state.engine.operational.connect() as db:
            db.execute('UPDATE payments SET "authorization"=? WHERE checkout_id=?',("UNVERIFIED",ref))
        r=self.chat(self.a,ref,"Payment deducted but no order")
        self.assertNotIn("corrective_action",r)
        self.assertIsNone(self.a.get("/api/customer/orders").json()["orders"][0]["order_id"])
        sample=next(x for x in self.a.get("/api/customer/orders").json()["samples"] if not x["order_id"] and any(p["status"]=="CAPTURED" for p in x["payments"]))
        self.assertNotIn("corrective_action",self.chat(self.a,sample["checkout_id"],"Payment deducted but no order"))


    def test_read_only_learning_is_upgraded_after_real_repair(self):
        old=self.a.post("/api/chat",headers=self.headers,json={"message":"BB-1001","category":"finance"}).json()
        self.assertTrue(self.a.post("/api/review/"+old["ticket_id"],headers=self.headers,json={"approve":True,"verified":True}).json()["ok"])
        repair=self.chat(self.a,self.checkout(self.a),"Technical checkout failed after payment")
        self.assertEqual(repair["corrective_action"]["status"],"completed")
        row=next(x for x in self.a.get("/api/investigations",headers=self.headers).json() if x["ticket_id"]==repair["ticket_id"])
        self.assertTrue(row["review_pending"])
        approved=self.a.post("/api/review/"+repair["ticket_id"],headers=self.headers,json={"approve":True,"verified":True}).json()
        self.assertTrue(approved["ok"],approved)
        self.assertIn("verified_action",approved["memory"])
