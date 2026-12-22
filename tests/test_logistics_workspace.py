import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from buybuddy.app import create_app
from test_snapshots import FakeArtifacts
from buybuddy.snapshots import MekoArtifacts,SnapshotManager
import httpx

class LogisticsWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.env=patch.dict(os.environ,{"MEMORY_MODE":"local","LLM_API_KEY":"","REVIEW_TOKEN":"test-review"})
        self.env.start()
        self.path=Path(self.tmp.name)/"state.sqlite"
        self.app=create_app(self.path)
        self.client=TestClient(self.app)
        self.auth={"X-Review-Token":"test-review"}
    def tearDown(self):
        self.client.close();self.env.stop();self.tmp.cleanup()
    def fresh_order(self):
        return self.app.state.engine.operational.simulate([{"product_id":"P-001","quantity":1}],issue="existing_order",city="Jaipur")["order_id"]
    def test_protected_read_and_dispatch_deliver(self):
        self.assertEqual(self.client.get("/api/logistics/summary").status_code,403)
        self.assertEqual(self.client.get("/logistics").status_code,200)
        self.assertEqual(self.client.get("/api/logistics/summary",headers=self.auth).status_code,200)
        order=self.fresh_order()
        url=f"/api/logistics/orders/{order}/dispatch-demo"
        self.assertEqual(self.client.post(url).status_code,403)
        r=self.client.post(url,headers=self.auth)
        self.assertEqual(r.status_code,200,r.text);sid=r.json()["shipment_id"]
        track=f"/api/logistics/track/{sid}"
        t=self.client.get(track,headers=self.auth).json()
        self.assertEqual(t["shipment"]["status"],"IN_TRANSIT");self.assertEqual(len(t["events"]),4)
        self.assertEqual(self.client.post(url,headers=self.auth).status_code,409)
        r=self.client.post(f"/api/logistics/shipments/{sid}/deliver-demo",headers=self.auth)
        self.assertEqual(r.status_code,200,r.text)
        t=self.client.get(track,headers=self.auth).json()
        self.assertEqual(t["shipment"]["status"],"DELIVERED");self.assertEqual(t["events"][-1]["status"],"Delivered · Demo completed")
        self.assertEqual(t["history"][-1]["status"],"DELIVERED")
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT status FROM payments WHERE checkout_id=(SELECT checkout_id FROM orders WHERE order_id=?)",(order,)).fetchone(),("CAPTURED",))
    def test_blocks_warehouse_hold(self):
        with sqlite3.connect(self.path) as db:
            order=db.execute("SELECT order_id FROM shipments WHERE reason='MANUAL_REVIEW_PENDING' LIMIT 1").fetchone()[0]
        self.assertEqual(self.client.post(f"/api/logistics/orders/{order}/dispatch-demo",headers=self.auth).status_code,409)
    def test_snapshot_restore_keeps_new_tracking_and_shared_audit(self):
        fake=FakeArtifacts()
        artifacts=MekoArtifacts("test-key","demo",httpx.MockTransport(fake.handler))
        manager=SnapshotManager(self.path,artifacts,"integration-test","test-sign")
        manager.initialize()
        order=self.fresh_order()
        resp=self.client.post(f"/api/logistics/orders/{order}/dispatch-demo",headers=self.auth)
        self.assertEqual(resp.status_code,200,resp.text)
        # The internal shared API audit table is optional and previously broke restore validation.
        with patch.dict(os.environ,{"SHARED_LOGISTICS_TOKEN":"log-test"}):
            second=self.fresh_order()
            result=self.client.post(f"/api/internal/logistics/orders/{second}/actions",headers={"Authorization":"Bearer log-test"},json={"action":"pack","expected_status":"NOT_DISPATCHED","idempotency_key":"integration-pack"})
            self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(manager.sync(True)["state"],"synced")
        restored=SnapshotManager(Path(self.tmp.name)/"restored.sqlite",artifacts,"integration-test","test-sign")
        restored.initialize()
        app=create_app(restored.path)
        with TestClient(app) as client:
            data=client.get(f"/api/logistics/track/{order}",headers=self.auth).json()
            self.assertEqual(data["shipment"]["status"],"IN_TRANSIT")
            self.assertEqual(len(data["events"]),4)
        with sqlite3.connect(restored.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM shared_logistics_audit").fetchone(),(1,))
