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
