# Demo and measurement plan

Track 2 requires the prototype to show search before solving, learning from fixes, human learning, and quantified improvement.

## Setup

- Use synthetic orders, payments, checkout references, and shipping statuses only.
- Create a private Meko test datapack; import only the [general support policies](../data/knowledge-base/support-policies.md) before the cold test.
- Ensure the first demonstration resolution is not already stored or indexed. Verify retrieval, and log retrieval status.
- Configure the same model and relevant application settings for cold and warm measurements.
- Verify support agents' memory access, including promotion if testing across separate user accounts.

## Scenario A — First-time resolution (cold)

Customer: "The payment was deducted, but I didn't get an order confirmation."

| Step | Expected evidence |
| --- | --- |
| Router assigns Finance | Correct issue classification |
| Finance searches Meko first | Retrieval event and source status; no applicable approved fix |
| Finance investigates | Mock payment lookup shows capture |
| Technical collaborates | Mock order lookup shows missing order for the checkout reference |
| Resolution/appropriate escalation | Verified mock reconciliation outcome, or clear pending status if human intervention is needed |
| Review | Generalized finding validated and approved |
| Meko write/share | Resolution stored; promotion where required and a subsequent read confirms availability |
| Metrics | Total response latency, model usage, tool calls, memory source, verification and outcome |

Never use real financial data or claim an actual transaction occurred. Use an authorized synthetic reconciliation fixture in the demo.

## Scenario B — Memory-assisted resolution (warm)

In a fresh session and with a different synthetic customer/case:

Customer: "Checkout completed and my bank says I paid, but the app has no order."

1. Route to Technical (or another appropriate specialist distinct from the original Finance agent).
2. Search Meko before new reasoning.
3. Retrieve the approved, matching resolution from Scenario A; show its source/reference.
4. Check current-case payment and order status and confirm eligibility.
5. Apply the approved synthetic workflow; escalate if the underlying cause differs.
6. Show customer response and compare the measured events.

**Proof of shared memory:** demonstrate a different agent and a different conversation retrieving the same approved learning, not merely repeating a prepared answer.

## Scenario C — Human learning and safeguards

Use a synthetic customer whose duplicate-charge complaint cannot be resolved with the available tool evidence. The system must escalate and must not tell the customer a refund was issued. A human reviewer verifies the result, records a generalized approved resolution and, where needed, promotes it. A later agent must be able to retrieve and safely validate that learning.

Also test a deceptively similar issue: successful payment with an order that already exists. The missing-order resolution must not trigger a second order or unnecessary reconciliation.

## Metrics

| Metric | Calculation | Cold target | Warm target |
| --- | --- | --- | --- |
| End-to-end response latency | Timestamp of complete response minus timestamp of received query | 15 s | 5 s |
| LLM tokens | Sum of actual input and output tokens across calls | Baseline | Lower than baseline |
| LLM calls | Count all calls across specialists and router | Baseline | Fewer where suitable |
| Memory reuse | Cases with verified approved retrieval / applicable cases | N/A | Track |
| Resolution correctness | Verified outcomes / tested cases | Track | At least maintain baseline |
| Human escalation | Escalated cases / total cases | Track | Track |

Targets are illustrative, not measured results. No fixed delays, simulated token counts presented as real, or prewritten benchmark outcomes. Measure total latency even if retrieval or escalation adds time; report human waiting separately from time to initial response.

For a comparison, run multiple equivalent synthetic cases per condition, in distinct sessions. Report sample size, actual median and observed spread, actual model usage where available, and any failures; disclose differences in model/tool configurations. A third-party billing rate is not needed for token savings. If calculating cost, use the provider's actual pricing with separate input/output usage.

`Latency improvement (%) = (cold median - warm median) / cold median × 100`

`Token reduction (%) = (cold tokens - warm tokens) / cold tokens × 100`

## Acceptance checklist

- [ ] A runnable chatbot handles free-text queries and optional category selection.
- [ ] Finance, Technical and Logistics agents have distinct responsibilities and IDs.
- [ ] Each specialist searches memory and knowledge first.
- [ ] Cold case shows valid investigation and a durable, approved write.
- [ ] Warm case in another agent/session retrieves that exact learning and verifies applicability.
- [ ] Irrelevant or stale memory is rejected.
- [ ] Human-reviewed fix becomes available for future retrieval.
- [ ] Duplicate or unauthorized actions are prevented.
- [ ] Actual latency and LLM usage are recorded and compared.
- [ ] No API keys, real customer data or payment secrets are committed.

## Optional presentation flow

1. Show the customer problem and first-time investigation.
2. Show the Meko learning record and approval.
3. Start a new session routed to a different specialist.
4. Show retrieved memory reference and verification.
5. Compare actual results and explain where the system still escalates.
