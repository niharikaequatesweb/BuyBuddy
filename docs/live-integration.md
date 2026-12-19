# Private live integration and three-agent verification (Windows)

**Never paste API keys in GitHub or chat.** Keep the public Render URL local-mode.
This app is a realistic synthetic hackathon prototype, not a production payment service.

1. Install Python 3.12 and Git, open the repository in VS Code.
2. From the repository root, check `git status`, then switch to feature_niharika and pull only if your working tree is clean.
3. Create a fresh private dedicated test datapack in the Meko portal. Upload
   `data/knowledge-base/support-policies.md` into its knowledge base and wait for indexing.
   Create a dedicated user API key in Settings > API Keys. Note the datapack ID. Meko keys
   are account-scoped; avoid production data. Do not share keys between teammates.
4. Create a Groq free API key (or use an authorized OpenAI-compatible provider).
5. In PowerShell, from the repo root:
```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
```
Fill private .env values:
```dotenv
MEMORY_MODE=meko
MEKO_URL=https://mcp.mekodata.ai/mcp
MEKO_API_KEY=YOUR_PRIVATE_MEKO_KEY
MEKO_DATAPACK_ID=YOUR_TEST_DATAPACK_ID
LLM_API_KEY=YOUR_PRIVATE_GROQ_KEY
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_MODEL=openai/gpt-oss-120b
REVIEW_TOKEN=YOUR_RANDOM_PRIVATE_REVIEWER_TOKEN
STATE_DB=.state/meko-private.sqlite3
```
Generate a random reviewer token locally with `.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"`.
Do not overwrite an existing .env without securing a backup.

6. Verify a datapack read and a real bounded LLM call:
```powershell
.venv\Scripts\python.exe -m scripts.verify_live
```
7. Start the private app:
```powershell
.venv\Scripts\python.exe -m uvicorn buybuddy.app:app --host 127.0.0.1 --port 3000
```
Open http://127.0.0.1:3000, switch to Finance copilot, unlock with REVIEW_TOKEN,
then click Test connection. Return to Customer mode. Test BB-1001, review and
approve, then test BB-1002 for Technical reuse of the exact Finance-authored record.
Repeat with BB-7001 (Finance + Technical + Logistics evidence) and BB-7002
(Logistics retrieval). Only synthetic evidence is available. Unresolved fulfillment
and duplicate charges remain human-review cases even if guidance is reused.

8. Verify a customer reporting three charges against BB-2001 (two verified captured
charges); the agent acknowledges the discrepancy. Type NOT HELPFUL: the agent records
a follow-up request in the existing inbox (not a new benchmark event).
9. For automated live verification instead of manual approvals, run this only on
a fresh dedicated datapack with no prior BuyBuddy memory of those two issues:
```powershell
.venv\Scripts\python.exe -m scripts.verify_live --confirm-private-datapack-write
```
This intentionally writes two approved synthetic learnings, uses distinct agent
identities, confirms exact readback and reports actual latency/tokens. It never
erases Meko data. Do not run it before a planned cold UI demonstration against
the same datapack; use a separate fresh one or do the UI demonstration first.

Separate teammates' Meko accounts require explicit shared-knowledge promotion by
an authorized owner/maintainer, then verification with each account's own key.
One user's agent IDs are not proof of separate-account teammate integration.
No real payment processing, real-time retailer data or production authentication.

## Protected GitHub Actions test (feature_niharika only)

In repository Settings > Environments > niharika-private, require the repository
owner as reviewer, restrict the deployment branch to the exact feature_niharika
branch, and disallow administrator bypass. Leave prevent self-review unchecked
if the owner triggers and approves the test. Do not use repository-level secrets
for this shared repository. Store MEKO_API_KEY, MEKO_DATAPACK_ID, LLM_API_KEY and
REVIEW_TOKEN as environment secrets. The protected branch workflow explicitly selects the official Groq HTTPS endpoint
and openai/gpt-oss-120b (the owner-requested model); local .env remains configurable.
The workflow fixes the Meko HTTPS endpoint and live mode. On a Groq completion 404,
it checks model visibility with the same credential and emits only a safe diagnostic.

The first branch-only run is triggered by docs/niharika-live-request.txt; GitHub
requires a workflow on the default branch for the manual dispatch button, so
we use a deliberate change to this file instead. For a future run edit its second
line (a non-secret request description), keep the first line either
'connectivity' (no approved memory write) or 'full' (two approved synthetic
learning writes on a fresh dedicated private datapack). Commit ONLY to
feature_niharika. The environment review is the explicit human consent for
the test's live operations; inspect the exact commit before approval. No PR or
normal code push alone invokes the live job.

In Actions, open "Niharika - protected live integration", select the matching
commit, choose Review deployments > niharika-private > Approve and deploy.
Approve only a trusted commit and only after confirming the datapack is dedicated
to synthetic testing. If there is no approval prompt, cancel the job and check
environment protection before running again. Both cold investigations and their LLM responses must pass before any memory write.
The full test fails if either case
is already warm, any real LLM response is invalid, a write is unconfirmed, or
the recipient's first search does not reuse the exact Finance-authored record.
No payment action is performed. A failed or partial run may already have written
a learning; check Meko before retrying, do not erase data automatically.

Public workflow logs and summaries contain only stage outcomes and allowlisted
case codes, agent roles, timings, token counts, and escalation status; raw
provider errors, datapack identifiers and learning identifiers are not published.
The run reports two paired measurements, not a statistically representative
benchmark. The agent IDs are three logical roles under one account, not separate
teammate credentials. The public Render demo remains unchanged.

### Recover an uncertain first write

The provider documents memory_add as a results array containing ADD events with
id and memory text. The adapter now validates the exact submitted text in that
response. A previous attempt returned an unrecognized reply and may have saved
the first approved learning. For this recovery only, use request mode resume:
the first learning must already exist, be human-approved and Finance-authored,
and be retrieved by Technical. It will never be written again. The second case
must be cold and have its real LLM decision verified before its single write.
The report explicitly leaves first-pair cold latency and tokens null; no
historical measurement is invented. If the previous learning is not found, stop
and inspect the private datapack rather than retry an uncertain write.
