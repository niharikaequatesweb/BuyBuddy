import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from buybuddy.app import create_app
from buybuddy.customer import COOKIE, GuestSessions

class CustomerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.env=patch.dict(os.environ,{"MEMORY_MODE":"local","REVIEW_TOKEN":"test-employee","GUEST_SIGNING_KEY":"test-guest-signing","LLM_API_KEY":""})
        self.env.start()
        self.app=create_app(Path(self.tmp.name)/"guest.sqlite")
        self.a=TestClient(self.app)
        self.b=TestClient(self.app)
        for c in (self.a,self.b):self.assertEqual(c.post("/api/customer/session").status_code,200)
    def tearDown(self):
        self.a.close();self.b.close();self.env.stop();self.tmp.cleanup()
    def checkout(self,c,outcome="normal"):
        if c.post("/api/customer/session").json()["role"]=="guest":
            self.assertEqual(c.post("/api/customer/enter",json={"username":"demo_a" if c is self.a else "demo_b"}).status_code,200)
        r=c.post("/api/customer/checkout",json={"items":[{"product_id":"P-001","quantity":1}],"outcome":outcome,"city":"Jaipur"})
        self.assertEqual(r.status_code,200,r.text);return r.json()
    def chat(self,c,ref,message="Please check my order",ticket=None):
        return c.post("/api/customer/chat",json={"message":message,"checkout_id":ref,"ticket_id":ticket})
    def test_guest_isolation_and_employee_permissions(self):
        self.assertEqual(self.a.post("/api/customer/checkout",json={"items":[{"product_id":"P-001","quantity":1}],"city":"Jaipur"}).status_code,403)
        purchase=self.checkout(self.a)
        self.assertTrue(purchase["order_id"])
        own=self.a.get("/api/customer/orders").json()["orders"]
        self.assertEqual(own[0]["checkout_id"],purchase["checkout_id"])
        self.assertEqual(self.b.get("/api/customer/orders").json()["orders"],[])
        self.assertEqual(self.chat(self.b,purchase["checkout_id"]).status_code,404)
        for path in ("/api/orders","/api/cases","/api/operations/counts","/api/investigations","/api/storage","/api/memory"):
            self.assertEqual(self.a.get(path).status_code,403,path)
            self.assertEqual(self.a.get(path,headers={"X-Review-Token":"test-employee"}).status_code,200,path)
        self.assertEqual(self.a.post("/api/chat",json={"message":"BB-1001"}).status_code,403)
        self.assertEqual(self.a.post("/api/review/invalid",json={"approve":True}).status_code,403)
        self.assertEqual(self.chat(self.a,"CHK-01000").status_code,404)
        response=self.chat(self.a,purchase["checkout_id"])
        self.assertEqual(response.status_code,200,response.text)
        data=response.json()
        self.assertIn("payment is confirmed",data["reply"])
        for key in ("events","memory","metrics","operational","customer_session","llm","path"):self.assertNotIn(key,data)
        self.assertEqual(self.chat(self.b,purchase["checkout_id"],ticket=data["ticket_id"]).status_code,404)
    def test_samples_and_session_bound_followup(self):
        rows=self.a.get("/api/customer/orders").json()["samples"]
        ref=next(r["checkout_id"] for r in rows if not r["order_id"] and r["payments"] and r["payments"][0]["status"]=="CAPTURED")
        first=self.chat(self.a,ref,"Payment deducted but no order").json()
        self.assertIn("don't pay again",first["reply"])
        self.assertEqual(self.chat(self.b,ref,"human please",first["ticket_id"]).status_code,404)
        result=self.chat(self.a,ref,"not helpful, human please",first["ticket_id"]).json()
        self.assertTrue(result["feedback_recorded"])
        self.assertEqual(self.a.get("/api/customer/history").json()["conversations"][0]["ticket_id"],first["ticket_id"])
        self.assertFalse(self.b.get("/api/customer/history").json()["conversations"])
        self.assertEqual(self.chat(self.a,ref,"Check CHK-01000").status_code,400)
    def test_guest_session_restart_forgery_and_limits(self):
        order=self.checkout(self.a,"payment_issue")
        self.assertIsNone(order["order_id"])
        token=self.a.cookies.get(COOKIE)
        restarted=TestClient(create_app(Path(self.tmp.name)/"guest.sqlite"))
        restarted.cookies.set(COOKIE,token,path="/api/customer")
        self.assertEqual(restarted.get("/api/customer/orders").json()["orders"][0]["checkout_id"],order["checkout_id"])
        forged=TestClient(self.app)
        forged.cookies.set(COOKIE,token[:-1]+("0" if token[-1]!="0" else "1"),path="/api/customer")
        self.assertEqual(forged.get("/api/customer/orders").status_code,401)
        # Repeated status questions on a repaired checkout are read-only and do
        # not spend mutation quota. New purchases still hit the write budget.
        self.assertIn("corrective_action",self.chat(self.a,order["checkout_id"],"Please restore my missing order").json())
        for _ in range(8):self.assertEqual(self.chat(self.a,order["checkout_id"]).status_code,200)
        for _ in range(4):self.checkout(self.a)
        self.assertEqual(self.a.post("/api/customer/checkout",json={"items":[{"product_id":"P-001","quantity":1}],"outcome":"normal","city":"Jaipur"}).status_code,429)
    def test_public_pages_and_cookie(self):
        self.assertIn("Good finds",self.a.get("/").text)
        self.assertIn("Employee workspace",self.a.get("/employee").text)
        fresh=TestClient(self.app);r=fresh.post("/api/customer/session")
        cookie=r.headers["set-cookie"]
        self.assertIn("HttpOnly",cookie);self.assertIn("SameSite=strict",cookie)
        self.assertIn("Path=/api/customer",cookie)
        self.assertEqual(fresh.post("/api/customer/chat",json={"message":"help"}).json()["kind"],"select_order")


    def test_password_optional_city_required_and_history(self):
        from datetime import date,timedelta
        payload={"items":[{"product_id":"P-001","quantity":1}],"outcome":"delivery_issue"}
        self.assertEqual(self.a.post("/api/customer/enter",json={"username":"city_demo"}).json()["role"],"customer")
        self.assertEqual(self.a.post("/api/customer/checkout",json=payload).status_code,422)
        self.assertEqual(self.a.post("/api/customer/checkout",json={**payload,"city":"Unknown city"}).status_code,400)
        p=self.a.post("/api/customer/checkout",json={**payload,"city":"Jodhpur"}).json()
        ref=p["checkout_id"]
        r=self.chat(self.a,ref,"My parcel has not shipped").json()
        self.assertIn("Jodhpur",r["reply"])
        self.assertIn("warehouse review",r["reply"])
        self.assertEqual(r["corrective_action"]["estimated_date"],(date.today()+timedelta(days=5)).isoformat())
        reply=self.chat(self.a,ref,"When will it arrive?",r["ticket_id"]).json()
        self.assertIn("Jodhpur",reply["reply"])
        self.assertEqual(self.a.post("/api/customer/logout").json()["role"],"guest")
        self.assertEqual(self.b.post("/api/customer/enter",json={"username":"CITY_DEMO"}).json()["role"],"customer")
        row=self.b.get("/api/customer/orders").json()["orders"][0]
        self.assertEqual((row["checkout_id"],row["destination_city"],row["destination_tier"]),(ref,"Jodhpur","Tier 2"))
        metro=self.b.post("/api/customer/checkout",json={"items":payload["items"],"city":"Mumbai"}).json()
        row=next(x for x in self.b.get("/api/customer/orders").json()["orders"] if x["checkout_id"]==metro["checkout_id"])
        self.assertEqual(row["shipment_eta"],(date.today()+timedelta(days=3)).isoformat())
        self.assertEqual(row["destination_tier"],"Tier 1")

    def test_password_protected_account_cannot_be_opened_with_username_only(self):
        self.assertEqual(self.a.post("/api/customer/enter",json={"username":"protected_demo","password":"demo-password"}).status_code,200)
        self.assertEqual(self.b.post("/api/customer/enter",json={"username":"protected_demo"}).status_code,401)
        self.assertEqual(self.b.post("/api/customer/enter",json={"username":"protected_demo","password":"demo-password"}).status_code,200)
