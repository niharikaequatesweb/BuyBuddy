"""Actual Meko Cloud MCP integration; local mode is explicitly a separate mock store."""
import json
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import timedelta
from urllib.parse import urlparse
from pathlib import Path
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from .cases import PLAYBOOKS

MARKER = "BUYBUDDY_LEARNING_V1\n"

@dataclass
class SearchResult:
    records: list = field(default_factory=list)
    source: str = "local"
    status: str = "ok"
    policy_hits: int = 0
    policy_refs: list = field(default_factory=list)
    conversation_id: str | None = None
    error: str | None = None

def result_payload(result):
    """Normalize MCP structuredContent or JSON TextContent, never casual strings as successes."""
    if getattr(result, "isError", False):
        raise RuntimeError("Meko tool returned an error")
    payload=getattr(result,"structuredContent",None)
    if payload is None:
        for item in getattr(result,"content",[]):
            if getattr(item,"type",None)=="text":
                try:
                    payload=json.loads(item.text)
                    break
                except (ValueError, TypeError):
                    continue
    if not isinstance(payload,(dict,list)):
        raise RuntimeError("Unrecognized Meko tool response")
    if isinstance(payload,dict) and (payload.get("error") or payload.get("success") is False or
            isinstance(payload.get("detail"),(dict,list)) and payload["detail"]):
        raise RuntimeError("Meko rejected the tool operation")
    if isinstance(payload,dict) and "result" in payload and isinstance(payload["result"], (dict,list)):
        payload=payload["result"]
    if isinstance(payload,dict) and (payload.get("error") or payload.get("success") is False or
            isinstance(payload.get("detail"),(dict,list)) and payload["detail"]):
        raise RuntimeError("Meko rejected the tool operation")
    return payload

def get_hits(payload):
    if isinstance(payload,list):
        return payload
    for key in ("results","hits","memories","documents"):
        if isinstance(payload.get(key),list):
            return payload[key]
    for key in ("data", "result"):
        if isinstance(payload.get(key),(dict,list)):
            return get_hits(payload[key])
    raise RuntimeError("Search response did not contain a recognized result list")

def extract_records(value):
    """Accept marked JSON only; ignore untrusted natural-language policies and conversation text."""
    found=[]
    def walk(x, parent_id=None):
        if isinstance(x,dict):
            current=x.get("memory_id") or x.get("document_id") or x.get("id") or parent_id
            if x.get("schema")=="BuyBuddy/v1":
                found.append({**x, "provider_ref":current})
                return
            for v in x.values(): walk(v,current)
        elif isinstance(x,list):
            for item in x: walk(item,parent_id)
        elif isinstance(x,str) and MARKER in x:
            try:
                record, _ = json.JSONDecoder().raw_decode(x.split(MARKER,1)[1].lstrip())
                if isinstance(record,dict):
                    found.append({**record, "provider_ref":parent_id})
            except (ValueError, IndexError):
                pass
    walk(value)
    return found

def get_id(payload, names):
    if isinstance(payload,dict):
        for key in names:
            if isinstance(payload.get(key), str) and payload[key]:
                return payload[key]
        for name in ("data","conversation","memory","result"):
            if isinstance(payload.get(name),dict):
                found=get_id(payload[name],names)
                if found:return found
    return None

class LocalMemory:
    mode="local"
    def __init__(self,store): self.store=store
    async def search(self, issue, agent, session_id):
        policy_file=Path(__file__).resolve().parent.parent/"data/knowledge-base/support-policies.md"
        sections=policy_file.read_text(encoding="utf-8").split("\n## ") if policy_file.exists() else []
        refs=[part.splitlines()[0] for part in sections[1:] if part.splitlines()[0].lower() in (agent,"general")]
        return SearchResult(records=[r for r in self.store.local_memories() if r["issue"]==issue],source=self.mode,policy_hits=len(refs),policy_refs=["local policy: "+r for r in refs])
    async def add(self,record,agent,conversation_id):
        self.store.save_local(record)
        return {"provider_ref":record["resolution_id"],"source":"local"}
    async def check(self):
        return {"ok":True,"mode":"local","message":"Local demo only; no Meko connection or external writes."}

class MekoMemory:
    mode="meko"
    def __init__(self,url,key,datapack):
        self.url,self.key,self.datapack=url,key,datapack
    @asynccontextmanager
    async def session(self):
        if not self.key or not self.datapack:
            raise RuntimeError("Set MEKO_API_KEY and MEKO_DATAPACK_ID in .env.")
        local=urlparse(self.url).hostname in {"127.0.0.1","localhost","::1"}
        if urlparse(self.url).scheme!="https" and not local:
            raise RuntimeError("Meko requires HTTPS unless using a loopback server.")
        async with httpx.AsyncClient(headers={"Authorization":f"Bearer {self.key}"},
            timeout=httpx.Timeout(20,read=35),trust_env=not local) as client:
            async with streamable_http_client(self.url,http_client=client) as (read,write,_):
                async with ClientSession(read,write,read_timeout_seconds=timedelta(seconds=30)) as session:
                    await session.initialize()
                    yield session
    async def call(self,session,tool,params):
        return result_payload(await session.call_tool(tool,{"datapack_id":self.datapack,**params},
            read_timeout_seconds=timedelta(seconds=30)))
    async def conversation(self,session,agent,session_id):
        result=await self.call(session,"conversation_create",{"agent_id":agent,"session_id":session_id,"title":"BuyBuddy synthetic case"})
        cid=get_id(result,("conversation_id","id"))
        if not cid: raise RuntimeError("Meko conversation response missing ID.")
        return cid
    async def search(self,issue,agent,session_id):
        result=SearchResult(source=self.mode)
        try:
            async with self.session() as session:
                cid=await self.conversation(session,agent,session_id)
                result.conversation_id=cid
                common={"query":PLAYBOOKS[issue]["query"],"agent_id":agent,"conversation_id":cid,"limit":10}
                # Two independently verified sources. A failed source is not a cache miss.
                memory=await self.call(session,"memory_search",common)
                knowledge=await self.call(session,"knowledgebase_search",common)
                memory_hits=get_hits(memory)
                knowledge_hits=get_hits(knowledge)
                result.records=extract_records(memory_hits)+extract_records(knowledge_hits)
                result.policy_hits=len(knowledge_hits)
                result.policy_refs=[get_id(h,("document_id","id")) for h in knowledge_hits if isinstance(h,dict) and get_id(h,("document_id","id"))]
        except Exception as exc:
            result.status="error"
            # Avoid returning server errors or authorization headers to browser clients.
            result.error="Meko search failed or returned an unexpected response. Check key, datapack, connection and tool compatibility."
        return result
    async def add(self,record,agent,conversation_id):
        if not conversation_id: raise RuntimeError("No verified Meko conversation context.")
        async with self.session() as session:
            result=await self.call(session,"memory_add",{
                "text":MARKER+json.dumps(record,separators=(",",":")),
                "agent_id":agent,"conversation_id":conversation_id})
            # Documented MCP memory_add reply wraps ADD events under results.
            # Confirm the exact submitted learning, not merely an arbitrary ID.
            ref=get_id(result,("memory_id","id"))
            if isinstance(result,dict) and isinstance(result.get("results"),list):
                rows=result["results"]
                matches=[row for row in rows if isinstance(row,dict) and row.get("event")=="ADD"
                         and row.get("memory")==MARKER+json.dumps(record,separators=(",",":"))
                         and isinstance(row.get("id"),str) and row["id"]]
                if len(matches)!=1:
                    raise RuntimeError("Meko ADD result did not confirm the exact submitted learning.")
                ref=matches[0]["id"]
            if not ref and not (isinstance(result,dict) and result.get("success") is True):
                raise RuntimeError("Meko write outcome unconfirmed; inspect the portal before retrying.")
            return {"provider_ref":ref,"source":"meko"}
    async def promote(self,provider_ref):
        # Only called after an explicit reviewer promotion opt-in for this exact learning.
        import uuid
        try:
            if str(uuid.UUID(provider_ref))!=provider_ref.lower(): raise ValueError()
            async with httpx.AsyncClient(timeout=20,follow_redirects=False,
                    headers={"Authorization":f"Bearer {self.key}","User-Agent":"BuyBuddy-Synthetic/1.0"}) as client:
                response=await client.post("https://api.mekodata.ai/api/v1/promote-memories",
                    json={"datapack_id":self.datapack,"memory_ids":[provider_ref]})
                response.raise_for_status()
                data=response.json()["data"]
                if provider_ref in data.get("inserted_ids",[])+data.get("updated_ids",[]):
                    return "promoted"
        except Exception:
            pass
        return "unconfirmed"

    async def check(self):
        try:
            async with self.session() as session:
                tools=await session.list_tools()
                names={x.name for x in tools.tools}
                needed={"conversation_create","memory_search","knowledgebase_search","memory_add"}
                if not needed.issubset(names):
                    return {"ok":False,"mode":"meko","message":"Required Meko MCP tools are unavailable."}
                # Read a synthetic policy query; verifies access to the configured datapack without saving a conversation.
                # Meko tools may require a conversation_id on some versions, so use a clearly labelled test conversation.
                cid=await self.conversation(session,"buybuddy_connectivity","connection-check-buybuddy")
                response=await self.call(session,"knowledgebase_search",{"query":"BuyBuddy synthetic support policies","agent_id":"buybuddy_connectivity","conversation_id":cid,"limit":1})
                get_hits(response)
                return {"ok":True,"mode":"meko","message":"Meko MCP tools and datapack search verified. Live write requires reviewer approval."}
        except Exception:
            return {"ok":False,"mode":"meko","message":"Could not verify the Meko datapack. Check .env, access and console."}

