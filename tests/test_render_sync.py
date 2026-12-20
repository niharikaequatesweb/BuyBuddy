import contextlib
import io
import os
import unittest
from unittest.mock import patch
from scripts import sync_render_secrets as sync

class RenderSyncTests(unittest.TestCase):
    def setUp(self):
        self.env={"GITHUB_REPOSITORY":"niharikaequatesweb/BuyBuddy","GITHUB_REF":"refs/heads/feature_niharika",
                  **{name:"synthetic-value-"+name for name in ("RENDER_API_KEY",*sync.SECRET_NAMES)}}
        self.service={**sync.EXPECTED,"id":sync.SERVICE,"serviceDetails":{"plan":"free"}}

    def test_precise_service_only_and_no_secret_output(self):
        log=io.StringIO()
        with patch.dict(os.environ,self.env,clear=True),patch.object(sync,"call",side_effect=[self.service]+[None]*20) as call,contextlib.redirect_stdout(log):
            sync.main()
        self.assertEqual(call.call_args_list[0].args,("GET",""))
        self.assertEqual(call.call_args_list[-1].args,("PUT","/env-vars/MEMORY_MODE",{"value":"meko"}))
        for name in sync.SECRET_NAMES:
            self.assertIn(("PUT","/env-vars/"+name,{"value":self.env[name]}),[x.args for x in call.call_args_list])
            self.assertNotIn(self.env[name],log.getvalue())
        self.assertNotIn(self.env["RENDER_API_KEY"],log.getvalue())
    def test_wrong_plan_and_missing_key_fail_before_writes(self):
        with patch.dict(os.environ,self.env,clear=True),patch.object(sync,"call",return_value={**self.service,"serviceDetails":{"plan":"starter"}}) as call:
            with self.assertRaises(SystemExit):sync.main()
            self.assertEqual(call.call_count,1)
        with patch.dict(os.environ,{**self.env,"RENDER_API_KEY":""},clear=True),patch.object(sync,"call") as call:
            with self.assertRaises(SystemExit):sync.main()
            call.assert_not_called()
