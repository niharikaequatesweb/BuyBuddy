# BuyBuddy Logistics Agent

BuyBuddy runs on the existing PostgreSQL database and provides separate operations tabs for orders, shipping, returns/refunds and the logistics assistant.

## Existing database
The current deployed database has one operational table used by this service: `orders`. Its verified columns include `id`, customer name/email, item, quantity, prices, status, tracking number, carrier and timestamps. The service does not drop or replace this table.

At startup, the service creates an additive `shiprocket_tracking_events` table referencing the existing `orders.id` primary key. It stores courier scan events and raw webhook payloads.

## Shiprocket real tracking
Set these secrets in Render Environment (never commit credentials):
- `SHIPROCKET_EMAIL`: Shiprocket API user email (not necessarily the normal account login).
- `SHIPROCKET_PASSWORD`: API user password.
- `SHIPROCKET_WEBHOOK_SECRET`: a long random secret configured as the Shiprocket webhook security token.

The API user is created in Shiprocket under Settings > API. The backend obtains and caches the Shiprocket bearer token. Tracking is fetched from the Shiprocket AWB tracking endpoint.

### Link a real AWB
1. Create/book the shipment in Shiprocket using the correct customer address and parcel information.
2. In BuyBuddy, pack the order and use **Link real AWB** to attach the AWB returned by Shiprocket.
3. Open Shipping & Tracking and enter that AWB to fetch real tracking scans.
4. Configure a Shiprocket webhook with URL `https://buybuddy-w0wm.onrender.com/api/courier-events`, method POST, and the same security token as `SHIPROCKET_WEBHOOK_SECRET`.

The webhook endpoint deliberately avoids Shiprocket-specific terms in its path, as required by Shiprocket's webhook guidance. Webhook events update the linked BuyBuddy order status and are stored in `shiprocket_tracking_events`.

### Important current limitation
The existing BuyBuddy `orders` table does not store delivery address, recipient phone, postal code, parcel weight or dimensions. Therefore this release does **not** automatically create/book Shiprocket shipments or request pickups. Create the shipment in Shiprocket first, then link its AWB. Do not book real courier pickups until the checkout captures and validates the required delivery and parcel fields.

A map marker is shown only when Shiprocket returns verified latitude/longitude. If the courier only returns scan locations and timestamps, BuyBuddy displays the real scan timeline instead of inventing a GPS position.

## Local environment
Copy `.env.example` to `.env` and populate values locally. Never commit `.env` or API secrets.

## Render
- Branch: `feat/logistics-agent`
- Build: `npm install`
- Start: `npm start`
- Health: `/api/health`
- Keep `DATABASE_URL` pointed at the existing BuyBuddy database. No replacement database is required.
