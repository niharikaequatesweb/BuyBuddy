# BuyBuddy Logistics Agent

BuyBuddy runs on the existing PostgreSQL database and provides separate operations tabs for orders, shipping, returns/refunds and the logistics assistant.

## Existing database
The current deployed database has one operational table used by this service: `orders`. Its verified columns include `id`, customer name/email, item, quantity, prices, status, tracking number, carrier and timestamps. The service does not drop or replace this table.

At startup, the service creates an additive `shiprocket_tracking_events` table referencing the existing `orders.id` primary key. It stores courier scan events and raw webhook payloads.

## Demo shipment tracking (no Shiprocket credentials required)

The default demonstration flow uses the existing BuyBuddy orders table and does not call Shiprocket:
1. In Orders, mark an eligible order as packed.
2. In Shipping & Tracking, choose **Dispatch demo shipment** to create a BuyBuddy demo tracking number.
3. Open tracking for that order or enter the generated tracking number.
4. The map and scan timeline show a clearly labelled simulated route through Jodhpur, Pali, Ajmer and Jaipur. These are sample checkpoints, not live courier GPS or actual courier events.
5. Mark the order delivered only when you want to demonstrate the completed workflow.

No Shiprocket credentials, real pickup, customer notification or payment transfer is required for this demo. Optional Shiprocket integration code remains available for a future real-carrier setup, but it is not used by the demo tracking screen.

## Local environment
Copy `.env.example` to `.env` and populate values locally. Never commit `.env` or API secrets.

## Render
- Branch: `feat/logistics-agent`
- Build: `npm install`
- Start: `npm start`
- Health: `/api/health`
- Keep `DATABASE_URL` pointed at the existing BuyBuddy database. No replacement database is required.
