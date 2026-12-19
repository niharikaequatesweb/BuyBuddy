# ContextCon final demo — BuyBuddy: Never Solve It Twice

## Before recording (private live-Meko setup)
Use the **local** app with a fresh, dedicated private test datapack. Import
[data/knowledge-base/support-policies.md](../data/knowledge-base/support-policies.md),
wait for indexing, and set the ignored .env fields described in README.
Set a strong, randomly generated REVIEW_TOKEN; never publish API keys or share
personal data. Open Finance copilot and unlock the workspace; then click Test
connection. "Meko read verified" only proves a successful read, not a write.
Do not configure private credentials on the public Render demo.

## 3-minute recording
- 0:00–0:20 | Introduce customer support pain: separate specialists repeat work.
- 0:20–0:55 | Customer: "My payment was deducted but my order isn't confirmed." Pick the synthetic BB-1001 first-time case when desired. Show Finance and Technical search events, verified fixture evidence and the actual provider.
- 0:55–1:25 | Copilot: inspect the case, select the verified next step, add a generalized human observation, confirm evidence, and Approve & save. Show the memory ID and provider reference. In live mode verify the memory in the private Meko datapack; wait for indexing before proceeding.
- 1:25–1:55 | New customer conversation: select **Similar checkout issue BB-1002** (Technical). Show exact original Finance memory ID, checked conditions, human observation, and the reused approved next step. No model call on applicable memory.
- 1:55–2:15 | Duplicate charge or dispute: show human escalation and no refund promise. Demonstrate that a similar confirmed order cannot reuse missing-order guidance.
- 2:15–2:45 | Show memory explorer and measured latency, sample counts, and tokens when measured. Use the separate paired benchmark JSON; label local vs live Meko clearly. Do not claim cost or accuracy improvement beyond measured results.
- 2:45–3:00 | Close: one verified resolution benefits the next agent. Show GitHub and mention limits: synthetic fixtures, private test credentials, no payment operations.

## Measurements
From repo root, run:
```sh
python -m scripts.benchmark --pairs 15 --out .state/benchmark-local.json
```
Each pair creates fresh local SQLite, records a Finance cold investigation,
approves guidance, then measures Technical warm reuse. The benchmark excludes
human approval and indexing wait, records server times, range, sample counts,
verified fixture outcomes, and observed model usage. With no LLM key, cold
tokens are unavailable and savings cannot be calculated.

For live Meko, use a **fresh dedicated test datapack** only:
```sh
python -m scripts.benchmark --meko --pairs 1 --confirm-private-fresh-datapack --out .state/benchmark-meko.json
```
This writes one real synthetic approved learning, verifies a second agent sees
its exact ID, and fails rather than pretending a failed retrieval is a miss.
Repeat with separate fresh test datapacks for a larger sample. No external data
is erased. Do not run it in a shared production or teammate datapack.

## State and reset
Local SQLite is persisted on disk; Docker Compose mounts a named state volume.
Stop all app processes before running `python -m scripts.reset_demo --confirm-server-stopped`:
it renames the local database to a timestamped archive and starts fresh on
next startup. Never runs against Meko mode. No public global-reset endpoint.
Use a new private datapack for genuine cold Meko tests. Render free service disk
is ephemeral; no paid disk or database has been provisioned. Export benchmark
JSON and screenshots before demo state is lost.

## Status labels
"Local demo · no Meko" is mandatory on the free public demo.
"Tokens unavailable" means no real model usage was obtained; zero means skipped
model calls. The public synthetic demo knowingly allows anyone to inspect/review
fictional cases. With a REVIEW_TOKEN configured, protected APIs reject anonymous
employee reads and approvals, and real-provider calls require it; this is not a
production identity system.
