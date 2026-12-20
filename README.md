# BuyBuddy Logistics Agent
This Node service uses the **existing BuyBuddy operational PostgreSQL database**. It does not create a second database and never creates/replaces the core `orders` table.

## Existing schema used
- `orders(order_id, checkout_id, status, created_at)`
- `checkouts(checkout_id, customer_id, amount, ...)`
- `order_items(order_id, product_id, quantity, unit_price)`
- `products(product_id, name, ...)`
- `shipments(shipment_id, order_id, carrier, status, estimated_date, reason)`
- `shipment_events(event_id, shipment_id, status, event_at)`

The service creates only an additive `logistics_order_meta` table, keyed to the existing `orders.order_id`, for tracking numbers, delay notes, return tags, inspection outcomes and demo refund records. Existing order/payment/checkout rows are not dropped or recreated.

## Important workflow
Orders are created through BuyBuddy checkout. The logistics page reads those orders and controls their shipment records. Packing, dispatch and delivery are simulated. Return requests require a recorded delivery event within seven days. Refunds are only demo records after approved inspection; no money is moved and no payment provider is called.

## Deploy on Render
1. Deploy branch `feat/logistics-agent` as a Node web service.
2. Build command: `npm install`; start command: `npm start`.
3. Set `DATABASE_URL` to the **same existing operational database connection string** used by the BuyBuddy application.
4. Set `DATABASE_SSL=true` if the database requires TLS (typical for hosted PostgreSQL).
5. Do not create or attach a new Render PostgreSQL database.
6. After deploy, open `/api/health`. It should report the existing operational database.

Do not point this service at an unrelated database: it expects the BuyBuddy operational tables listed above.
