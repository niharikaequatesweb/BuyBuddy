"""Dev's synthetic ticket coverage, adapted to the shared BuyBuddy engine."""
import os
import tempfile
import unittest
from collections import defaultdict
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from buybuddy.app import create_app
from buybuddy.cases import CASES, TECH_METADATA, PLAYBOOKS, NEXT_STEPS, is_applicable, learning_for

class TechnicalFixtureTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.env=patch.dict(os.environ,{"MEMORY_MODE":"local","LLM_API_KEY":"","REVIEW_TOKEN":""})
        self.env.start()
        self.client=TestClient(create_app(Path(self.tmp.name)/"test.sqlite3"))
    def tearDown(self):
        self.client.close();self.env.stop();self.tmp.cleanup()
    def chat(self,message):
        r=self.client.post('/api/chat',json={'message':message});self.assertEqual(r.status_code,200,r.text);return r.json()
    def test_catalog_and_all_32_fixtures(self):
        catalog=self.client.get('/api/cases').json()
        self.assertEqual(len(catalog),45)
        self.assertEqual(len(TECH_METADATA),32)
        self.assertEqual(len({x['source_id'] for x in TECH_METADATA.values()}),32)
        for cid,metadata in TECH_METADATA.items():
            with self.subTest(cid=cid):
                case=CASES[cid]
                self.assertIn(case.issue,PLAYBOOKS);self.assertIn(case.issue,NEXT_STEPS)
                self.assertTrue(is_applicable(learning_for(case,case.agent,'test'),case))
                result=self.chat(metadata['example']+' '+cid)
                self.assertEqual(result['case_id'],cid);self.assertEqual(result['path'],'first_time')
                self.assertIsNone(result['metrics']['tokens'])
                self.assertEqual(result['human_required'],not case.verified)
                self.assertTrue(result['synthetic'])
    def test_approved_memory_reuse_for_each_issue(self):
        groups=defaultdict(list)
        for cid in TECH_METADATA:groups[CASES[cid].issue].append(cid)
        for issue, ids in groups.items():
            with self.subTest(issue=issue):
                cold=self.chat(ids[0]);self.assertEqual(cold['path'],'first_time')
                review_url='/api/review/'+cold['ticket_id']
                self.assertFalse(self.client.post(review_url,json={'approve':True,'verified':False}).json()['ok'])
                approved=self.client.post(review_url,json={'approve':True,'verified':True}).json();self.assertTrue(approved['ok'])
                warm=self.chat(ids[1]);self.assertEqual(warm['path'],'memory')
                self.assertEqual(warm['memory']['resolution_id'],approved['memory']['resolution_id'])
                self.assertEqual(warm['metrics']['tokens'],0)
                self.assertEqual(warm['human_required'],not CASES[ids[1]].verified)
    def test_natural_language_technical_routing(self):
        for text, issue in [('Coupon shows 502','checkout_502'),('I never received my OTP','auth_otp'),('My cart disappeared','cart_stale'),('iPhone app crashes','app_crash_ios'),('Product search timed out','api_timeout_search'),('SSO SAML invalid assertion','sso_saml_error'),('order webhook failed','webhook_order_sync')]:
            with self.subTest(text=text):
                r=self.chat(text);self.assertEqual(r['metrics']['issue'],issue)
    def test_secure_customer_projection(self):
        result=self.client.post('/api/chat',json={'message':'BB-8007','customer_view':True}).json()
        self.assertNotIn('evidence',result);self.assertNotIn('memory',result);self.assertNotIn('metrics',result)
