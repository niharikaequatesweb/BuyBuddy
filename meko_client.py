"""Meko Cloud MCP adapter for the logistics agent, with explicit local demo mode."""
import json
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import timedelta
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from .config import settings
from . import store

MARKER = "BUYBUDDY_LOGISTICS_LEARNING_V1\n"


@dataclass
class SearchOutcome:
    found: dict | None = None
    source: str = "local"
    status: str = "ok"
    hits_count: int = 0
    error: str | None = None


def _parse_mcp_payload(result):
    if getattr(result, "isError", False):
        raise RuntimeError("Meko MCP tool returned an error")
    payload = getattr(result, "structuredContent", None)
    if payload is None:
        for item in getattr(result, "content", []):
            if getattr(item, "type", None) == "text":
                try:
                    payload = json.loads(item.text)
                    break
                except (ValueError, TypeError):
                    continue
    if not isinstance(payload, (dict, list)):
        raise RuntimeError("Unrecognized Meko tool response format")
    return payload


def _extract_marked_learnings(value) -> list[dict]:
    found = []

    def walk(x, parent_id=None):
        if isinstance(x, dict):
            current = x.get("memory_id") or x.get("document_id") or x.get("id") or parent_id
            if x.get("schema") == "BuyBuddyLogistics/v1":
                found.append({**x, "provider_ref": current})
                return
            for v in x.values():
                walk(v, current)
        elif isinstance(x, list):
            for item in x:
                walk(item, parent_id)
        elif isinstance(x, str) and MARKER in x:
            try:
                record, _ = json.JSONDecoder().raw_decode(x.split(MARKER, 1)[1].lstrip())
                if isinstance(record, dict):
                    found.append({**record, "provider_ref": parent_id})
            except (ValueError, IndexError):
                pass

    walk(value)
    return found


def _format_exc(exc: BaseException) -> str:
    if isinstance(exc, BaseExceptionGroup) and exc.exceptions:
        return "; ".join(_format_exc(sub) for sub in exc.exceptions[:2])
    return f"{type(exc).__name__}: {exc}"


@asynccontextmanager
async def _meko_session():
    if not settings.meko_api_key or not settings.meko_datapack_id:
        raise RuntimeError("MEKO_API_KEY and MEKO_LOGISTICS_DATAPACK_ID are required when MEMORY_MODE=meko")
    headers = {"Authorization": f"Bearer {settings.meko_api_key}"}
    async with httpx.AsyncClient(headers=headers, timeout=httpx.Timeout(20, read=35)) as http_client:
        async with streamable_http_client(settings.meko_url, http_client=http_client) as (read, write, _):
            async with ClientSession(read, write, read_timeout_seconds=timedelta(seconds=30)) as session:
                await session.initialize()
                yield session


def _get_id(payload, names: tuple[str, ...]) -> str | None:
    if isinstance(payload, dict):
        for key in names:
            if isinstance(payload.get(key), str) and payload[key]:
                return payload[key]
        for nested in ("data", "conversation", "memory", "result"):
            if isinstance(payload.get(nested), dict):
                found = _get_id(payload[nested], names)
                if found:
                    return found
    return None


async def _create_conversation(session, session_id: str) -> str | None:
    res = await session.call_tool(
        "conversation_create",
        arguments={
            "datapack_id": settings.meko_datapack_id,
            "agent_id": "logistics",
            "session_id": session_id,
            "title": "BuyBuddy logistics support case",
        },
        read_timeout_seconds=timedelta(seconds=30),
    )
    payload = _parse_mcp_payload(res)
    return _get_id(payload, ("conversation_id", "id"))


async def check_connection() -> dict:
    if not settings.is_meko_live:
        return {
            "ok": True,
            "mode": "local",
            "message": "Local SQLite demo mode is active. Set MEMORY_MODE=meko in .env to connect to Meko Cloud.",
        }
    try:
        async with _meko_session() as session:
            tools_result = await session.list_tools()
            tool_names = [t.name for t in getattr(tools_result, "tools", [])]
            return {
                "ok": True,
                "mode": "meko",
                "datapack_id": settings.meko_datapack_id,
                "tools": tool_names,
                "message": f"Connected to Meko Cloud ({len(tool_names)} MCP tools available).",
            }
    except BaseException as exc:
        return {
            "ok": False,
            "mode": "meko",
            "message": f"Meko connection failed: {_format_exc(exc)}",
        }


async def _record_conversation_turn(session, cid: str | None, user_text: str, assistant_text: str) -> None:
    if not cid:
        return
    try:
        tools_res = await session.list_tools()
        names = {t.name for t in getattr(tools_res, "tools", [])}
        # Support whichever conversation message tool this Meko server exposes
        for tool_name in ("conversation_add_message", "message_add", "conversation_append"):
            if tool_name in names:
                for role, content in (("user", user_text), ("assistant", assistant_text)):
                    await session.call_tool(
                        tool_name,
                        arguments={
                            "datapack_id": settings.meko_datapack_id,
                            "conversation_id": cid,
                            "agent_id": "logistics",
                            "role": role,
                            "content": content,
                        },
                        read_timeout_seconds=timedelta(seconds=20),
                    )
                return
    except BaseException:
        pass


async def log_conversation(session_id: str, user_text: str, assistant_text: str) -> dict:
    """Create a Meko conversation and record the user/assistant turn so Conversations > 0."""
    if not settings.is_meko_live:
        return {"ok": True, "source": "local"}
    try:
        async with _meko_session() as session:
            cid = await _create_conversation(session, session_id)
            await _record_conversation_turn(session, cid, user_text, assistant_text)
            return {"ok": True, "source": "meko", "conversation_id": cid}
    except BaseException as exc:
        return {"ok": False, "source": "meko", "error": _format_exc(exc)}


async def context_search(issue_type: str, query: str) -> SearchOutcome:
    if not settings.is_meko_live:
        match = store.find_local_learning(issue_type)
        return SearchOutcome(
            found=match,
            source="local",
            status="ok",
            hits_count=1 if match else 0,
        )

    try:
        async with _meko_session() as session:
            cid = await _create_conversation(session, f"logistics-search-{issue_type}")
            common = {
                "datapack_id": settings.meko_datapack_id,
                "query": f"{issue_type} {query}",
                "agent_id": "logistics",
                "conversation_id": cid,
                "limit": 10,
            }
            learnings = []
            for tool_name in ("memory_search", "knowledgebase_search"):
                try:
                    res = await session.call_tool(
                        tool_name,
                        arguments=common,
                        read_timeout_seconds=timedelta(seconds=30),
                    )
                    payload = _parse_mcp_payload(res)
                    learnings.extend(_extract_marked_learnings(payload))
                except BaseException:
                    continue
            matched = next((l for l in learnings if l.get("issue_type") == issue_type), None)
            return SearchOutcome(
                found=matched,
                source="meko",
                status="ok",
                hits_count=len(learnings),
            )
    except BaseException as exc:
        return SearchOutcome(
            found=None,
            source="meko",
            status="error",
            error=_format_exc(exc),
        )


async def memory_add(record: dict) -> dict:
    if not settings.is_meko_live:
        saved = store.save_learning({**record, "memory_source": "local", "provider_ref": record["learning_id"]})
        return {"ok": True, "source": "local", "learning": saved}

    payload_obj = {"schema": "BuyBuddyLogistics/v1", **record}
    content = MARKER + json.dumps(payload_obj, separators=(",", ":"))
    try:
        async with _meko_session() as session:
            cid = await _create_conversation(session, f"logistics-learn-{record['learning_id']}")
            res = await session.call_tool(
                "memory_add",
                arguments={
                    "datapack_id": settings.meko_datapack_id,
                    "text": content,
                    "agent_id": "logistics",
                    "conversation_id": cid,
                },
                read_timeout_seconds=timedelta(seconds=30),
            )
            mcp_data = _parse_mcp_payload(res)
            provider_ref = _get_id(mcp_data, ("memory_id", "id"))
            saved = store.save_learning(
                {**record, "memory_source": "meko", "provider_ref": provider_ref or record["learning_id"]}
            )
            return {"ok": True, "source": "meko", "learning": saved}
    except BaseException as exc:
        return {"ok": False, "source": "meko", "error": _format_exc(exc)}
