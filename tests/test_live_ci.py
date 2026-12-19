import json
import unittest
from scripts.verify_live_ci import PAIRS, safe_report

def report():
    return {"mode":"live_meko", "results":[
        dict(cold_case=a,warm_case=b,recipient=r,agents=agents,cold_ms=12.5,warm_ms=2,
             cold_tokens=100,warm_tokens=0,escalation_required=True,
             learning_id="private-id",provider_ref="private-ref")
        for a,b,r,agents in PAIRS]}

class SafeReportTest(unittest.TestCase):
    def test_only_allowlisted_metrics(self):
        rows=safe_report(json.dumps(report(),indent=2))
        self.assertEqual(len(rows),2)
        self.assertNotIn("private",json.dumps(rows))
        self.assertEqual(rows[0]["cold_ms"],12.5)

    def test_missing_pairs_rejected(self):
        data=report()
        data["results"].pop()
        with self.assertRaises(ValueError):safe_report(json.dumps(data,indent=2))

    def test_non_numeric_and_wrong_agent_rejected(self):
        for key,value in [("cold_ms","secret"),("cold_tokens",True),("recipient","unexpected"),("warm_ms",float("nan"))]:
            data=report()
            data["results"][0][key]=value
            with self.assertRaises(ValueError):safe_report(json.dumps(data,indent=2))

    def test_missing_provider_usage_not_invented(self):
        data=report()
        data["results"][0]["cold_tokens"]=None
        self.assertIsNone(safe_report(json.dumps(data,indent=2))[0]["cold_tokens"])

    def test_resume_no_invented_cold_measurements(self):
        data=report()
        data["results"][0].update(reused_existing=True,agents=["finance"],cold_ms=None,cold_tokens=None)
        self.assertIsNone(safe_report(json.dumps(data,indent=2),resume=True)[0]["cold_ms"])
        data["results"][0]["cold_ms"]=99
        with self.assertRaises(ValueError):safe_report(json.dumps(data,indent=2),resume=True)
