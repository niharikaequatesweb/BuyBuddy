import json
import os
import unittest
from unittest.mock import patch
import httpx
from buybuddy.cases import CASES
from buybuddy.llm import investigate

class ProviderTest(unittest.IsolatedAsyncioTestCase):
    async def call(self, code, body):
        observed={}
        def handler(request):
            observed.update(json.loads(request.content))
            return httpx.Response(code,json=body)
        actual=httpx.AsyncClient
        with patch.dict(os.environ,{"LLM_BASE_URL":"https://api.groq.com/openai/v1","LLM_MODEL":"openai/gpt-oss-20b","LLM_API_KEY":"synthetic-test-key"}), patch("buybuddy.llm.httpx.AsyncClient",side_effect=lambda **kw: actual(transport=httpx.MockTransport(handler),**kw)):
            result=await investigate(CASES["BB-1001"])
        return result,observed

    async def test_json_mode_and_evidence(self):
        result,request=await self.call(200,{"choices":[{"message":{"content":'{"choice":0,"evidence":[0]}'}}],"usage":{"total_tokens":22}})
        self.assertEqual(result["status"],"ok")
        self.assertEqual(result["tokens"],22)
        self.assertEqual(request["response_format"],{"type":"json_object"})

    async def test_invalid_evidence_never_accepted(self):
        result,_=await self.call(200,{"choices":[{"message":{"content":'{"choice":0,"evidence":[999]}'}}]})
        self.assertEqual(result["status"],"invalid_output")

    async def test_unauthorized_is_sanitized(self):
        result,_=await self.call(401,{"error":"secret provider response"})
        self.assertEqual(result["diagnostic"],"unauthorized")
        self.assertNotIn("secret provider response",json.dumps(result))
