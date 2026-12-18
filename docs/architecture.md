# BuyBuddy technical architecture

Design baseline: ContextCon Track 2, meeting dated 6 December 2026. This document describes the target architecture. The repository implements a local synthetic prototype and a real MCP client adapter; Meko Cloud credentials and actual benchmark results have not been validated. The implementation uses memory_search and knowledgebase_search explicitly rather than context_search, and stores only reviewer-approved synthetic playbooks.

## Component responsibilities

| Layer | Responsibility |
| --- | --- |
| Chatbot UI | Natural-language support chat, optional category shortcuts, customer-facing updates and escalation status |
| Orchestrator | Assign a ticket ID, identify intent, route to one or more specialists, maintain ticket state and enforce search-first |
| Finance agent | Verify payment/refund status with authorized tools; handle billing and transaction questions |
| Technical agent | Investigate account, checkout and order-processing issues; verify order state and technical symptoms |
| Logistics agent | Verify shipping, delivery, return and replacement status |
| Meko memory adapter | Retrieve user/agent context, collective learning and searchable policies; save validated durable findings |
| LLM | New reasoning on a failed or unsuitable retrieval; formulate a grounded response |
| Human review | Resolve exceptions, approve reusable learning, promote verified items for broader retrieval |
| Metrics | Record route, memory result, elapsed time, model usage, tool calls, escalation and verification outcome |

A support case is not automatically a reusable resolution. Tickets contain customer-specific state; reusable learning contains the generalized, verified troubleshooting approach.

## Meko integration design

Meko's datapack is the scope for agent conversation records, durable memories and searchable knowledge. Use a private test datapack called `buybuddy-support-demo` and distinct agent IDs (`finance`, `technical`, `logistics`) for attribution. Do not put API credentials in Git.

Proposed setup:
1. Start local Meko on a supported environment or use Meko Cloud, following the official [quick start](https://docs.mekodata.ai/quick-start/).
2. Create a private test datapack. Record its ID in application configuration.
3. Configure the MCP client with the documented endpoint and authentication; do not assume a hard-coded schema from this design.
4. Upload [synthetic support policies](../data/knowledge-base/support-policies.md) into the knowledge base and confirm indexing.
5. Verify that each agent can retrieve the intended knowledge. For same-user agents, search can span agent namespaces. If agents use separate user accounts, explicitly promote appropriate validated learning to Collective Memory/shared knowledge with owner or maintainer privileges and test retrieval from a second account.
6. Use documented MCP tools for context and memory rather than directly accessing Meko's internal database.

Relevant tools (consult the current [MCP reference](https://docs.mekodata.ai/reference/mcp-server/) for parameters and authentication):

| Tool | Intended use |
| --- | --- |
| `context_search` | Search across memory, knowledge and conversations; check source status, not just whether the results are empty |
| `memory_search` | Retrieve durable memories, including result IDs and relevance evidence as needed |
| `knowledgebase_search` | Retrieve support policies and runbooks |
| `memory_add` | Save a short verified reusable finding, including metadata where supported |

Meko ranks results with hybrid retrieval. A high-ranked result is a candidate, not proof it applies. The orchestrator checks symptom, conditions, policy freshness and ticket-specific evidence. Tune any score threshold against labeled demo cases rather than relying on a universal similarity score.

Meko's same-account agent namespaces and cross-account collective memory are different: a private memory written by one member is not automatically visible to every other member. For cross-account demos, use the documented promotion process and record the review. See [Datapacks](https://docs.mekodata.ai/concepts/datapacks/) and [Memory](https://docs.mekodata.ai/guides/working-with-memory/).

## End-to-end workflow

```mermaid
sequenceDiagram
    participant C as Customer
    participant O as Orchestrator
    participant A as Assigned agent
    participant M as Meko datapack
    participant B as Collaborating agent
    participant H as Human reviewer
    C->>O: Payment went through, no order
    O->>A: Route to Finance with case context
    A->>M: Search memory and policies
    M-->>A: Existing context / miss
    alt Approved relevant match
        A->>A: Verify current case and conditions
    else No safe match
        A->>A: Investigate with LLM and authorized tools
        A->>B: Request technical order-state check
        B->>M: Search shared context
        B-->>A: Verified order-state finding
    end
    alt Validated resolution
        A->>M: Store generalized resolution candidate
        H->>M: Review and promote when required
        A-->>C: Evidence-based answer
    else Unresolved or sensitive
        A->>H: Escalate with case summary
        H-->>C: Follow-up after review
        H->>M: Save approved reusable fix
    end
```

### Resolution record (application-level example)

This is a suggested structured payload to serialize into a durable memory or store as an indexed runbook entry. It is **not** an official Meko API schema.

```json
{
  "resolution_id": "RES-DEMO-001",
  "symptom": "Payment successful but order not confirmed",
  "issue_categories": ["finance", "technical"],
  "applicability": ["Payment captured", "Matching checkout session", "Missing order record"],
  "checks": ["Confirm payment status", "Check order lookup by checkout reference", "Avoid duplicate charge"],
  "verified_resolution": "Route the captured-payment and missing-order mismatch to authorized order reconciliation; confirm outcome before reporting success.",
  "validation_status": "approved",
  "validated_by_role": "human_reviewer",
  "policy_version": "demo-v1",
  "source_case_ref": "SYNTHETIC-CASE-01"
}
```

Use opaque IDs; omit actual names, email addresses, phone numbers, passwords, full card numbers, payment tokens and sensitive transaction details from reusable learning. Keep necessary case records separately under appropriate access control.

## Guardrails

- **Search first:** each new case and specialist handoff begins with retrieval, including policy checks.
- **Fail closed:** retrieval failure is not a proven memory miss; log the failure and use the appropriate safe fallback.
- **Verification before reuse:** distinguish similar symptoms from identical causes; do not blindly replay an old fix.
- **No invented actions:** never tell a customer a refund, order creation or delivery update happened without corresponding tool evidence.
- **Human authority:** escalate high-risk, uncertain, unauthorized or unresolved cases. Human-approved records may be shared; unverified speculation must not become reusable guidance.
- **No duplication:** before storing, search for an existing resolution and update/version it through the application workflow where appropriate. Meko's direct memory write is not assumed to deduplicate.
- **Data minimization:** synthetic data only for the demo, private datapack, secrets in environment variables, and apply permissions in the backend.
- **Traceability:** record which memory or document was retrieved, which agent applied it, and current case verification outcome. Keep customer-facing output separate from internal traces.

## Proposed implementation order

1. Define mock e-commerce orders/payments/shipments and the synthetic knowledge base.
2. Build the chatbot and orchestration API, then the three specialist roles.
3. Implement Meko MCP integration and verify shared retrieval between specialists.
4. Add LLM fallback and mock verification tools; enforce the validated learning write path.
5. Add the human review queue, approval and sharing process.
6. Add timing, model usage and resolution audit events.
7. Run the cold/warm demo and report results with limitations.

Dependencies and framework choices remain open; select them before implementing the prototype. Use a text chatbot first. Voice may be evaluated after the memory workflow works.
