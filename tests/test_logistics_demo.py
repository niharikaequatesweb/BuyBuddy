import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from buybuddy.app import create_app


class DemoLogisticsTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.env=patch.dict(os.environ,{"MEMORY_MODE":"local","LLM_API_KEY":"","REVIEW_TOKEN":""})
        self.env.start()
        self.path=Path(self.tmp.name)/"logistics.sqlite3"
        self.app=create_app(self.path)
        self.client=TestClient(self.app)

    def tearDown(self):
        self.client.close()
        self.env.stop()
        self.tmp.cleanup()

    def test_dispatch_track_and_deliver_demo_shipment(self):
        before=self.client.get("/api/logistics/summary")
        self.assertEqual(before.status_code,200,before.text)
        self.assertGreater(before.json()["awaiting_dispatch"],0)
        visible=self.client.get("/api/logistics/orders").json()["orders"]
        self.assertTrue(any(row["shipment_status"]=="NOT_DISPATCHED" for row in visible))
        orders=self.client.get("/api/logistics/orders",params={"q":"ORD-00011"}).json()["orders"]
        pending=next(row for row in orders if row["shipment_status"]=="NOT_DISPATCHED")
        dispatched=self.client.post(f"/api/logistics/orders/{pending['order_id']}/dispatch-demo",json={})
        self.assertEqual(dispatched.status_code,200,dispatched.text)
        shipment_id=dispatched.json()["shipment_id"]
        tracking=self.client.get(f"/api/logistics/track/{shipment_id}")
        self.assertEqual(tracking.status_code,200,tracking.text)
        data=tracking.json()
        self.assertTrue(data["simulated"])
        self.assertEqual(len(data["events"]),4)
        self.assertEqual(data["shipment"]["status"],"IN_TRANSIT")
        delivered=self.client.post(f"/api/logistics/shipments/{shipment_id}/deliver-demo",json={})
        self.assertEqual(delivered.status_code,200,delivered.text)
        final=self.client.get(f"/api/logistics/track/{shipment_id}").json()
        self.assertEqual(final["shipment"]["status"],"DELIVERED")
        self.assertEqual(final["events"][-1]["status"],"Delivered · Demo completed")

    def test_logistics_routes_use_employee_review_protection(self):
        with patch.dict(os.environ,{"REVIEW_TOKEN":"test-review-token"}):
            denied=self.client.get("/api/logistics/summary")
            self.assertEqual(denied.status_code,403)
            allowed=self.client.get("/api/logistics/summary",headers={"X-Review-Token":"test-review-token"})
            self.assertEqual(allowed.status_code,200)


if __name__=="__main__":
    unittest.main()
