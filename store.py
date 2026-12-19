"""SQLite store for logistics ticket runs, traces, approved learnings, and metrics."""
import json
import sqlite3
import statistics
import time
from pathlib import Path
from .config import settings


def _conn() -> sqlite3.Connection:
    db_path = Path(settings.state_db)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS learnings (
                learning_id TEXT PRIMARY KEY,
                issue_type TEXT NOT NULL,
                title TEXT NOT NULL,
                symptom TEXT NOT NULL,
                root_cause TEXT NOT NULL,
                resolution TEXT NOT NULL,
                escalate INTEGER NOT NULL DEFAULT 0,
                agent_origin TEXT NOT NULL DEFAULT 'logistics',
                source_ticket_id TEXT,
                provider_ref TEXT,
                memory_source TEXT NOT NULL DEFAULT 'local',
                approved_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS runs (
                run_id TEXT PRIMARY KEY,
                ticket_id TEXT,
                issue_type TEXT NOT NULL,
                query TEXT NOT NULL,
                path TEXT NOT NULL,
                status TEXT NOT NULL,
                latency_ms REAL NOT NULL,
                tokens INTEGER,
                steps INTEGER NOT NULL,
                reused_learning_id TEXT,
                memory_source TEXT NOT NULL,
                trace_json TEXT NOT NULL,
                response_text TEXT NOT NULL,
                evidence_json TEXT NOT NULL,
                pending_learning_json TEXT,
                created_at REAL NOT NULL
            );
            """
        )


def save_learning(record: dict) -> dict:
    with _conn() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO learnings
            (learning_id, issue_type, title, symptom, root_cause, resolution,
             escalate, agent_origin, source_ticket_id, provider_ref, memory_source, approved_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record["learning_id"],
                record["issue_type"],
                record["title"],
                record["symptom"],
                record["root_cause"],
                record["resolution"],
                int(bool(record.get("escalate", False))),
                record.get("agent_origin", "logistics"),
                record.get("source_ticket_id"),
                record.get("provider_ref"),
                record.get("memory_source", "local"),
                record.get("approved_at", time.time()),
            ),
        )
    return record


def list_learnings() -> list[dict]:
    with _conn() as conn:
        rows = conn.execute("SELECT * FROM learnings ORDER BY approved_at DESC").fetchall()
    return [dict(r) | {"escalate": bool(r["escalate"])} for r in rows]


def find_local_learning(issue_type: str) -> dict | None:
    with _conn() as conn:
        row = conn.execute(
            "SELECT * FROM learnings WHERE issue_type = ? ORDER BY approved_at DESC LIMIT 1",
            (issue_type,),
        ).fetchone()
    if not row:
        return None
    return dict(row) | {"escalate": bool(row["escalate"])}


def save_run(run: dict) -> dict:
    with _conn() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO runs
            (run_id, ticket_id, issue_type, query, path, status, latency_ms, tokens, steps,
             reused_learning_id, memory_source, trace_json, response_text, evidence_json,
             pending_learning_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run["run_id"],
                run.get("ticket_id"),
                run["issue_type"],
                run["query"],
                run["path"],
                run["status"],
                run["latency_ms"],
                run.get("tokens"),
                run["steps"],
                run.get("reused_learning_id"),
                run["memory_source"],
                json.dumps(run["trace"]),
                run["response_text"],
                json.dumps(run.get("evidence", {})),
                json.dumps(run["pending_learning"]) if run.get("pending_learning") else None,
                run.get("created_at", time.time()),
            ),
        )
    return run


def get_run(run_id: str) -> dict | None:
    with _conn() as conn:
        row = conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
    if not row:
        return None
    d = dict(row)
    d["trace"] = json.loads(d.pop("trace_json"))
    d["evidence"] = json.loads(d.pop("evidence_json"))
    raw_pending = d.pop("pending_learning_json")
    d["pending_learning"] = json.loads(raw_pending) if raw_pending else None
    return d


def update_run_status(run_id: str, status: str, pending_learning: dict | None = None) -> None:
    with _conn() as conn:
        conn.execute(
            "UPDATE runs SET status = ?, pending_learning_json = ? WHERE run_id = ?",
            (status, json.dumps(pending_learning) if pending_learning else None, run_id),
        )


def list_recent_runs(limit: int = 30) -> list[dict]:
    with _conn() as conn:
        rows = conn.execute(
            "SELECT run_id, ticket_id, issue_type, path, status, latency_ms, tokens, steps, reused_learning_id, memory_source, created_at "
            "FROM runs ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def compute_metrics() -> dict:
    with _conn() as conn:
        rows = conn.execute(
            "SELECT path, latency_ms, tokens, steps FROM runs"
        ).fetchall()

    def _summarize(items: list) -> dict:
        if not items:
            return {
                "count": 0,
                "median_ms": None,
                "median_tokens": None,
                "avg_steps": None,
            }
        latencies = [r["latency_ms"] for r in items]
        tokens = [r["tokens"] for r in items if r["tokens"] is not None]
        steps = [r["steps"] for r in items]
        return {
            "count": len(items),
            "median_ms": round(statistics.median(latencies), 1),
            "median_tokens": round(statistics.median(tokens), 0) if tokens else None,
            "avg_steps": round(statistics.mean(steps), 2),
        }

    first_time = [r for r in rows if r["path"] == "first_time"]
    memory = [r for r in rows if r["path"] == "memory"]
    s_first = _summarize(first_time)
    s_mem = _summarize(memory)

    savings = {}
    if s_first["median_ms"] and s_mem["median_ms"] is not None:
        savings["latency_pct"] = round((1 - s_mem["median_ms"] / s_first["median_ms"]) * 100, 1)
    if s_first["median_tokens"] and s_mem["median_tokens"] is not None:
        savings["tokens_pct"] = round((1 - s_mem["median_tokens"] / s_first["median_tokens"]) * 100, 1)
    if s_first["avg_steps"] and s_mem["avg_steps"] is not None:
        savings["steps_pct"] = round((1 - s_mem["avg_steps"] / s_first["avg_steps"]) * 100, 1)

    return {
        "total_runs": len(rows),
        "learnings_count": len(list_learnings()),
        "first_time": s_first,
        "memory": s_mem,
        "savings": savings,
    }


def reset_all() -> None:
    with _conn() as conn:
        conn.execute("DELETE FROM runs")
        conn.execute("DELETE FROM learnings")
