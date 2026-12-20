# BuyBuddy synthetic support policies

Prototype knowledge-base seed (demo-v1). These are fictional demo policies, not real retailer rules. Import into a private test Meko datapack's knowledge base. Do not upload customer data. This document intentionally does not contain the full novel payment/order mismatch resolution, so the cold demo can learn it during testing.

## Finance
- Confirm transaction status using the authorized synthetic payment lookup before describing the result.
- A pending or failed payment does not prove a refund or settled charge.
- Do not request card numbers, PINs, passwords or one-time codes.
- Duplicate-charge complaints require evidence and human review when there is uncertainty. Never promise a refund unless its status is verified.

## Technical
- Gather the issue category, checkout reference and observable symptoms without requesting sensitive credentials.
- Check authorized mock service status and order information before concluding that order creation failed.
- If technical problems involve payment or fulfillment, hand off verified context to the relevant specialist rather than repeating investigations.
- Do not create a duplicate order or tell a customer an order exists until it is confirmed.

## Logistics
- Verify the synthetic shipment record before stating tracking or delivery status.
- For missing, delayed or disputed delivery, follow the applicable mock status and escalate when the available tools cannot confirm an outcome.
- Only communicate return/replacement approval when the recorded demo policy and verified case state support it.

## General
- Search approved past resolutions and policies before performing new investigations.
- Use only applicable and current guidance; check real-time case facts separately.
- Store only validated generalized learnings, not sensitive or customer-identifying details.
- If evidence is insufficient or action is unauthorized, escalate with a concise case summary and the checks performed.


## Technical diagnostic runbooks (adapted from Dev Lohani)
All evidence is synthetic, read-only; do not apply remediation or claim an action was executed.
- Webhook order sync: verify captured payment, missing order and dead-letter status. Human reconciliation approval required; no automatic replay.
- Checkout 502: inspect gateway status, promo endpoint and cache indicator; verify checkout before suggesting retry.
- Authentication delivery: review delivery status and resend limits; never request codes or bypass limits.
- Stale cart: compare cart versions and verify subtotal before checkout.
- iOS crash: verify app version and missing tracking field; offer web view and hand off shipment verification to Logistics.
- Search timeout: check synthetic latency, replica lag and cache indicator; refer infrastructure changes to authorized staff.
- Duplicate charge: human Finance reconciliation only.
- Enterprise SSO: authorized identity administrator review; no authentication bypass or config changes.

## General

### BuyBuddy shopping guidance

1. **Help the shopper choose.** Be a friendly, reliable shopping assistant. Find products that fit the shopper’s needs, preferences and budget.
2. **Understand the requirements first.** Before recommending products, ask about missing details that affect the choice, including budget, intended use, preferred brands and essential features.
3. **Compare the best matches.** Prioritize options within budget. Show each product’s price, key features, pros and cons. Explain which trade-offs matter for the shopper’s intended use.
4. **Verify current facts.** Check current retailer or catalog data for prices, availability, discounts and offers. Include relevant conditions. Never invent details. Say exactly what you cannot verify and label demo data clearly.
5. **Offer alternatives.** If an item is unavailable or over budget, suggest good-value options with similar features within budget. Explain any compromises. If no match is verified, say so.
6. **Respect the shopper’s decision.** Stay friendly, polite and professional. Honor preferences and never pressure anyone to buy.
7. **Follow up thoughtfully.** After recommending products, offer further comparisons, alternatives or help with the purchase. Remember preferences throughout the conversation, avoid repeated questions and stop when the shopper is done.
