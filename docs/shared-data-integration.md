# Shared operational data integration proposal

Target: feat/logistics-agent. Reference: feature_niharika:data/operational/schema.sql. This is a design proposal, not a deployed integration.

## Phase 1: API adapter
Keep the existing Node/Express UI and legacy PostgreSQL mode. Add an opt-in shared API mode with BUYBUDDY_API_URL and a server-only service credential. Do not require DATABASE_URL or initialize legacy tracking tables in shared mode. Fail closed if the shared backend is unavailable; never silently create a second source of truth. Do not expose credentials to browser code.

## Proposed contract (requires implementation on the Python backend)
- GET /api/internal/logistics/orders/:orderId: return order_id, status, shipment_id, carrier, estimated_date, reason, destination city and payment eligibility summary. IDs are opaque strings, not integers. Return 404 for unknown orders.
- GET /api/internal/logistics/orders/:orderId/events: return shipment events without writing any data.
- POST /api/internal/logistics/orders/:orderId/actions: authenticated action request with action, expected_status, idempotency_key; validate allowed transitions, use atomic transactions, return 409 on conflicts. Returns and refunds require an agreed extension to the shared schema and finance approval; do not mark money refunded from logistics.
- Use scoped service credentials, customer ownership checks on customer-facing routes, employee authorization for mutations, bounded timeouts and redacted logs. No generic SQL endpoint.

## Mapping
Legacy orders.id -> orders.order_id (TEXT); customer_name -> customers.display_name via checkouts.customer_id; payment state -> payments via checkout_id; shipment state -> shipments via order_id; tracking history -> shipment_events via shipment_id. Tracking number/AWB and return inspection are not in the referenced schema; agree additive migrations before implementing. Do not fabricate those values.

## Phase 2: shared PostgreSQL
Provision or locate a permitted instance first. Use a disposable database for tests, migrate existing SQLite data with verified counts and foreign keys, then switch DATABASE_URL only after validating backups. Current Python SQLite snapshot mode is incompatible with PostgreSQL; design and test replacement recovery before switching. No new paid service without approval. Prefer API ownership over direct writes across agents.

## Acceptance checklist
- [ ] Legacy mode regression tests
- [ ] Shared mode starts without legacy DB and rejects missing credentials
- [ ] Unknown order, opaque ID, timeout and unauthorized access tests
- [ ] Tracking GET has no side effects
- [ ] Duplicate action idempotency and concurrent transition tests
- [ ] Finance approval for refunds; no real money movement
- [ ] Synthetic cross-agent order fixture and actual Meko memory reuse test
- [ ] Verify live backend health, persistence and recovery before deployment

No runtime changes are included in this proposal. Existing Render 502 and unverified PostgreSQL availability remain blockers.
