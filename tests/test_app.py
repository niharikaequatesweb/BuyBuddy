import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from buybuddy.app import create_app
from buybuddy.memory import extract_records, MARKER, result_payload, SearchResult
from buybuddy.cases import is_applicable, learning_for, CASES
import json
from types import SimpleNamespace

class AppTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.env=patch.dict(os.environ,{"MEMORY_MODE":"local","LLM_API_KEY":""})
        self.env.start()
        self.client=TestClient(create_app(Path(self.tmp.name)/"state.db"))
    def tearDown(self):
        self.client.close();self.env.stop();self.tmp.cleanup()
    def chat(self,message,category=None):
        response=self.client.post("/api/chat",json={"message":message,"category":category})
        self.assertEqual(response.status_code,200,response.text)
        return response.json()
    def approve(self,result,verified=True):
        return self.client.post("/api/review/"+result["ticket_id"],json={"approve":True,"verified":verified}).json()
    def test_cold_approve_warm_distinct_agents(self):
        cold=self.chat("My payment went through but no order BB-1001","finance")
        self.assertEqual(cold["path"],"first_time")
        self.assertEqual(cold["events"][0]["status"],"miss")
        self.assertEqual(cold["collaboration"],"technical")
        self.assertIsNone(cold["metrics"]["tokens"])
        self.assertTrue(cold["review_pending"])
        self.assertEqual(self.approve(cold)["status"],"approved")
        self.assertEqual(self.approve(cold)["status"],"approved")
        warm=self.chat("App checkout missing order BB-1002","technical")
        self.assertEqual(warm["path"],"memory")
        self.assertEqual(warm["agent"],"technical")
        self.assertEqual(warm["memory"]["source_agent"],"finance")
        self.assertEqual(warm["metrics"]["tokens"],0)
        self.assertFalse(warm["review_pending"])
        self.assertEqual(self.client.get("/api/metrics").json()["summary"]["memory"]["count"],1)
        guard=self.chat("Order exists BB-1003","technical")
        self.assertEqual(guard["path"],"first_time")
        self.assertIsNone(guard["memory"])
    def test_human_approval_and_no_refund_promise(self):
        case=self.chat("Charge duplicated BB-2001")
        self.assertTrue(case["human_required"])
        self.assertFalse(case["metrics"]["resolved"])
        self.assertFalse(self.approve(case,False)["ok"])
        self.assertTrue(self.approve(case)["ok"])
        warm=self.chat("Double charge BB-2002")
        self.assertEqual(warm["path"],"memory")
        self.assertTrue(warm["human_required"])
        self.assertTrue(warm["review_pending"])
        self.assertEqual(self.approve(warm)["status"],"approved_existing")
        self.assertIn("No refund",case["reply"])
    def test_logistics_and_bad_input(self):
        logistics=self.chat("parcel overdue BB-3001","finance")
        self.assertEqual(logistics["agent"],"logistics")
        self.assertEqual(self.chat("hello")["kind"],"clarification")
        self.assertEqual(self.client.post("/api/chat",json={"message":""}).status_code,422)
        self.assertEqual(self.client.get("/").status_code,200)
    def test_rejected_case_stays_cold(self):
        case=self.chat("payment BB-1001")
        self.assertTrue(self.client.post("/api/review/"+case["ticket_id"],json={"approve":False}).json()["ok"])
        self.assertEqual(self.chat("checkout BB-1002")["path"],"first_time")
    def test_finance_workflows_and_persisted_inbox(self):
        refund=self.chat("Refund pending BB-4001")
        self.assertEqual(refund["agent"],"finance")
        self.assertIn("awaiting settlement",refund["reply"])
        self.assertEqual(self.approve(refund)["status"],"approved")
        repeat=self.chat("Refund not received BB-4002")
        self.assertEqual(repeat["path"],"memory")
        failed=self.chat("Payment failed BB-5001")
        self.assertIn("no captured charge",failed["reply"])
        dispute=self.chat("Unrecognized payment BB-6001")
        self.assertTrue(dispute["human_required"])
        self.assertFalse(self.approve(dispute,False)["ok"])
        rows=self.client.get("/api/investigations").json()
        self.assertEqual(len(rows),4)
        self.assertEqual(rows[0]["ticket_id"],dispute["ticket_id"])
        self.assertEqual(rows[0]["review_state"],"pending")
        self.assertEqual(rows[-1]["review_state"],"approved")

    def test_malformed_and_stale_records(self):
        good=learning_for(CASES["BB-1001"],"finance","t1")
        self.assertTrue(is_applicable(good,CASES["BB-1002"]))
        self.assertFalse(is_applicable({**good,"conditions":None},CASES["BB-1002"]))
        self.assertFalse(is_applicable({**good,"policy_version":"old"},CASES["BB-1002"]))
        self.assertFalse(is_applicable(good,CASES["BB-1003"]))
        records=extract_records([{"id":"meko-id","text":MARKER+json.dumps(good)}])
        self.assertEqual(records[0]["provider_ref"],"meko-id")
        self.assertEqual(extract_records([{"text":"Approved generic text"}]),[])
        with self.assertRaises(RuntimeError): result_payload(SimpleNamespace(isError=True))
    def test_retrieval_error_never_fake_memory_miss(self):
        class Failed:
            mode="local"
            async def search(self,*a):return SearchResult(status="error",error="synthetic failure")
        with TestClient(create_app(Path(self.tmp.name)/"failed.db",Failed())) as client:
            data=client.post("/api/chat",json={"message":"Payment BB-1001"}).json()
            self.assertEqual(data["path"],"retrieval_error")
            self.assertFalse(data["review_pending"])
            self.assertEqual(data["llm"]["status"],"skipped")

if __name__=="__main__":unittest.main()

