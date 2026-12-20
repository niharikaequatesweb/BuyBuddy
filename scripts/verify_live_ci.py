"""Run the private verifier without exposing provider payloads in public CI logs."""
import json
import math
import os
import re
from pathlib import Path
import subprocess
import sys

PAIRS = (("BB-1001", "BB-1002", "technical", ["finance", "technical"]),
         ("BB-7001", "BB-7002", "logistics", ["finance", "logistics", "technical"]))
REQUIRED = ("MEKO_API_KEY", "MEKO_DATAPACK_ID", "LLM_API_KEY", "REVIEW_TOKEN")
ALLOWED_LLM = {"https://api.groq.com/openai/v1", "https://api.openai.com/v1"}


def number(value, integer=False):
    if integer and value is None:
        return None  # Provider did not report usage; do not invent it.
    if type(value) not in ((int,) if integer else (int, float)) or not math.isfinite(value) or value < 0:
        raise ValueError("invalid measurement")
    return value


def safe_report(output, resume=False):
    # Never print the original provider output, IDs, free text, or tracebacks.
    start = output.find('{\n  "mode": "live_meko"')
    if start < 0:
        raise ValueError("missing report")
    report, _ = json.JSONDecoder().raw_decode(output[start:])
    rows = report["results"]
    if len(rows) != len(PAIRS):
        raise ValueError("missing pair")
    safe = []
    for row, (a, b, recipient, agents) in zip(rows, PAIRS):
        existing=resume and a=="BB-1001"
        if row.get("reused_existing",False) is not existing:
            raise ValueError("unexpected resumed status")
        if existing and (row["cold_ms"] is not None or row["cold_tokens"] is not None):
            raise ValueError("resumed case cannot claim a cold measurement")
        expected_agents=["finance"] if existing else agents
        if (row["cold_case"], row["warm_case"], row["recipient"], row["agents"]) != (a, b, recipient, expected_agents):
            raise ValueError("unexpected case/agent")
        if type(row["escalation_required"]) is not bool:
            raise ValueError("invalid escalation status")
        safe.append(dict(cold_case=a, warm_case=b, recipient=recipient, agents=expected_agents, reused_existing=existing,
                         cold_ms=None if existing and row["cold_ms"] is None else number(row["cold_ms"]), warm_ms=number(row["warm_ms"]),
                         cold_tokens=number(row["cold_tokens"], integer=True),
                         warm_tokens=number(row["warm_tokens"], integer=True),
                         escalation_required=row["escalation_required"]))
    return safe


def main():
    mode = Path("docs/niharika-live-request.txt").read_text().splitlines()[0].strip()
    if mode not in {"connectivity", "full", "resume", "existing", "storage"}:
        raise SystemExit("Invalid test request. Choose connectivity, full, resume, existing or storage.")
    missing = [name for name in REQUIRED if not os.getenv(name, "").strip()]
    if missing:
        raise SystemExit("Missing environment secret names: " + ", ".join(missing))
    if os.getenv("MEMORY_MODE") != "meko" or os.getenv("MEKO_URL") != "https://mcp.mekodata.ai/mcp":
        raise SystemExit("Invalid live Meko configuration.")
    if os.getenv("LLM_BASE_URL") not in ALLOWED_LLM:
        raise SystemExit("LLM endpoint must be the official Groq or OpenAI HTTPS API.")
    if mode == "storage":
        try:
            run=subprocess.run([sys.executable,"-m","scripts.verify_meko_storage"],capture_output=True,text=True,timeout=240)
        except subprocess.TimeoutExpired:
            raise SystemExit("Storage verification timed out; inspect datapack before retrying.")
        allowed={"PASS: synthetic SQLite checkout created.",
                 "PASS: Meko artifact upload, SHA-256 readback and listing verified.",
                 "PASS: fresh SQLite process recovered the exact checkout and verified current query evidence.",
                 "PASS: unchanged snapshot reused without duplicate upload."}
        lines=set(run.stdout.splitlines())
        for line in run.stdout.splitlines():
            if line in allowed: print(line)
        if run.returncode or not allowed<=lines:
            for line in run.stderr.splitlines():
                if re.fullmatch(r"FAIL: (Meko artifact API returned HTTP [0-9]{3}|Unrecognized artifact list response|Unexpected Meko artifact response|Meko artifact connection or response failed|Malformed artifact listing|Snapshot listing hash missing|Snapshot signature mismatch; check namespace and signing key|Remote snapshot changed; restart or reconcile before syncing|Uploaded snapshot not yet discoverable|Artifact upload hash not verified|Artifact bytes missing or oversized|Artifact checksum mismatch|Latest verified snapshot not restored|Duplicate upload not avoided|Snapshot schema or database integrity invalid|Snapshot relational integrity invalid|SQLite backup failed; local state remains intact\.)",line):
                    print(line)
            raise SystemExit("Live storage verification did not pass; do not blindly retry an uncertain write.")
        return
    if mode == "existing":
        # Dedicated synthetic readback only: this script emits fixed case IDs and timings.
        try:
            run = subprocess.run([sys.executable,"-m","scripts.verify_existing_meko"],
                                 capture_output=True,text=True,timeout=600)
        except subprocess.TimeoutExpired:
            raise SystemExit("Readback timed out; no approved learning written.")
        for line in run.stdout.splitlines():
            if re.fullmatch(r"PASS: BB-1001 → BB-1002 Finance → Technical, same human-approved Meko resolution, current database evidence verified, zero model tokens, [0-9]+\.[0-9]{2} ms",line) or re.fullmatch(r"PASS: BB-7001 → BB-7002 Finance → Logistics, same human-approved Meko resolution, current database evidence verified, zero model tokens, [0-9]+\.[0-9]{2} ms",line):
                print(line)
            elif re.fullmatch(r"FAIL: (BB-1001 → BB-1002|BB-7001 → BB-7002) (provider search failed|no shared Finance-approved record retrieved|exact reuse not verified)",line):
                print(line)
            elif line=="PASS: both cross-agent Meko pairs verified; no approved learning written; no cold timing claimed.":
                print(line)
        if run.returncode:
            raise SystemExit("Readback incomplete; no approved learning written.")
        return
    cmd = [sys.executable, "-m", "scripts.verify_live"]
    if mode in {"full","resume"}:
        cmd.append("--confirm-private-datapack-write")
    if mode=="resume":
        cmd.append("--resume-first-pair")
    try:
        run = subprocess.run(cmd, capture_output=True, text=True, timeout=720)
    except subprocess.TimeoutExpired:
        raise SystemExit("Live verifier timed out. Inspect the private Meko portal before rerunning.")
    output = run.stdout
    if "PASS: Meko tool discovery and datapack read." in output.splitlines():
        print("PASS: Meko MCP discovery and datapack read.")
    if "PASS: prepared cases and required real LLM decisions verified before writes." in output.splitlines():
        print("PASS: live LLM validation and pre-write checks.")
    if run.returncode:
        # Only known stage descriptions, no remote response bodies or error details.
        combined = output + "\n" + run.stderr
        stages = (("Meko connectivity/read failed:", "Meko connectivity/read failed"),
                  ("LLM failed or invalid response:", "LLM response failed validation"),
                  ("Live LLM not verified;", "Cold case LLM not verified"),
                  ("Cold check failed", "Not a clean cold case or retrieval failed"),
                  ("Meko memory write was not confirmed", "Memory write not confirmed"),
                  ("Previous uncertain write not found", "Previous uncertain write not found; fresh datapack required"),
                  ("Meko readback failed", "Memory readback failed"),
                  ("Meko indexing did not expose", "Indexing timeout"),
                  ("Cross-agent exact reuse not verified", "Cross-agent exact reuse not verified"),
                  ("All three agent traces were not observed", "Missing three-agent trace"))
        for marker, label in stages:
            if marker in combined:
                print("FAIL:", label)
                break
        for code in ("bad_request","unauthorized","forbidden","not_found","model_list_unavailable","model_list_unauthorized","model_not_listed","listed_model_completion_not_found","rate_limit","provider_http_error","timeout","network_error","unexpected_response","invalid_output","not_configured","error"):
            if any(line.endswith("LLM failed or invalid response: "+code) or line.endswith("LLM diagnostic: "+code) for line in combined.splitlines()):
                print("LLM diagnostic:", code)
                break
        raise SystemExit("Live verification did not pass. Inspect private portal before retrying; a partial write may exist.")
    if mode == "connectivity":
        if not any(line.startswith("PASS: real LLM call, validated action and evidence;") for line in output.splitlines()):
            raise SystemExit("Missing LLM success evidence.")
        print("PASS: real LLM call and validated evidence; no approved learning written.")
        return
    try:
        rows = safe_report(output, resume=mode=="resume")
    except (ValueError, KeyError, TypeError, OverflowError):
        raise SystemExit("Malformed or incomplete live report; no success claimed.")
    if mode=="resume":
        print("PASS: existing Finance learning reused by Technical; one fresh bounded LLM investigation, approved write and Logistics readback.")
    else:
        print("PASS: two bounded LLM investigations, two approved synthetic learning writes, exact Meko cross-agent reuse.")
    print("Measured cases (ms and provider-reported tokens); null cold values indicate prior memory, excludes approval/indexing wait; not a production benchmark.")
    print(json.dumps(rows, indent=2, allow_nan=False))
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as file:
            file.write("## Genuine live test: two synthetic cross-agent cases\n\n")
            file.write("| Cold → warm | Receiving agent | Cold ms | Warm ms | Cold tokens | Warm tokens |\n|---|---|---:|---:|---:|---:|\n")
            for row in rows:
                file.write(f"| {row['cold_case']} → {row['warm_case']} | {row['recipient']} | {row['cold_ms']} | {row['warm_ms']} | {row['cold_tokens']} | {row['warm_tokens']} |\n")
            file.write("\nExcludes approval and indexing wait. One account, three logical agent IDs; not independent teammate accounts or production statistics.\n")


if __name__ == "__main__":
    main()
