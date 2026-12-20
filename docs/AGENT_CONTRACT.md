# Proposed agent integration contract

This document is an initial convention based on the two Python prototypes, not an implemented API.

## One flow

1. Router identifies the eligible specialist using the normalized issue and conversation context.
2. Shared memory provider searches approved learnings and knowledge before new reasoning. Retrieval errors are distinct from a genuine miss.
3. Agent checks applicable evidence and produces a bounded, synthetic result. Handoff carries the issue, evidence and relevant learning reference.
4. Uncertain or sensitive issues go to human review. No production commerce actions are permitted.
5. Only verified, approved and generalized learnings are added to shared memory.
6. Customer receives a safe answer; employee view receives permitted evidence and traces.

## Request and result convention

| Shared request field | Meaning |
| --- | --- |
| `message` | Customer query; no credentials or personal data |
| `category` | Optional agent hint: finance, technical, logistics |
| `active_case`, `active_ticket` | Optional synthetic conversation context |
| `customer_view` | Restricts internal information in the response |

| Shared result field | Meaning |
| --- | --- |
| `kind`, `case_id`, `ticket_id`, `agent` | Case status and routing identifiers |
| `path` | first_time, memory, retrieval_error, or followup |
| `reply` | Evidence-grounded customer-safe answer |
| `evidence`, `events` | Synthetic evidence and agent trace, employee only |
| `human_required`, `review_pending` | Approval and escalation flags |
| `memory` | Applicable approved learning reference, employee only |
| `metrics`, `llm` | Actual server latency, actual model usage when measured, employee only |

Niharika's current routes (`/api/chat`, `/api/review/{ticket_id}`, `/api/investigations`, `/api/metrics`, `/api/memory`, `/api/check`) are the proposed compatibility target. Finalize API choices in an integration PR.

## Shared memory

Use one approved canonical learning shape (Niharika's existing `BuyBuddy/v1` as proposed baseline): `schema`, `resolution_id`, `issue`, `conditions`, `resolution`, `validation`, `policy_version`, `source_agent`, `source_ticket`. Reviewer guidance may be stored only after verification. Dev's `learning_id` / `issue_type` / `root_cause` records will need an explicit mapping and verified evidence conditions before sharing. No one should assume that different schemas or datapacks automatically interoperate.

Search and learning writes belong to the common provider. Logical agent IDs identify authorship, not separate-account permissions. Do not treat retrieval failures as misses or approve uncertain writes.

## Measurement and safety

Measure elapsed time and reported provider token usage; when usage is missing report it as unavailable. A warm path that skips model calls can record zero model tokens. Do not present simulated time or tokens as measured performance. Keep synthetic fixtures separate from production data and require reviewer authorization for live testing.
