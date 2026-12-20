import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from buybuddy.app import create_app
from buybuddy.cases import CASES

class OperationalTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.env=patch.dict(os.environ,{'MEMORY_MODE':'local','LLM_API_KEY':'','REVIEW_TOKEN':''})
        self.env.start()
        self.path=Path(self.tmp.name)/'demo.sqlite3'
        self.app=create_app(self.path)
        self.client=TestClient(self.app)
        self.db=self.app.state.engine.operational
    def tearDown(self):
        self.client.close();self.env.stop();self.tmp.cleanup()
    def chat(self,ref):
        r=self.client.post('/api/chat',json={'message':ref})
        self.assertEqual(r.status_code,200,r.text)
        return r.json()
    def create(self):
        response=self.client.post('/api/checkout/simulate',json={'items':[{'product_id':'P-001','quantity':2},{'product_id':'P-004','quantity':1}]})
        self.assertEqual(response.status_code,200,response.text)
        return response.json()
    def test_seed_counts_and_integrity(self):
        counts=self.db.counts()
        self.assertEqual(counts['customers'],200);self.assertEqual(counts['products'],50)
        self.assertEqual(counts['checkouts'],1000);self.assertEqual(counts['support_tickets'],300)
        self.assertLess(counts['orders'],counts['checkouts'])
        with self.db.connect(True) as db:
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])
            self.assertEqual(db.execute('SELECT COUNT(*) FROM checkouts c WHERE amount!=(SELECT SUM(quantity*unit_price) FROM checkout_items WHERE checkout_id=c.checkout_id)').fetchone()[0],0)
            with self.assertRaises(sqlite3.OperationalError):db.execute('DELETE FROM orders')
        self.assertEqual(create_app(self.path).state.engine.operational.counts(),counts)
    def test_all_scenarios_grounded(self):
        for ref,template in CASES.items():
            with self.subTest(ref=ref):
                case,result=self.db.grounded_case(ref,template)
                self.assertTrue(result['valid']);self.assertEqual(case.conditions,template.conditions)
                self.assertTrue(all(result['by_agent'][a]['facts'] for a in ('technical','finance','logistics')))
    def test_checkout_uses_db_prices_unique_ref_and_no_order(self):
        d=self.create();d2=self.create()
        self.assertEqual(d['amount'],2499*2+1899);self.assertIsNone(d['order_id'])
        self.assertNotEqual(d['checkout_id'],d2['checkout_id'])
        data=self.chat(d['checkout_id'])
        self.assertEqual(data['case_id'],d['checkout_id']);self.assertEqual(data['path'],'first_time')
        self.assertIn('INR 6,897',data['reply'])
        self.assertEqual(data['operational']['record']['amount'],6897)
        self.assertIsNone(data['operational']['record']['order_id'])
        self.assertTrue(any('Read-only SQLite' in e['action'] for e in data['events']))
        # No fixed BB-1001 amount for a dynamic cart, and no stock is consumed.
        self.assertEqual(self.db.counts()['checkouts'],1002)
        self.assertEqual(self.db.counts()['orders'],806)
        self.assertEqual(self.db.resolve(d['checkout_id'])['amount'],6897)
        self.assertEqual(create_app(self.path).state.engine.operational.resolve(d['checkout_id'])['amount'],6897)
    def test_dynamic_review_and_repeat_reuse(self):
        first=self.create();cold=self.chat(first['checkout_id'])
        review=self.client.post('/api/review/'+cold['ticket_id'],json={'approve':True,'verified':True}).json()
        self.assertTrue(review['ok'],review)
        warm=self.chat(self.create()['checkout_id'])
        self.assertEqual(warm['path'],'memory')
        self.assertEqual(warm['memory']['resolution_id'],review['memory']['resolution_id'])
    def test_changed_data_blocks_memory_and_review(self):
        cold=self.chat('BB-1001')
        with self.db.connect() as db:
            db.execute("UPDATE payments SET status='FAILED' WHERE checkout_id=?",(cold['operational']['record']['checkout_id'],))
        blocked=self.client.post('/api/review/'+cold['ticket_id'],json={'approve':True,'verified':True}).json()
        self.assertFalse(blocked['ok'])
        self.assertEqual(self.chat('BB-1001')['path'],'retrieval_error')
        self.assertEqual(self.client.get('/api/memory').json()['records'],[])
    def test_orders_search_and_unknown_ref(self):
        d=self.client.get('/api/orders',params={'q':'BB-7001','limit':10}).json()
        self.assertEqual(d['total'],1)
        ref=d['records'][0]['order_id']
        r=self.chat(ref)
        self.assertEqual(r['metrics']['issue'],'paid_order_unshipped')
        self.assertEqual(r['operational']['record']['order_id'],ref)
        self.assertEqual({e['agent'] for e in r['events'] if e.get('data_source')=='sqlite'},{'finance','technical','logistics'})
        self.assertEqual(self.chat('ORD-99999')['kind'],'clarification')
        self.assertEqual(self.client.get('/api/orders',params={'q':"' OR 1=1 --"}).json()['total'],0)
        self.assertEqual(self.client.get('/api/orders',params={'limit':1000}).status_code,422)
    def test_cart_validation_and_customer_view(self):
        for items in ([{'product_id':'NOPE','quantity':1}],[{'product_id':'P-001','quantity':0}],[{'product_id':'P-001','quantity':1,'price':1}]):
            self.assertIn(self.client.post('/api/checkout/simulate',json={'items':items}).status_code,(400,422))
        self.assertEqual(self.db.counts()['checkouts'],1000)
        r=self.client.post('/api/chat',json={'message':'BB-7001','customer_view':True}).json()
        self.assertNotIn('operational',r);self.assertNotIn('evidence',r)
        with patch.dict(os.environ,{'REVIEW_TOKEN':'test-token'}):
            self.assertEqual(self.client.post('/api/checkout/simulate',json={'items':[{'product_id':'P-001','quantity':1}]}).status_code,403)
