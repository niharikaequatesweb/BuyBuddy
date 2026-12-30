# BuyBuddy — Never Solve It Twice

**Meko ContextCon Hackathon · Track 2: Agentic Support**  
**Domain:** E-commerce customer support  
**Meeting:** 6 December 2026

BuyBuddy is a prototype multi-agent support assistant that learns from solved customer problems. Instead of three agents repeatedly investigating the same issue, they use a common Meko datapack to search approved resolutions and support knowledge before reasoning from scratch. Every validated fix can make later support faster, more consistent and less expensive.

## The problem

E-commerce customer issues often cross team boundaries. A customer may have paid successfully but received no order confirmation. Finance can verify the payment, Technical can investigate order creation, and Logistics may need to check fulfillment. Without shared context, each team repeats checks, asks the customer the same questions and spends additional time and LLM tokens.

## What BuyBuddy will do

- **Search before solving:** retrieve relevant resolutions and policy/runbook content before generating new troubleshooting steps.
- **Route intelligently:** classify natural-language questions; customers don't need to know the correct support category.
- **Collaborate across agents:** share validated case findings and hand off related work with context.
- **Learn from every fix:** capture verified reusable resolutions and human-approved outcomes.
- **Measure the impact:** compare actual first-time and memory-assisted resolution latency and LLM usage.

## Three specialized agents

| Agent | Responsibilities | Example |
| --- | --- | --- |
| Finance | Payments, refunds, failed transactions, duplicate charges and billing discrepancies | Payment debited but order not confirmed |
| Technical | App errors, account/access issues, order placement failures and technical troubleshooting | Checkout succeeded but order creation failed |
| Logistics | Order tracking, delayed or missing shipments, returns and replacements | Parcel marked delivered but not received |

The router is an orchestration component, not a fourth support specialist.

## Architecture

```mermaid
flowchart TD
    A[Customer chatbot] --> B[Intent and routing]
    B --> F[Finance agent]
    B --> T[Technical agent]
    B --> L[Logistics agent]
    F <--> M[Shared Meko datapack]
    T <--> M
    L <--> M
    M --> R{Relevant approved resolution?}
    R -->|Yes| S[Validate against current case]
    R -->|No| N[LLM and authorized tools]
    S --> Q{Resolved and verified?}
    N --> Q
    Q -->|Yes| V[Save reusable validated learning]
    Q -->|No| H[Human support handoff]
    H -->|Verified fix| V
    V --> M
    Q -->|Yes| C[Customer response]
    H -->|Pending| C
```

The prototype can use one private Meko datapack for the prototype, with distinct agent identities for attribution. Agents must search before solving. If team members use separate Meko accounts, an authorized maintainer promotes verified learnings to Collective Memory or shared knowledge before others can retrieve them.

See [Technical architecture](docs/architecture.md) for the integration design and [Demo and measurement plan](docs/demo-plan.md) for the testing protocol.

## Customer support flow

1. Start a conversation through the chatbot; optional categories help the customer.
2. Detect the issue category and assign the correct specialist.
3. Search the Meko datapack and knowledge base.
4. Use a relevant, approved fix only after checking the customer's actual case.
5. On a miss, use an LLM and authorized mock tools; collaborate with another agent if needed.
6. Escalate unresolved, sensitive or uncertain cases to a human.
7. Record only validated, reusable findings and promote them where needed.
8. Return a clear answer and track the resolution path and metrics.

## Demonstration

| Scenario | First-time resolution | Memory-assisted resolution |
| --- | --- | --- |
| Example | Finance investigates a paid-but-unconfirmed order with Technical | Technical handles a similar checkout issue and retrieves the approved fix |
| Resolution path | New reasoning and investigation | Retrieved resolution plus current-case verification |
| Response time target | 15 seconds | 5 seconds |
| LLM usage | Higher (to be measured) | Lower (to be measured) |

The response-time figures are illustrative targets from the meeting, **not benchmark results**. The team will report measured results from prototype runs.

## Prototype scope and status

- Chatbot-first interface; voice is a possible later enhancement.
- Three specialist agents with a shared memory and knowledge layer.
- Synthetic e-commerce support data; no real customer or payment records.
- Human escalation and approved-learning feedback loop.
- Measured comparison of cold and memory-assisted cases.

The repository now contains a runnable FastAPI chatbot, a deterministic synthetic investigator with optional real LLM calls, and a Meko MCP adapter. Local demo mode requires no credentials. Live Meko mode requires your own API key and datapack; it is not silently emulated. Unit and local MCP transport tests are included; live Meko Cloud access and benchmark results remain to be verified with your credentials.

## Run the prototype

### Windows (PowerShell or VS Code terminal)

From this repository's root directory:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.venv\Scripts\python.exe -m uvicorn buybuddy.app:app --host 127.0.0.1 --port 3000
```

Then open **http://127.0.0.1:3000**. If Python is installed without the Windows launcher, use `python -m venv .venv` instead.

### Linux / macOS

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
.venv/bin/python -m uvicorn buybuddy.app:app --host 127.0.0.1 --port 3000
```

### Docker

Copy `.env.example` to `.env`, then run:

```bash
docker compose up --build
```

The Compose profile binds port 3000 to loopback. The GitHub Actions workflow builds and starts a fresh Compose service, checks the HTTP endpoint, and runs a Chromium smoke test. Check the workflow result before marking Docker/browser tests passed.

## Connect your own Meko datapack (live mode)

1. Open [Meko Cloud](https://cloud.mekodata.ai/) and create a **private** datapack, e.g. `buybuddy-support-demo`. Use a test datapack, not personal or production memory.
2. Upload [support-policies.md](data/knowledge-base/support-policies.md) to its knowledge base and wait for indexing.
3. In Meko's Settings > API Keys, generate a key with the needed datapack access. Copy your datapack ID from its Connect dialog.
4. In the ignored local `.env` file, set:
   ```dotenv
   MEMORY_MODE=meko
   MEKO_URL=https://mcp.mekodata.ai/mcp
   MEKO_API_KEY=YOUR_MEKO_API_KEY
   MEKO_DATAPACK_ID=YOUR_DATAPACK_ID
   REVIEW_TOKEN=YOUR_OWN_RANDOM_REVIEWER_PASSWORD
   STATE_DB=.state/meko-demo.sqlite3
   ```
5. Restart the server, choose **Test connection**, and verify the live datapack check succeeds.
6. Optionally set `LLM_API_KEY`, `LLM_BASE_URL` and `LLM_MODEL` for actual LLM investigation calls. No key means the app uses mock evidence and rule-based investigation; its token count is unavailable on first-time cases.

Never paste actual API keys into GitHub, a chat, or app screenshots. Keep secrets locally. This app is a localhost-only hackathon prototype, not a production customer-facing deployment.

### Live demo walkthrough

- In a fresh test datapack, select **Payment, no order (BB-1001)**. Send the query, inspect the Finance → Technical handoff, evidence and cold search. Confirm the review checkbox, enter your local `REVIEW_TOKEN` in live mode, and select **Approve & save**.
- Wait for Meko to make the stored learning searchable if necessary. Start a new conversation. Select **Similar checkout issue (BB-1002)**. Technical searches the same datapack and should retrieve the approved learning originating from Finance. No new LLM call is needed when the exact playbook applies.
- Select **Existing order (BB-1003)**. A payment match is not enough to reuse a missing-order fix.
- Select **Duplicate charge (BB-2001)** to test human approval of an escalation-only playbook. The app never asserts that a refund actually occurred.
- See actual timing and measured token usage in the dashboard. Cold versus warm latencies are observational, not guaranteed.
- Separate Meko user accounts require the documented maintainer approval/promotion process; this app intentionally does not auto-promote memories.

## Verification

```bash
python -m unittest discover -s tests -v
```

The test suite uses synthetic commerce fixtures, local persistence, and a separate MCP-over-HTTP test server. That transport test exercises the actual SDK but is **not** a live Meko Cloud test. Test live credentials privately via the browser connection check; run the cold/warm walkthrough thereafter. The CI smoke test exercises local demo mode only. It reviews cold approval, warm cross-agent memory reuse, guardrails, human escalation, metrics and a mobile layout in Chromium and saves screenshots as workflow artifacts.

## Repository guide

| File | Purpose |
| --- | --- |
| `buybuddy/` | FastAPI service, routing, synthetic cases, persistent state and Meko adapter |
| `static/` | Responsive chat interface and measurement dashboard |
| `tests/` | App and MCP transport tests |
| [docs/architecture.md](docs/architecture.md) | Components, Meko datapack integration, data model, safeguards and implementation roadmap |
| [docs/demo-plan.md](docs/demo-plan.md) | First-time and repeat-case scripts, validation, metrics and acceptance criteria |
| [data/knowledge-base/support-policies.md](data/knowledge-base/support-policies.md) | Synthetic demo policies suitable for manual ingestion into a test datapack |

## Official Meko resources

- [What is Meko?](https://docs.mekodata.ai/concepts/what-is-meko/)
- [Datapacks and sharing](https://docs.mekodata.ai/concepts/datapacks/)
- [MCP tool reference](https://docs.mekodata.ai/reference/mcp-server/)
- [Quick start](https://docs.mekodata.ai/quick-start/)

> Hackathon goal: If one agent solved a problem yesterday, the next agent should be able to benefit from that validated learning today.


## Customer service and Finance Copilot

Open the root URL and choose **Customer** to chat with BuyBuddy about a synthetic case, or **Finance copilot** to inspect the persistent investigation inbox. Customer chat does not show internal memory details or approval controls. Cases are fictional and require a demo case ID (select a topic to load one); no real payment gateway or refund operation is connected. The copilot is a demonstration view, not an authenticated production employee portal.

The finance fixtures include payment/order mismatch (BB-1001/1002), duplicate charges (BB-2001/2002), pending refunds (BB-4001/4002), failed payments (BB-5001), and disputed authorization (BB-6001). The existing order and logistics guardrails remain intact.

**Demo sequence:** submit BB-1001 in Customer; switch to Finance copilot, inspect Finance and Technical evidence, confirm the synthetic review checkbox, and approve the reusable guidance. Switch to Customer, submit BB-1002, then return to the copilot and verify the originally Finance-authored learning is reused by Technical. Try BB-2001 or BB-6001 to see a human escalation; approving guidance does not issue a refund. Try BB-4001 and BB-4002 for refund-memory reuse. The investigation inbox is read-only and persisted to the existing SQLite state database, separated by provider mode. It exposes synthetic evidence only. The existing review endpoint still requires its configured token in Meko mode.

Metrics use actual server timings and observed model token counts, with skipped calls counted as zero and missing usage unavailable. Local mode is not evidence of live Meko performance. Run the existing CI browser workflow or `python scripts/browser_smoke.py` against fresh local state; it exercises both views, persistence, approval, rejection, warm memory, guardrails and mobile overflow.

## Final submission upgrade

The prototype supports known synthetic issue routing without a case ID, contextual
follow-ups, customer-safe response fields, model selection of evidence references
and bounded safe next steps, reviewer-selected guidance with an optional generalized
human observation, backend verification on every approval, an employee token gate
for all internal APIs when configured, memory write audit, and measured performance
charts. The public no-key local mode remains a fictional demo. Real Meko or LLM
calls require the reviewer token; unlock Finance copilot before testing either.

See [the final hackathon demo script](docs/final-demo.md) for the three-minute
walkthrough, isolated paired benchmark, private Meko verification and safe local
state archive. No credentials or benchmark claims are committed. The model can
choose safe, evidence-referenced guidance but cannot mutate payment or order state.
Memory reuse applies reviewer-selected guidance and validates current case conditions.
Human observations are displayed as non-executable context, not model instructions.

### Expanded synthetic scenario library

The `feature_niharika` integration adapts all 32 technical ticket examples from Dev Lohani's `feat_stage/devlohani` branch into the existing shared `BuyBuddy/v1` model (45 total fixtures, 15 issue types). The original TECH IDs are shown for attribution and traceability; use the corresponding BB-8xxx ID in chat. The Mini Store simulates a checkout issue without creating orders or collecting payment. The searchable scenario library supports all three agents and priorities. Technical runbooks are in `data/knowledge-base/support-policies.md`; update the private demo knowledge base manually if desired. No live memory is bulk-approved, no real infrastructure is modified, and all metrics use measured server time and reported token usage. Run `python -m unittest discover -s tests -v` for isolated synthetic coverage.

### Relational operational demo
SQLite now includes a versioned, deterministic e-commerce seed (see [schema and seed notes](data/operational/README.md)). The Operational Data Explorer lists/searches checkout and order references, while the Mini Store creates linked synthetic checkout/payment rows from catalog prices. SQL facts are read before memory validation and again before approval. No actual transactions or inventory mutations occur. Use the existing `STATE_DB` for demo state; Render free instances may reset it. Run `python -m unittest discover -s tests -v` to test the original flows, all 45 scenarios, data integrity, read-only enforcement, dynamic checkout, and stale-evidence rejection.

### Persistent operational storage and live provider verification

SQLite remains the default for local development. Set the **private** Render environment variable
`DATABASE_URL` to a dedicated PostgreSQL connection URL to store the operational
dataset, simulated checkouts, investigations, review status, metrics and learning audit
outside the web container. The same deterministic seed initializes an empty database once.
Do not set the URL to a shared production database: this app creates its own demo tables.
The switch does not automatically import an existing SQLite file; export any existing
runtime demo state first if it must be retained. A configured database failure stops startup
rather than silently switching to ephemeral SQLite. Free Render PostgreSQL is temporary
and expires; choose a durable provider for long-term operations.

For the existing private Meko and Groq integration, privately configure `MEMORY_MODE=meko`,
`MEKO_API_KEY`, `MEKO_DATAPACK_ID`, `MEKO_URL`, `LLM_API_KEY`,
`LLM_BASE_URL=https://api.groq.com/openai/v1`,
`LLM_MODEL=openai/gpt-oss-120b` and `REVIEW_TOKEN`. Use **Test connection** after unlocking
Agent Copilot to verify both provider reads and one bounded LLM response. A successful
connectivity check does not prove that memory writes or cross-agent reuse work.

Cross-agent demonstration on a fresh private test datapack:
1. Open BB-1001 as Finance, inspect the verified SQL evidence and approve its generalised guidance.
2. Open BB-1002 as Technical after indexing; confirm the same resolution ID, Finance → Technical, and zero model tokens.
3. Repeat BB-7001 (Finance, all three specialists) → BB-7002 (Logistics).
4. Verify different checkout IDs, matching learning ID and current evidence. Check actual measured
   latency rather than assuming memory search is faster. Never delete provider memory to force a cold result.

The PostgreSQL integration test uses a disposable database in GitHub Actions, while
`scripts.verify_live` remains the private actual-Meko verifier. No keys or connection strings
should be committed.

### Meko artifact-backed SQLite recovery (single-writer demo)

In configured Meko mode, SQLite stays the query engine; BuyBuddy uses the official Meko
Datapack REST artifact API to store compressed consistent SQLite backups, named by
namespace and UTC timestamp. The snapshot includes all seeded and simulated operational
rows, investigation history, metrics, and review audit. Uploads are content-addressed,
read back and checked by SHA-256; a private HMAC signing key binds a snapshot to its
namespace. Startup discovers the latest snapshot using the artifact listing, verifies
signature, SQLite integrity and foreign keys, and restores only into a missing local file.
A failed retrieval or corrupt snapshot blocks startup instead of silently reseeding.
A competing remote writer blocks sync; reconcile before proceeding. Keep one web instance
and one writer per namespace; do not use the CI namespace for a deployed service.

Use `MEMORY_MODE=meko`, the existing Meko credentials and reviewer token, plus
`MEKO_SNAPSHOT_ENABLED=true` (default) and a unique `MEKO_SNAPSHOT_NAMESPACE`.
Optionally set a stable `MEKO_SNAPSHOT_SIGNING_KEY` (otherwise uses REVIEW_TOKEN);
keep it private and stable across deploys or old backups cannot be verified.
Leave DATABASE_URL unset for this mode. The copilot storage panel shows the last
verified snapshot, sync result, restored state, count and SHA-256; authorized employees
can manually sync before a restart. All live write requests (checkout including related
orders/payments, chat investigations and metrics, customer feedback, and human review
decisions) serialize and immediately upload/read back the consistent SQLite snapshot
before returning a backup status. A review claim is separately checkpointed before an
external learning write to avoid blind duplicate attempts after recovery. Unchanged
state is deduplicated. The response and UI distinguish verified Meko durability from
local-only pending backup; do not repeat a committed operation to retry its backup.
Periodic five-minute retry and graceful shutdown flush remain fallbacks. A crash before
verification can still lose unacknowledged or pending writes; this is backup/recovery,
not a transactional remote database. Offline maintenance scripts are not web writes. Free Meko artifacts can expire after inactivity;
the app budgets up to 40 MB of listed namespace artifacts, at most 500 snapshots and 900 KB compressed per file; five maximum-size snapshots are reserved for employee/recovery operations. The latest verified snapshot is read back during periodic sync, while historical snapshots are left untouched to follow Meko Free's inactivity-based expiry. Missing size metadata is charged conservatively. Meko has a separate shared account storage limit; the app never deletes artifacts or upgrades a plan. Free Render may sleep, and history cannot be guaranteed if all artifacts are inaccessible after prolonged inactivity.
No plan upgrades or paid infrastructure are requested. Do not store actual customer data.

For a newly approved synthetic learning, a reviewer may explicitly opt into one-way
promotion to Meko shared knowledge. A successful private write is not treated as a confirmed
promotion unless the provider confirms the exact ID; no automatic promotion of old memories.

Protected CI mode `storage` performs a real artifact upload, verifies list and readback,
restores the exact synthetic checkout in a new SQLite file, and tests deduplication.
It uses only the dedicated CI namespace `buybuddy-niharika-ci`.


### Customer storefront and employee separation

Open `/` for the synthetic storefront: product catalog, guest shopping bag,
customer-only simulated checkout or optional support problem, own orders, refunds,
and order-linked support chat. Open `/employee` for the authenticated support
copilot and internal demo lab. In live mode all former global case/order,
investigation, metrics, review, storage and provider-test endpoints require the
employee REVIEW_TOKEN. Public customer APIs use a separate HttpOnly SameSite
guest cookie, signed with a domain-separated HMAC. Set optional
GUEST_SIGNING_KEY securely; otherwise REVIEW_TOKEN supplies a stable key.
Unconfigured local development sessions reset when the process restarts.

Legacy guest checkouts use an opaque, random guest customer ID in existing SQLite
tables, and conversations carry a guest ID in their existing investigation
payload. No schema change is needed to restore older Meko snapshots. Only own
purchases and a small explicitly labeled fixed set of seeded examples are
visible. Arbitrary order/ticket lookups and employee operations are denied.
Customer messages aren't persisted verbatim; assistant context and feedback
are recoverable. Guests can browse and use read-only sample purchases, but new checkouts and retries require a signed-in demo customer. This is synthetic demo authentication, not production account security. Live guest writes are bounded by a per-guest and global hourly
limit and stop near the namespace storage budget; these process-level time limits
reset on restart. Employee access is separate; never share REVIEW_TOKEN.
Normal checkout simulates a confirmed order; the optional issue simulates
a captured payment with no order. No real payments, refunds or fulfillment occur.
Immediate Meko snapshots still protect checkout, investigation and review writes.

### Storefront update — accounts and corrective action

Open **Account** in the store header and choose Guest, Customer, or Employee.
Customer registration uses a fictional username and a demo-only password (no email
or payment details); guest purchases are transferred on registration. Signing in
on another browser restores that account's purchases. Passwords are stored as
salted PBKDF2 hashes with a server-side pepper when a signing or reviewer secret
is configured. Do not reuse a real password. Employee access remains separately
protected by the configured reviewer token; the storefront transfers it only
for immediate navigation to the employee page, where it is removed from session
storage. These are demonstration accounts, not production identity management.

**Working repair walkthrough:** add a product to the bag, open Optional demo
scenario, choose the missing-order simulation and place the demo order. Click
Restore my order in chat. The assistant searches memory first, checks payment,
order, line items and reconciliation, then atomically creates the missing
synthetic order and shipment booking, without adding any payment. My Orders
refreshes. The same checkout cannot be repaired twice. Shared seed examples
remain read-only. Duplicate charges, disputes and unknown eligibility remain
human-review cases. No real payment, carrier or customer system is connected.

In the employee queue, inspect the investigation and click **Approve & share**.
Optional corrections and irreversible promotion beyond the shared datapack are
collapsed under Edit learning or sharing options. A repaired case is revalidated
against its persisted corrective-action receipt and current payment/order data
before learning is saved. The generalized verified action contains no account
or purchase identifiers. Another checkout with the same issue can use the
approved learning with a different agent; metrics report trace steps, latency
and measured model tokens. New account/repair tables are included in SQLite
snapshots; previous snapshot schemas are accepted and upgraded on startup.
Keep the private signing secrets stable. Demo account registration and repairs
consume the same bounded free snapshot budget.


### Corrective support actions across all three agents

Open the shopping bag, expand **Optional demo scenario**, and choose one of the
four supported simulated problems. Explain the issue in your own words in chat
or select the suggested action. The assistant identifies the purchase, searches
Meko first, validates current operational evidence, then performs a strictly
scoped, authorized action:

| Agent | Demo issue | Verified corrective action |
|---|---|---|
| Finance | Refund pending | Match the confirmed mock gateway settlement and reconcile the refund ledger; no second refund |
| Logistics | Paid order stuck before dispatch | Release the explicitly approved warehouse hold and record carrier tracking and estimated delivery; not a delivery confirmation |
| Technical | Checkout 502 | Refresh the authorized simulated promo cache and verify a healthy service; retry only after customer confirmation, with one simulated payment |
| Finance / Technical | Payment captured, no order | Restore the missing order using the existing captured payment |

These are real database mutations in a fictional shop, not integrations with
real payment gateways, delivery carriers or production services. Sample
purchases stay read-only; missing authority, inconsistent evidence, stock
shortages, charge disputes and unconfirmed settlements go to human review.
Follow-up questions reuse the current purchase and investigation without
another model call or snapshot. New investigations use the bounded LLM
decision on a Meko miss; approved learnings can skip model calls. Employee
approval remains a single **Approve & share** step, with current receipt
revalidation and optional edits. The protected Render verification checks each
agent against actual Meko and Groq, current scoped customer records, follow-ups
and verified backups, without automatically approving learning or exceeding
the free demo snapshot budget.


### Username-first accounts and destination-aware delivery

Guests may browse products, maintain a bag and explore sample support. At checkout,
they must continue as a customer using a unique fictional username (3–24 letters,
digits, hyphens or underscores). First use creates the account; later use returns to
the same account. A password of at least eight characters is optional for new
accounts; existing password-protected accounts always require their correct password.
A passwordless demo username is **not secure identity verification**: anybody who
knows it can see the corresponding synthetic history. Do not enter real personal
information, credentials, card numbers or addresses.

Select one supported Indian city at checkout. The illustrative Tier 1 / Tier 2
service-area catalog is the server-side allowlist; unsupported cities are rejected.
The selected city and tier persist with the checkout, including if a payment or
technical repair subsequently creates the order. A fictional Tier 1 delivery
estimate is three days and Tier 2 five days, not a real shipping guarantee.
Tracking messages use the actual simulated shipment state, stored destination,
ETA and warehouse-hold reason. Unknown delay causes are not invented. The city
table is included in signed Meko snapshots; older backups remain restorable, and
old purchases without destination data are not assigned invented destinations.

### Mock gateway checkout and the hackathon benchmark

Customer checkout now presents a signed quote and a separate simulated UPI/card/net-banking payment screen. The server derives prices and destination from validated inputs; no real card numbers, UPI IDs, PINs, or money are accepted. The gateway and commerce payment records are independently represented in SQLite/PostgreSQL. An optional synchronization scenario captures the mock payment but leaves the commerce projection failed. The support agent verifies both ledgers and restores the order with a single, idempotent simulated transaction. Legacy demo orders remain compatible.

Run the 36-ticket rehearsal with `MEKO_SNAPSHOT_ENABLED=false python -m scripts.verify_hackathon_benchmark --local`. The protected actual Meko run uses the configured existing datapack and Groq with isolated temporary SQLite databases, so no live customer records or snapshot capacity are consumed. It includes 15 issue families, 21 repeats, 12 mock-gateway customer checkouts, cross-agent retrieval and scripted human approval/escalation. The report classifies true memory misses and memory-assisted cases by observed retrieval path; an initial case may already be warm. Token counts and timings are actual engine measurements; approval and indexing delays are excluded. The employee benchmark is protected separately from live investigation metrics. Human escalation cases are not counted as completed fixes. No knowledge promotion outside the existing datapack is attempted.

## Unified hackathon branch

See [integration decisions and safeguards](docs/unified-branch.md). The employee workspace now links to /logistics, and the shopping assistant offers catalog-based product guidance.

### Evidence-first architecture branch
See [the architecture contract](docs/ontology-architecture.md) for typed agent responsibilities, evidence ontology, safe corrective actions, learning versioning and the 36-ticket isolated benchmark. Existing Meko history remains intact; the local benchmark and prior actual Meko results are clearly labeled separately.
