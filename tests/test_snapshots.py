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
    def handler(self,req):
        self.assert_auth=req.headers.get("Authorization")=="Bearer test-key"
        if req.method=="POST":
            data=json.loads(req.content)
            body=base64.b64decode(data["content_base64"])
            digest=hashlib.sha256(body).hexdigest()
            self.rows.setdefault(digest,(data["filename"],body))
            return httpx.Response(201,json={"data":{"content_hash":digest}})
        if "q" in req.url.params:
            if self.fail_list:return httpx.Response(503)
            return httpx.Response(200,json={"data":{"artifacts":[{"filename":name,"content_hash":key} for key,(name,body) in self.rows.items() if req.url.params["q"] in name]}})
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
