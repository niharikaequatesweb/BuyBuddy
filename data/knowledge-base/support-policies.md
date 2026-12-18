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
