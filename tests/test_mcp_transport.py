"""Run actual MCP SDK calls against a synthetic HTTP MCP server, not Meko Cloud."""
import asyncio
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
import httpx
from buybuddy.cases import CASES, learning_for, is_applicable
from buybuddy.memory import MekoMemory

class TransportTest(unittest.TestCase):
    def test_http_mcp_write_and_cross_agent_read(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
        root=Path(__file__).resolve().parents[1]
        with tempfile.TemporaryFile() as logs:
            proc=subprocess.Popen([sys.executable,"-m","uvicorn","mcp_mock_server:app","--host","127.0.0.1","--port",str(port),"--log-level","error"],
                cwd=root/"tests",stdout=logs,stderr=logs)
            try:
                url=f"http://127.0.0.1:{port}/mcp"
                for _ in range(100):
                    try:
                        with socket.create_connection(("127.0.0.1",port),timeout=.1):break
                    except OSError:time.sleep(.05)
                else:self.fail("Mock MCP server did not start")
                async def exercise():
                    provider=MekoMemory(url,"test-key","test-datapack")
                    self.assertTrue((await provider.check())["ok"])
                    cold=await provider.search("payment_order_mismatch","finance","first")
                    self.assertEqual(cold.status,"ok")
                    self.assertEqual(cold.records,[])
                    record=learning_for(CASES["BB-1001"],"finance","test")
                    written=await provider.add(record,"finance",cold.conversation_id)
                    self.assertTrue(written["provider_ref"])
                    warm=await provider.search("payment_order_mismatch","technical","second")
                    self.assertEqual(warm.status,"ok")
                    self.assertEqual(warm.records[0]["source_agent"],"finance")
                    self.assertEqual(warm.records[0]["provider_ref"],written["provider_ref"])
                    self.assertTrue(is_applicable(warm.records[0],CASES["BB-1002"]))
                asyncio.run(exercise())
            finally:
                proc.terminate()
                try:proc.wait(timeout=5)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()
                if proc.returncode not in (0,-15):
                    logs.seek(0); print(logs.read().decode(errors="replace")[-2000:])

if __name__=="__main__":unittest.main()
