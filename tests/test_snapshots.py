import base64
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
import httpx
from buybuddy.app import create_app
from buybuddy.snapshots import MekoArtifacts,SnapshotManager,SnapshotError
from fastapi.testclient import TestClient
from buybuddy.operational import OperationalDB


class FakeArtifacts:
    def __init__(self):
        self.rows={}
        self.fail_list=False
        self.fail_read=False
        self.fail_after_put=False
    def handler(self,req):
        self.assert_auth=req.headers.get("Authorization")=="Bearer test-key"
        if req.method=="POST":
            data=json.loads(req.content)
            body=base64.b64decode(data["content_base64"])
            digest=hashlib.sha256(body).hexdigest()
            self.rows.setdefault(digest,(data["filename"],body))
            if self.fail_after_put:return httpx.Response(503)
            return httpx.Response(201,json={"data":{"content_hash":digest}})
        if "q" in req.url.params:
            if self.fail_list:return httpx.Response(503)
            return httpx.Response(200,json={"data":{"artifacts":[{"filename":name,"content_hash":key,"size_bytes":len(body)} for key,(name,body) in self.rows.items() if req.url.params["q"] in name]}})
        digest=req.url.path.rsplit("/",1)[-1]
        if self.fail_read:return httpx.Response(410)
        if digest not in self.rows:return httpx.Response(404)
        return httpx.Response(200,json={"data":{"content_base64":base64.b64encode(self.rows[digest][1]).decode()}})


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory()
        self.root=Path(self.folder.name)
        self.fake=FakeArtifacts()
        self.client=MekoArtifacts("test-key","demo",httpx.MockTransport(self.fake.handler))
    def tearDown(self):self.folder.cleanup()
    def manager(self,name,key="sign-test"):
        return SnapshotManager(self.root/name,self.client,"buybuddy-test",key)
    def test_upload_readback_restore_and_dedup(self):
        m=self.manager("a.sqlite")
        m.initialize()
        app=create_app(m.path)
        with TestClient(app) as client:
            checkout=client.post("/api/checkout/simulate",json={"items":[{"product_id":"P-001","quantity":1}]}).json()
            case=client.post("/api/chat",json={"message":checkout["checkout_id"],"category":"finance"}).json()
            review=client.post("/api/review/"+case["ticket_id"],json={"approve":True,"verified":True}).json()
            self.assertTrue(review["ok"])
        s=m.sync(True);self.assertEqual(s["state"],"synced",s);self.assertEqual(len(self.fake.rows),1)
        again=m.sync(True);self.assertEqual(again["state"],"synced",again);self.assertEqual(len(self.fake.rows),1)
        restored=self.manager("b.sqlite")
        restored.initialize();self.assertTrue(restored.restored)
        app2=create_app(restored.path)
        with TestClient(app2) as client:
            self.assertEqual(client.get("/api/orders",params={"q":checkout["checkout_id"]}).json()["total"],1)
            self.assertEqual(client.get("/api/investigations").json()[0]["ticket_id"],case["ticket_id"])
            self.assertEqual(client.get("/api/memory").json()["records"][0]["resolution_id"],review["memory"]["resolution_id"])
            warm=client.post("/api/chat",json={"message":"BB-1002","category":"technical"}).json()
            self.assertEqual(warm["path"],"memory")
        self.assertTrue(self.fake.assert_auth)
    def test_failure_does_not_create_or_overwrite(self):
        m=self.manager("a.sqlite");m.initialize();create_app(m.path);self.assertEqual(m.sync(True)["state"],"synced")
        wrong=self.manager("wrong.sqlite","wrong")
        with self.assertRaises(SnapshotError):wrong.initialize()
        self.assertFalse(wrong.path.exists())
        self.fake.fail_read=True
        with self.assertRaises(SnapshotError):self.manager("missing.sqlite").initialize()
        self.assertFalse((self.root/"missing.sqlite").exists())
        self.fake.fail_read=False
        self.fake.fail_list=True
        self.assertEqual(m.sync(True)["state"],"error")
        self.assertTrue(m.path.exists())
    def test_concurrent_writer_protection_and_existing_file_not_replaced(self):
        a=self.manager("a.sqlite");a.initialize();create_app(a.path);a.sync(True)
        b=self.manager("b.sqlite");b.initialize()
        db=OperationalDB(b.path);db.simulate([{"product_id":"P-001","quantity":1}])
        self.assertEqual(b.sync(True)["state"],"synced")
        self.assertEqual(a.sync(True)["state"],"error")
        before=a.path.read_bytes();a.initialize();self.assertEqual(before,a.path.read_bytes());self.assertFalse(a.restored)
    def test_storage_endpoint_and_ui_config(self):
        m=self.manager("app.sqlite")
        with TestClient(create_app(m.path,snapshot_manager=m)) as client:
            self.assertTrue(client.get("/api/config").json()["snapshot_enabled"])
            data=client.post("/api/storage/sync").json();self.assertEqual(data["state"],"synced",data)
            self.assertEqual(client.get("/api/storage").json()["snapshots"],1)

    def test_immediate_writes_recover_without_manual_or_shutdown_sync(self):
        m=self.manager("immediate.sqlite")
        app=create_app(m.path,snapshot_manager=m)
        with TestClient(app) as client:
            self.assertTrue(client.get("/api/config").json()["immediate_backups"])
            def verified(response):
                data=response.json()
                self.assertEqual(data["backup"]["state"],"verified",data)
                self.assertTrue(data["backup"]["verified_at"])
                return data
            checkout=verified(client.post("/api/checkout/simulate",json={"items":[{"product_id":"P-001","quantity":1}]}))
            chat=verified(client.post("/api/chat",json={"message":checkout["checkout_id"],"category":"finance"}))
            feedback=verified(client.post("/api/chat",json={"message":"not helpful, human please","active_case":chat["case_id"],"active_ticket":chat["ticket_id"],"customer_view":True}))
            self.assertTrue(feedback["feedback_recorded"])
            review=verified(client.post("/api/review/"+chat["ticket_id"],json={"approve":True,"verified":True}))
            self.assertTrue(review["ok"])
            # Restore while the first instance is still alive, without manual sync.
            restored=self.manager("immediate-recovered.sqlite")
            restored.initialize()
            self.assertTrue(restored.restored)
            with TestClient(create_app(restored.path)) as recovered:
                self.assertEqual(recovered.get("/api/orders",params={"q":checkout["checkout_id"]}).json()["total"],1)
                item=recovered.get("/api/investigations").json()[0]
                self.assertEqual(item["ticket_id"],chat["ticket_id"])
                self.assertIn("human assistance",item["customer_feedback"])
                self.assertEqual(item["review_state"],"approved")
                self.assertEqual(recovered.get("/api/memory").json()["records"][0]["resolution_id"],review["memory"]["resolution_id"])
            before=len(self.fake.rows)
            verified(client.post("/api/chat",json={"message":"hello"}))
            self.assertEqual(len(self.fake.rows),before)

    def test_immediate_failure_reports_pending_and_retries_without_duplicate_checkout(self):
        m=self.manager("failure.sqlite")
        with TestClient(create_app(m.path,snapshot_manager=m)) as client:
            client.post("/api/storage/sync")
            self.fake.fail_after_put=True
            data=client.post("/api/checkout/simulate",json={"items":[{"product_id":"P-001","quantity":1}]}).json()
            self.assertEqual(data["backup"]["state"],"pending")
            self.assertIsNone(data["backup"]["verified_at"])
            self.assertEqual(client.get("/api/orders",params={"q":data["checkout_id"]}).json()["total"],1)
            count=len(self.fake.rows)
            self.fake.fail_after_put=False
            self.assertEqual(client.post("/api/storage/sync").json()["state"],"synced")
            self.assertEqual(len(self.fake.rows),count)
            restored=self.manager("failure-recovered.sqlite");restored.initialize()
            self.assertIsNotNone(OperationalDB(restored.path).resolve(data["checkout_id"]))

    def test_review_claim_requires_verified_backup(self):
        m=self.manager("review.sqlite")
        with TestClient(create_app(m.path,snapshot_manager=m)) as client:
            chat=client.post("/api/chat",json={"message":"BB-1001","category":"finance"}).json()
            self.fake.fail_list=True
            result=client.post("/api/review/"+chat["ticket_id"],json={"approve":True,"verified":True}).json()
            self.assertEqual(result["status"],"backup_pending")
            self.assertEqual(result["backup"]["state"],"pending")
            self.assertFalse(client.get("/api/memory").json()["records"])
            self.fake.fail_list=False
            result=client.post("/api/review/"+chat["ticket_id"],json={"approve":True,"verified":True}).json()
            self.assertTrue(result["ok"])
            self.assertEqual(result["backup"]["state"],"verified")

    def test_customer_account_and_repair_restore(self):
        m=self.manager("account-repair.sqlite")
        with TestClient(create_app(m.path,snapshot_manager=m)) as client:
            client.post("/api/customer/session")
            credentials={"username":"restore_user","password":"demo-only-password"}
            account=client.post("/api/customer/register",json=credentials).json()
            self.assertEqual(account["backup"]["state"],"verified",account)
            purchase=client.post("/api/customer/checkout",json={"items":[{"product_id":"P-001","quantity":1}],"outcome":"payment_issue","city":"Jaipur"}).json()
            self.assertEqual(purchase["backup"]["state"],"verified")
            repair=client.post("/api/customer/chat",json={"checkout_id":purchase["checkout_id"],"message":"Payment deducted but no order"}).json()
            self.assertTrue(repair["saved"],repair)
            self.assertEqual(repair["corrective_action"]["status"],"completed")
            recovered=self.manager("account-repair-recovered.sqlite")
            recovered.initialize()
            with TestClient(create_app(recovered.path)) as restored:
                self.assertEqual(restored.post("/api/customer/login",json=credentials).status_code,200)
                orders=restored.get("/api/customer/orders").json()["orders"]
                self.assertEqual(orders[0]["order_id"],repair["corrective_action"]["order_id"])
                self.assertEqual(len(orders[0]["payments"]),1)

    def test_new_support_action_receipts_restore(self):
        m=self.manager("support-actions.sqlite")
        credentials={"username":"restore_support"}
        with TestClient(create_app(m.path,snapshot_manager=m)) as client:
            client.post("/api/customer/session")
            self.assertEqual(client.post("/api/customer/register",json=credentials).status_code,200)
            p=client.post("/api/customer/checkout",json={"items":[{"product_id":"P-002","quantity":1}],"outcome":"refund_issue","city":"Jaipur"}).json()
            r=client.post("/api/customer/chat",json={"checkout_id":p["checkout_id"],"message":"Please reconcile my pending refund"}).json()
            self.assertTrue(r["saved"],r)
            self.assertEqual(r["corrective_action"]["type"],"reconcile_refund")
            recovered=self.manager("support-actions-recovered.sqlite");recovered.initialize()
            with TestClient(create_app(recovered.path)) as restored:
                self.assertEqual(restored.post("/api/customer/login",json=credentials).status_code,200)
                order=restored.get("/api/customer/orders").json()["orders"][0]
                self.assertEqual(order["refunds"][0]["settlement"],"CREDITED")
                self.assertEqual(order["destination_city"],"Jaipur")
                self.assertEqual(order["destination_tier"],"Tier 2")
                follow=restored.post("/api/customer/chat",json={"checkout_id":p["checkout_id"],"message":"What is the status?","ticket_id":r["ticket_id"]}).json()
                self.assertEqual(follow["kind"],"followup")
                self.assertIn("completed",follow["reply"])


    def test_mock_gateway_recovery_preserves_capture_and_corrected_order(self):
        m=self.manager("gateway.sqlite")
        credentials={"username":"gateway_restore"}
        with TestClient(create_app(m.path,snapshot_manager=m)) as client:
            client.post("/api/customer/session")
            self.assertEqual(client.post("/api/customer/register",json=credentials).status_code,200)
            quote=client.post("/api/customer/payment/quote",json={"items":[{"product_id":"P-002","quantity":1}],"outcome":"payment_issue","city":"Jaipur"}).json()
            paid=client.post("/api/customer/payment/confirm",json={"payment_token":quote["payment_token"],"method":"upi"}).json()
            self.assertEqual(paid["gateway_status"],"CAPTURED")
            self.assertEqual(paid["backup"]["state"],"verified")
            result=client.post("/api/customer/chat",json={"checkout_id":paid["checkout_id"],"message":"I paid but my order shows payment failed"}).json()
            self.assertTrue(result["saved"])
            self.assertEqual(result["corrective_action"]["type"],"restore_paid_order")
            recovered=self.manager("gateway-recovered.sqlite");recovered.initialize()
            app2=create_app(recovered.path)
            with TestClient(app2) as restored:
                self.assertEqual(restored.post("/api/customer/login",json=credentials).status_code,200)
                order=restored.get("/api/customer/orders").json()["orders"][0]
                self.assertEqual(order["order_id"],result["corrective_action"]["order_id"])
                self.assertEqual(order["payments"][0]["status"],"CAPTURED")
                with app2.state.engine.operational.connect(True) as db:
                    row=db.execute("SELECT gateway_id,status,amount FROM gateway_transactions WHERE checkout_id=?",(paid["checkout_id"],)).fetchone()
                    self.assertEqual((row["gateway_id"],row["status"],row["amount"]),(paid["gateway_reference"],"CAPTURED",4299))

    def test_retention_budget_preserves_all_prior_snapshots(self):
        from buybuddy.snapshots import MAX_ARTIFACT,MAX_NAMESPACE_BYTES,RESERVED_SNAPSHOTS
        m=self.manager("retention.sqlite");m.initialize();create_app(m.path)
        self.assertEqual(m.sync(True)["state"],"synced")
        first=m.last_hash
        # Snapshot counts alone no longer block a small namespace at the old 35 cap.
        m.snapshot_count=36;m.snapshot_bytes=36*100_000
        self.assertTrue(m.can_accept_guest_write())
        m.snapshot_bytes=MAX_NAMESPACE_BYTES-RESERVED_SNAPSHOTS*MAX_ARTIFACT
        self.assertFalse(m.can_accept_guest_write())
        self.assertIn(first,self.fake.rows)
        restored=self.manager("retained.sqlite")
        restored.initialize()
        self.assertTrue(restored.restored)
