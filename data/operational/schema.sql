CREATE TABLE IF NOT EXISTS op_meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS customers(customer_id TEXT PRIMARY KEY,display_name TEXT NOT NULL,status TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS products(product_id TEXT PRIMARY KEY,name TEXT NOT NULL,description TEXT NOT NULL,price INTEGER NOT NULL CHECK(price>0),featured INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS inventory(product_id TEXT PRIMARY KEY REFERENCES products(product_id),available INTEGER NOT NULL CHECK(available>=0),warehouse TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS checkouts(checkout_id TEXT PRIMARY KEY,customer_id TEXT NOT NULL REFERENCES customers(customer_id),created_at TEXT NOT NULL,amount INTEGER NOT NULL CHECK(amount>0),reconciliation TEXT NOT NULL DEFAULT 'NOT_APPLICABLE',source TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS checkout_items(checkout_id TEXT REFERENCES checkouts(checkout_id),product_id TEXT REFERENCES products(product_id),quantity INTEGER NOT NULL CHECK(quantity>0),unit_price INTEGER NOT NULL,PRIMARY KEY(checkout_id,product_id));
CREATE TABLE IF NOT EXISTS orders(order_id TEXT PRIMARY KEY,checkout_id TEXT UNIQUE NOT NULL REFERENCES checkouts(checkout_id),status TEXT NOT NULL,created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS order_items(order_id TEXT REFERENCES orders(order_id),product_id TEXT REFERENCES products(product_id),quantity INTEGER NOT NULL,unit_price INTEGER NOT NULL,PRIMARY KEY(order_id,product_id));
CREATE TABLE IF NOT EXISTS payments(payment_id TEXT PRIMARY KEY,checkout_id TEXT NOT NULL REFERENCES checkouts(checkout_id),amount INTEGER NOT NULL,status TEXT NOT NULL,"authorization" TEXT NOT NULL,refund_eligibility TEXT NOT NULL,created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS refunds(refund_id TEXT PRIMARY KEY,payment_id TEXT NOT NULL REFERENCES payments(payment_id),amount INTEGER NOT NULL,status TEXT NOT NULL,settlement TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS shipments(shipment_id TEXT PRIMARY KEY,order_id TEXT UNIQUE NOT NULL REFERENCES orders(order_id),carrier TEXT NOT NULL,status TEXT NOT NULL,estimated_date TEXT NOT NULL,reason TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS shipment_events(event_id TEXT PRIMARY KEY,shipment_id TEXT NOT NULL REFERENCES shipments(shipment_id),status TEXT NOT NULL,event_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS technical_logs(log_id TEXT PRIMARY KEY,checkout_id TEXT NOT NULL REFERENCES checkouts(checkout_id),service TEXT NOT NULL,http_status INTEGER,endpoint TEXT,cache_stale INTEGER,smtp_status TEXT,rate_limited INTEGER,provider TEXT,cart_conflict INTEGER,jwt_refresh INTEGER,platform TEXT,app_version TEXT,os TEXT,tracking_url TEXT,p95_ms INTEGER,replica_lag INTEGER,cache_enabled INTEGER,idp_cert_rotated INTEGER,metadata_stale INTEGER);
CREATE TABLE IF NOT EXISTS webhook_events(webhook_id TEXT PRIMARY KEY,checkout_id TEXT NOT NULL REFERENCES checkouts(checkout_id),event_type TEXT NOT NULL,status TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS support_tickets(support_id TEXT PRIMARY KEY,checkout_id TEXT UNIQUE NOT NULL REFERENCES checkouts(checkout_id),template_id TEXT NOT NULL,source TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS op_payment_checkout ON payments(checkout_id);
CREATE INDEX IF NOT EXISTS op_log_checkout ON technical_logs(checkout_id);
CREATE INDEX IF NOT EXISTS op_webhook_checkout ON webhook_events(checkout_id);
CREATE INDEX IF NOT EXISTS op_refund_payment ON refunds(payment_id);
CREATE INDEX IF NOT EXISTS op_shipment_events ON shipment_events(shipment_id);
CREATE TABLE IF NOT EXISTS customer_accounts(username TEXT PRIMARY KEY,customer_id TEXT UNIQUE NOT NULL REFERENCES customers(customer_id),salt TEXT NOT NULL,password_hash TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS corrective_actions(checkout_id TEXT PRIMARY KEY REFERENCES checkouts(checkout_id),ticket_id TEXT UNIQUE NOT NULL,order_id TEXT UNIQUE NOT NULL REFERENCES orders(order_id),action_type TEXT NOT NULL,completed_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS support_action_receipts(checkout_id TEXT PRIMARY KEY REFERENCES checkouts(checkout_id),ticket_id TEXT UNIQUE NOT NULL,action_type TEXT NOT NULL,reference TEXT NOT NULL,completed_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS checkout_destinations(checkout_id TEXT PRIMARY KEY REFERENCES checkouts(checkout_id),city TEXT NOT NULL,tier TEXT NOT NULL CHECK(tier IN ('Tier 1','Tier 2')));

-- Independent mock gateway ledger. Commerce payment projections can lag this
-- ledger. No bank/card numbers, UPI identifiers or real credentials are stored.
CREATE TABLE IF NOT EXISTS gateway_transactions(
 gateway_id TEXT PRIMARY KEY,
 intent_id TEXT UNIQUE NOT NULL,
 checkout_id TEXT UNIQUE NOT NULL REFERENCES checkouts(checkout_id),
 method TEXT NOT NULL CHECK(method IN ('upi','card','netbanking')),
 amount INTEGER NOT NULL CHECK(amount>0),
 status TEXT NOT NULL CHECK(status IN ('CAPTURED','NOT_CHARGED','DECLINED')),
 created_at TEXT NOT NULL
);
