import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts.verify_architecture_meko import test_datapack, Failure
from scripts.deploy_architecture import assert_report, row_manifest, contains_baseline

class ReleaseTests(unittest.TestCase):
    def test_missing_or_live_test_pack_rejected_before_provider_calls(self):
        with patch.dict(os.environ,{},clear=True):
            with self.assertRaises(Failure):test_datapack()
        with patch.dict(os.environ,{"MEKO_PRODUCTION_DATAPACK_ID":"same","MEKO_TEST_DATAPACK_ID":"same",
                                    "MEKO_TEST_FREE_QUOTA_CONFIRMED":"true"},clear=True):
            with self.assertRaises(Failure):test_datapack()
        with patch.dict(os.environ,{"MEKO_PRODUCTION_DATAPACK_ID":"live","MEKO_TEST_DATAPACK_ID":"test"},clear=True):
            with self.assertRaises(Failure):test_datapack()
        with patch.dict(os.environ,{"MEKO_PRODUCTION_DATAPACK_ID":"live","MEKO_TEST_DATAPACK_ID":"test",
                "MEKO_TEST_FREE_QUOTA_CONFIRMED":"true","MEKO_SNAPSHOT_ENABLED":"false",
                "MEKO_API_KEY":"fake","LLM_API_KEY":"fake","MEKO_URL":"https://mcp.mekodata.ai/mcp",
                "LLM_BASE_URL":"https://api.groq.com/openai/v1"},clear=True):
            self.assertEqual(test_datapack(),"test")

    def test_report_requires_exact_verified_real_meko_run(self):
        sha="a"*40
        cold=[{"ticket":f"cold-{i}","phase":"initial","path":"first_time","llm_status":"ok","tokens":12,
               "learning_state":"newly_stored","action_completed":i<4} for i in range(15)]
        warm=[{"ticket":f"warm-{i}","phase":"repeat","path":"memory","match_exact":True,"tokens":0,
               "action_completed":i<8,"cross_agent":i==0} for i in range(21)]
        report={"mode":"meko","scope":"dedicated_test_datapack","architecture_contract":"BuyBuddy/decision-v1",
                "source_commit":sha,"workflow_run":"42","complete":True,"rows":cold+warm,
                "summary":{"initial_memory_hits":0,"new_learnings":15}}
        assert_report(report,sha,"42")
        for bad in (dict(report,mode="local"),dict(report,source_commit="b"*40),dict(report,rows=cold)):
            with self.assertRaises(RuntimeError):assert_report(bad,sha,"42")

    def test_data_manifest_detects_loss_or_mutation_but_allows_additions(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/"test.sqlite"
            with sqlite3.connect(p) as db:
                db.execute("CREATE TABLE synthetic (id INTEGER PRIMARY KEY, value TEXT)")
                db.execute("INSERT INTO synthetic VALUES (1,'preserve')")
            before=row_manifest(p)
            with sqlite3.connect(p) as db:db.execute("INSERT INTO synthetic VALUES (2,'new')")
            self.assertTrue(contains_baseline(before,row_manifest(p)))
            with sqlite3.connect(p) as db:db.execute("UPDATE synthetic SET value='changed' WHERE id=1")
            self.assertFalse(contains_baseline(before,row_manifest(p)))
            with sqlite3.connect(p) as db:db.execute("DELETE FROM synthetic WHERE id=1")
            self.assertFalse(contains_baseline(before,row_manifest(p)))
