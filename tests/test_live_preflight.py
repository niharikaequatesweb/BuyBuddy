import os
import unittest
from unittest.mock import patch,AsyncMock
from scripts.verify_live import verify

class LivePreflightTest(unittest.IsolatedAsyncioTestCase):
    async def test_second_cold_failure_stops_all_writes(self):
        env={"MEMORY_MODE":"meko","MEKO_API_KEY":"test","MEKO_DATAPACK_ID":"test","LLM_API_KEY":"test","REVIEW_TOKEN":"test"}
        cold={"path":"first_time","llm":{"status":"ok"},"events":[{"agent":"finance"},{"agent":"technical"}]}
        fail={"path":"first_time","llm":{"status":"error","diagnostic":"model_not_listed"}}
        with patch.dict(os.environ,env), patch("scripts.verify_live.MekoMemory") as memory, patch("scripts.verify_live.Engine") as engine:
            memory.return_value.check=AsyncMock(return_value={"ok":True})
            engine.return_value.chat=AsyncMock(side_effect=[cold,fail])
            engine.return_value.review=AsyncMock()
            with self.assertRaises(SystemExit):
                await verify(True)
            engine.return_value.review.assert_not_awaited()

    async def test_uncertain_first_learning_not_rewritten(self):
        env={"MEMORY_MODE":"meko","MEKO_API_KEY":"test","MEKO_DATAPACK_ID":"test","LLM_API_KEY":"test","REVIEW_TOKEN":"test"}
        with patch.dict(os.environ,env), patch("scripts.verify_live.MekoMemory") as memory, patch("scripts.verify_live.Engine") as engine:
            memory.return_value.check=AsyncMock(return_value={"ok":True})
            engine.return_value.chat=AsyncMock(return_value={"path":"first_time","memory":None})
            engine.return_value.review=AsyncMock()
            with self.assertRaises(SystemExit):
                await verify(True,resume=True)
            engine.return_value.review.assert_not_awaited()
