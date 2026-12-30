"""Contract tests; any shaped Meko report here is explicitly a unit-test fixture."""
import asyncio
import copy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from fastapi.testclient import TestClient
from buybuddy.app import create_app
from buybuddy.benchmark_contract import manifest,summary,validate,sign,GROUPS
from scripts.verify_architecture_meko import GROUPS as ORIGINAL
from scripts.verify_existing60 import run,RetrievalOnlyMeko,provider_config,TestFailure

class BackupStub:
    def initialize(self):pass
    def sync(self,*args):return {"state":"synced","last_verified_at":"test"}

class Existing60Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.dict(os.environ,{"LLM_API_KEY":""}):
            cls.local=asyncio.run(run("local"))
        # Unit-test fixture only: does not claim remote verification and is never published.
        cls.fake=copy.deepcopy(cls.local);cls.fake.update(mode="meko",scope="existing_datapack_retrieval_only",source_commit="a"*40,workflow_run="123")
        for row in cls.fake["rows"]:
            if row["path"]=="first_time":row.update(tokens=8,llm_status="ok")
        cls.fake["summary"]=summary(cls.fake["rows"])

    def test_original_tickets_and_extra_cohorts(self):
        self.assertEqual(GROUPS,ORIGINAL)
        self.assertEqual(len(manifest()),60)
        self.assertEqual(self.local["summary"]["cohorts"],{"original":36,"finance":6,"technical":6,"logistics":6,"cross_agent":6})
        self.assertEqual(self.local["summary"]["complete_journeys"],2)
        with self.assertRaises(ValueError):validate(self.local)

    def test_allowlist_and_config_fail_closed(self):
        with patch.dict(os.environ,{},clear=True):
            with self.assertRaises(TestFailure):provider_config()
        provider=RetrievalOnlyMeko("https://mcp.mekodata.ai/mcp","fake","current")
        for call in (provider.add({},None,None),provider.promote("fake"),provider.call(None,"memory_add",{}),provider.call(None,"memory_delete",{})):
            with self.assertRaises(TestFailure):asyncio.run(call)
        self.assertEqual(provider.calls,0)

    def test_report_rejects_false_completion_and_xsha(self):
        validate(self.fake,"a"*40,"123")
        for k in ("rows","summary","scope","source_commit"):
            bad=copy.deepcopy(self.fake)
            bad[k]={"rows":bad["rows"][:-1],"summary":{},"scope":"local","source_commit":"b"*40}[k]
            with self.assertRaises(ValueError):validate(bad,"a"*40,"123")
        bad=copy.deepcopy(self.fake);bad["rows"][0]["learning_fingerprint"]="private-provider-data"
        with self.assertRaises(ValueError):validate(bad)

    def test_dashboard_publish_signed_append_only_and_private(self):
        with tempfile.TemporaryDirectory() as temp,patch.dict(os.environ,{"MEMORY_MODE":"meko","MEKO_API_KEY":"mock-meko-key","REVIEW_TOKEN":"mock-review-token","RENDER_GIT_COMMIT":"a"*40,"LLM_API_KEY":""}):
            app=create_app(Path(temp)/"report.sqlite",memory=SimpleNamespace(mode="meko"),snapshot_manager=BackupStub())
            c=TestClient(app);hdr={"X-Review-Token":"mock-review-token"};url="/api/benchmark/verified60"
            self.assertEqual(c.get(url).status_code,403)
            self.assertFalse(c.get(url,headers=hdr).json()["available"])
            self.assertEqual(c.post(url,headers=hdr,json={"report":self.fake,"signature":"invalid"}).status_code,400)
            body={"report":self.fake,"signature":sign(self.fake,"mock-meko-key")}
            self.assertEqual(c.post(url,json=body).status_code,403)
            self.assertEqual(c.post(url,headers=hdr,json=body).json()["backup"]["state"],"verified")
            self.assertEqual(c.get(url,headers=hdr).json()["report"],self.fake)
            self.assertEqual(c.post(url,headers=hdr,json=body).status_code,200)
            changed=copy.deepcopy(self.fake);changed["rows"][0]["elapsed_ms"]+=10;changed["summary"]=summary(changed["rows"])
            self.assertEqual(c.post(url,headers=hdr,json={"report":changed,"signature":sign(changed,"mock-meko-key")}).status_code,409)
            self.assertEqual(c.get(url,headers=hdr).json()["report"],self.fake)
            with app.state.engine.store.connect() as db:
                self.assertEqual(db.execute("SELECT count(*) FROM op_meta WHERE key LIKE 'buybuddy_benchmark60:%'").fetchone()[0],1)
            c.close()
