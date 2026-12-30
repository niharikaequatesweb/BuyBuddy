# BuyBuddy evidence-first agent architecture

## Purpose
This branch is based on the unified Finance, Technical and Logistics prototype. It does not change the live service, hosted DB, Meko datapack or teammate branches. It uses the existing FastAPI/SQL/Meko interfaces and free hosting footprint; no separate vector DB or graph service is needed.

### Decision pipeline
1. Identify the scoped checkout and determine the eligible lead specialist.
2. Search shared Meko memory and knowledge (or explicitly local memory in test mode); retrieval errors are not cache misses.
3. Ground required conditions in scoped SQL evidence. Build a typed checkout/payment/order/refund/shipment/technical-event ontology and record relationships.
4. Check specialist read contracts; record the responsibility, evidence and handoff from the lead to collaborating specialists. These are deterministic orchestration contracts, not independently deployed or autonomous worker processes.
5. Validate candidate memory against current evidence, policy, validity window and approved supersession history. On a miss, the bounded LLM may select a supported next step; it cannot approve an action.
6. Distinguish read-only status and support requests. Only owned synthetic purchases may invoke corrective tools. The tools independently check transaction ownership, current records, synthetic authority and idempotent receipts. Status questions must not modify the order.
7. Persist the decision trace, review request (when required) and metric in one transaction. An action has its own durable receipt and transaction; this is not a distributed transaction with Meko.
8. A human can approve reusable guidance or verified action evidence. Newly approved records have a 90-day validity window, approval time, provenance and optional supersession. Approved supersession markers are retained in the existing learning audit; old records are not deleted. Pre-existing correctly validated v1 learning is readable for backward compatibility. Revocation without a replacement and external-provider-wide concurrency control are future work.

## Outcome contract
- **verified_action:** an actual corrective receipt verified against current simulated operational state (e.g. restored order, reconciled refund, released dispatch, repaired checkout). Dispatch does not mean delivery; repaired checkout does not mean purchase completed.
- **verified_status:** confirmed existing order or failed payment/no captured charge; no correction claimed.
- **diagnosed:** evidence supports the finding but no verified corrective receipt.
- **pending_outcome:** e.g. refund settlement pending.
- **human_review:** escalation required; review approval shares guidance, not authorization to move money.
- **blocked_evidence:** evidence is missing, contradictory or retrieval failed.
Existing history is shown as legacy unclassified and not relabeled as a new-contract verified action.

## Run without existing data
From the repository root, use a new temporary directory for application state. Set MEMORY_MODE=local and do not set Meko, production database or LLM credentials. 
```sh
python -m unittest discover -s tests -v
python -m scripts.architecture_benchmark --out .state/architecture-local.json
```
The committed local benchmark was measured on 18 isolated pairs (36 investigations), with a separate fresh SQLite database per pair, approved learning between phases, a different checkout for the repeat, and actual synthetic receipts in the three corrective pairs. Fifteen fixture issue families and three corrective journeys; no actual Meko or LLM in this run. Latency is environment-specific, and model savings cannot be claimed from the local run. The employee dashboard labels this separately from the previous Meko report.

## Before deploying
- Review the isolated branch with all three teammates.
- Run the disposable PostgreSQL integration and verify snapshots restore the full event/learning audit.
- Run a controlled actual Meko benchmark using a dedicated empty test datapack (do not clear or write to the current datapack merely to create a cold control). Have the team confirm the test datapack, quota and credentials.
- Verify customer and employee browser flows, free service settings, existing backup status and rollback commit. Switch the live service only after validation.
- For deployment, preserve the existing Meko configuration and PostgreSQL/SQLite data. No schema migration is required; the new ontology and decision payload are additive JSON fields in existing tables.

## Remaining engineering work
Real distributed orchestration and replay, an explicit human-action approval system for real financial actions, provider-wide memory revocation/reconciliation, real auth and isolated production tenancy, tracing/alerting and online evaluation are out of scope of this synthetic demo iteration. Never portray scripted reviewer approval as actual employee approval, or fixture diagnosis as customer resolution.

## Protected release gate for the original 36-ticket challenge
The release workflow runs the same 15 problem families and 36 independent customer/support tickets from the previous benchmark against the decision-v1 architecture. All 15 initial queries must be actual cold retrievals, all 21 repeat tickets must retrieve the exact approved record, and all 12 corrective actions must have independent receipts. The reviewer is scripted; escalation is never counted as a completed action.

The workflow does not reuse or clear the production Meko datapack. In the existing `niharika-private` GitHub environment, configure:
- `MEKO_TEST_DATAPACK_ID` (secret): a fresh dedicated private test datapack in the existing free/hackathon allowance. Keep `MEKO_DATAPACK_ID` (production) unchanged. Existing Meko key must have access to the test pack.
- `MEKO_TEST_FREE_QUOTA_CONFIRMED=true` (environment variable): only after confirming both Meko and Groq remain within the free allowance; no paid upgrades.
- `RENDER_FREE_BUILD_CONFIRMED=true` (environment variable): only after confirming remaining included Render build and bandwidth quota, and no paid pipeline overage (no payment method or zero spend limit). Free instance plan alone does not guarantee zero charges.
- Existing protected credentials (Render, reviewer, Meko, Groq) stay in the existing environment. If branch restrictions apply, explicitly allow only the architecture branch in addition to the existing trusted branches. No secret values in logs or source.

A push with both `[verify-meko-architecture]` and `[deploy-architecture]` markers requests the gated release. The four standard CI jobs must succeed before protected Meko verification. The release job accepts only the completed actual-Meko artifact for the same SHA and workflow run. It verifies the existing free service, snapshots the current state, authenticates and validates the signed backup on the ephemeral runner, and compares all prior table-row fingerprints with the restored live snapshot. Raw snapshots and fingerprints never appear in logs or artifacts. No data reset, deletion, credential replacement, new infrastructure or plan change occurs. If preflight is uncertain, release stops; if post-release verification fails, preserve both backups and inspect the live state before any retry. A second run on a partially written test datapack must not be used as a cold control.

The actual Meko report will be available as a sanitized GitHub Actions artifact (`buybuddy-architecture-meko-verified`) after a successful run. The existing historical Meko report remains distinct; do not label local results as actual Meko.

## Existing datapack: expanded 60-ticket verification (one authorized free run)

The new retrieval-only job replaces the dedicated empty-datapack prerequisite for
this release. It exercises the 36 original tickets, six extra scenarios each for
Finance, Technical and Logistics, and two independent three-agent same-checkout
journeys (six tickets). The extra cases vary the actual existing fixture evidence,
status-only intent, claim discrepancy, approval gate and corrective receipts; they
do not invent support for new operational issue families. All 15 existing issue
families are covered. Actual provider searches can produce hits or misses; an
existing hit is never artificially suppressed to manufacture a cold comparison.

Only conversation creation (labeled benchmark metadata), memory search and
knowledge-base search are allowed at transport level. No memory_add, promotion,
deletion, production orders, or learning approvals are performed. Temporary SQL
records, simulated gateway payments and receipts never leave the runner. The
local fixture simulation is clearly separate. No fresh-learning or causal
cold/warm savings claim is made; no cold metrics if no misses were observed.
Free quota was explicitly confirmed for this run; no paid upgrades or new resources.

Commit markers [verify-existing60] and [deploy-existing60] trigger the protected
existing-datapack test and gated release. The artifact is sanitized and exact SHA
and run validated. Four ordinary CI jobs must also pass. The existing Render
service and free plan are verified, old signed snapshots retained, and prior rows
compared before and after release. On the exact live revision, a signed report is
appended to the existing op_meta table (no schema migration). The protected
employee dashboard reads it separately from local and historical reports; signed
publication and backup readback must both succeed. Do not retry uncertain provider
or release writes. A reviewer token alone cannot publish evidence.
