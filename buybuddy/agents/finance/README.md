# Finance agent

**Working branch:** `feature_niharika`

Scope: payment capture/failure, duplicate charges, refund settlement, disputes and payment/order reconciliation. Coordinate with Technical when payment is captured but no order exists; coordinate with Logistics when a paid order has not shipped.

For the finance PR: move or adapt finance-specific fixture/playbook logic from the existing `buybuddy/cases.py` / engine; retain the shared guardrails. Never issue an actual payment or refund in the prototype.
