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

    def test_natural_language_context_and_human_learning(self):
        cold=self.chat("My bank charged me twice")
        self.assertEqual(cold["case_id"],"BB-2001")
        self.assertGreater(cold["events"][0]["policy_hits"],0)
        self.assertIn("local policy: Finance",cold["events"][0]["policy_refs"])
        follow=self.client.post("/api/chat",json={"message":"What next?","active_case":"BB-2001","customer_view":True}).json()
        self.assertTrue(follow["followup"])
        self.assertNotIn("events",follow)
        self.assertNotIn("memory",follow)
        self.assertNotIn("metrics",follow)
        self.assertFalse(self.approve(cold,False)["ok"])
        note="Confirm both captured records before manual review."
        r=self.client.post("/api/review/"+cold["ticket_id"],json={"approve":True,"verified":True,"next_step":1,"review_note":note}).json()
        self.assertEqual(r["status"],"approved")
        warm=self.chat("Double charge BB-2002")
        self.assertEqual(warm["memory"]["review_note"],note)
        self.assertIn("human refund-eligibility review",warm["reply"])
        self.assertTrue(warm["human_required"])
        self.assertEqual(self.client.get("/api/memory").json()["records"][0]["review_note"],note)

    def test_backend_verification_and_employee_access(self):
        case=self.chat("Payment BB-1001")
        self.assertFalse(self.approve(case,False)["ok"])
        with patch.dict(os.environ,{"REVIEW_TOKEN":"test-review-token"}):
            for path in ("/api/investigations","/api/metrics","/api/memory"):
                self.assertEqual(self.client.get(path).status_code,403)
                self.assertEqual(self.client.get(path,headers={"X-Review-Token":"test-review-token"}).status_code,200)
            self.assertEqual(self.client.post("/api/review/"+case["ticket_id"],json={"approve":True,"verified":True}).status_code,403)
            public=self.client.post("/api/chat",json={"message":"Refund status BB-4001"}).json()
            self.assertNotIn("evidence",public)
            self.assertEqual(self.client.post("/api/check").status_code,403)
        self.assertFalse(self.client.post("/api/review/"+case["ticket_id"],json={"approve":True,"verified":True,"next_step":9}).json()["ok"])
        self.assertFalse(self.client.post("/api/review/"+case["ticket_id"],json={"approve":True,"verified":True,"review_note":"secret 123456"}).json()["ok"])

    def test_model_choice_changes_safe_guidance(self):
        from unittest.mock import AsyncMock
        with patch("buybuddy.engine.investigate",new=AsyncMock(return_value={"used":True,"status":"ok","tokens":42,"summary":"safe","choice":1})):
            case=self.chat("My refund is pending")
        self.assertIn("Wait for verified settlement",case["reply"])
        self.assertEqual(case["metrics"]["tokens"],42)

    def test_customer_charge_discrepancy_and_feedback_no_duplicate_investigation(self):
        c=self.chat("I was charged THRICE for my purchase. BB-2001")
        self.assertIn("You reported being charged 3 times",c["reply"])
        self.assertIn("only two",c["reply"])
        self.assertIn("unverified",c["reply"])
        self.assertTrue(c["human_required"])
        count=len(self.client.get("/api/metrics").json()["runs"])
        f=self.client.post("/api/chat",json={"message":"NOT HELPFUL","active_case":c["case_id"],"active_ticket":c["ticket_id"],"customer_view":True}).json()
        self.assertTrue(f["feedback_recorded"])
        self.assertIn("reported 3 charges",f["reply"])
        self.assertIn("pending or completed",f["reply"])
        self.assertEqual(count,len(self.client.get("/api/metrics").json()["runs"]))
        self.assertIn("further human assistance",self.client.get("/api/investigations").json()[0]["customer_feedback"])
        self.assertIn("completion time",self.client.post("/api/chat",json={"message":"How long?","active_case":c["case_id"],"active_ticket":c["ticket_id"]}).json()["reply"])

    def test_three_agent_collaboration_and_logistics_memory_reuse(self):
        c=self.chat("I paid and my order is confirmed but not dispatched. BB-7001")
        self.assertEqual(c["path"],"first_time")
        self.assertEqual({e["agent"] for e in c["events"]},{"finance","technical","logistics"})
        self.assertTrue(c["human_required"])
        self.assertTrue(self.approve(c)["ok"])
        w=self.chat("Paid order isn't shipped BB-7002","logistics")
        self.assertEqual(w["path"],"memory")
        self.assertEqual(w["memory"]["source_agent"],"finance")
        self.assertEqual(w["agent"],"logistics")
        self.assertTrue(w["human_required"])
        self.assertEqual(w["metrics"]["tokens"],0)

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

