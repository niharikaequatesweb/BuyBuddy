"""Run on a dedicated fresh disposable Postgres database (never production)."""
import os
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from buybuddy.app import create_app

@unittest.skipUnless(os.getenv("TEST_POSTGRES_URL"),"disposable PostgreSQL not supplied")
class PostgresIntegration(unittest.TestCase):
    def test_seed_readonly_restart_checkout_and_cross_agent_reuse(self):
        import psycopg
        url=os.environ["TEST_POSTGRES_URL"]
        with patch.dict(os.environ,{"MEMORY_MODE":"local","LLM_API_KEY":"","REVIEW_TOKEN":""}):
            with TestClient(create_app(url)) as cold:
                self.assertEqual(cold.get("/api/config").json()["operational_backend"],"postgresql")
                self.assertEqual(cold.get("/api/operations/counts").json()["checkouts"],1000)
                for source,target,recipient in (("BB-1001","BB-1002","technical"),("BB-7001","BB-7002","logistics")):
                    first=cold.post("/api/chat",json={"message":source,"category":"finance"}).json()
                    self.assertEqual(first["path"],"first_time")
                    self.assertTrue(all(e["data_source"]=="postgresql" for e in first["events"] if "data_source" in e))
                    approval=cold.post("/api/review/"+first["ticket_id"],json={"approve":True,"verified":True}).json()
                    self.assertEqual(approval["status"],"approved")
                    with TestClient(create_app(url)) as warm:
                        result=warm.post("/api/chat",json={"message":target,"category":recipient}).json()
                        self.assertEqual(result["path"],"memory")
                        self.assertEqual(result["agent"],recipient)
                        self.assertEqual(result["memory"]["resolution_id"],approval["memory"]["resolution_id"])
                        self.assertEqual(result["metrics"]["tokens"],0)
                checkout=cold.post("/api/checkout/simulate",json={"items":[{"product_id":"P-001","quantity":1}]}).json()
                self.assertEqual(checkout["amount"],2499)
                db=cold.app.state.engine.operational
                with self.assertRaises(psycopg.errors.ReadOnlySqlTransaction):
                    with db.connect(True) as conn:
                        conn.execute("DELETE FROM orders")
            with TestClient(create_app(url)) as restarted:
                self.assertEqual(restarted.get("/api/operations/counts").json()["checkouts"],1001)
                self.assertEqual(restarted.get("/api/orders",params={"q":checkout["checkout_id"]}).json()["total"],1)
                self.assertEqual(len(restarted.get("/api/memory").json()["records"]),2)
                self.assertEqual(len(restarted.get("/api/investigations").json()),4)
