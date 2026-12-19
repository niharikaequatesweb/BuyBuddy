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
LLM_MODEL=openai/gpt-oss-20b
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
