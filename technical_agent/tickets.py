"""32 synthetic e-commerce technical support tickets with repeated issues and playbooks."""

PLAYBOOKS = {
    "order_sync": {
        "id": "TECH-PB-ORDER-SYNC",
        "title": "Paid checkout missing order creation (webhook/order-sync lag)",
        "symptom": "Payment succeeded at gateway, but order record was not created in storefront DB.",
        "root_cause": "Asynchronous payment-confirmed webhook timed out or got stuck in retry queue.",
        "resolution": (
            "1. Confirm payment status is CAPTURED with matching idempotency key.\n"
            "2. Query the order-sync dead-letter queue for the transaction ID.\n"
            "3. Replay the webhook event with idempotency protection so no duplicate order is created.\n"
            "4. Verify order ID appears in storefront DB and email confirmation is dispatched."
        ),
        "escalate": False,
        "agent_origin": "technical",
    },
    "checkout_502": {
        "id": "TECH-PB-CHECKOUT-502",
        "title": "Checkout 502 Bad Gateway during promo validation",
        "symptom": "Customer receives HTTP 502 when clicking Place Order with a coupon code.",
        "root_cause": "Promo-engine upstream connection pool exhausted on expired-campaign lookup.",
        "resolution": (
            "1. Inspect API gateway logs for upstream 502 on `/api/v2/promo/validate`.\n"
            "2. Confirm whether the promo code exists in the active Redis cache.\n"
            "3. Flush stale campaign key and retry checkout with a fresh session token.\n"
            "4. If promo is valid, apply manual cart discount fallback and monitor error rate."
        ),
        "escalate": False,
        "agent_origin": "technical",
    },
    "auth_otp": {
        "id": "TECH-PB-AUTH-OTP",
        "title": "Login OTP / magic-link not delivered",
        "symptom": "User requests sign-in OTP or password reset email and receives nothing.",
        "root_cause": "Rate-limiter blocked resend window or email provider soft-bounced domain.",
        "resolution": (
            "1. Check auth service audit log for OTP generation and SMTP status code.\n"
            "2. Verify the account is not locked by the 5-attempt/10-min rate limit.\n"
            "3. Clear stale OTP throttle key and trigger a single resend via secondary provider.\n"
            "4. Advise customer to check spam/junk folder and confirm login succeeds."
        ),
        "escalate": False,
        "agent_origin": "technical",
    },
    "cart_stale": {
        "id": "TECH-PB-CART-STALE",
        "title": "Cart items disappear or revert quantity on mobile",
        "symptom": "Items added on mobile app vanish or show old quantities at checkout.",
        "root_cause": "Guest-to-authenticated cart merge race condition on JWT refresh.",
        "resolution": (
            "1. Inspect cart merge trace for conflicting `cart_version` ETags.\n"
            "2. Compare guest cart Redis hash against authenticated user cart in DB.\n"
            "3. Trigger cart re-sync with latest server version and clear stale local cache.\n"
            "4. Confirm item count and subtotal match before asking customer to retry checkout."
        ),
        "escalate": False,
        "agent_origin": "technical",
    },
    "app_crash_ios": {
        "id": "TECH-PB-APP-CRASH-IOS",
        "title": "iOS app crashes when opening Order Details",
        "symptom": "App closes immediately on tapping any recent order on iOS 18.",
        "root_cause": "Nil-value unboxing on optional `tracking_url` field in app build 4.12.0.",
        "resolution": (
            "1. Confirm client version is 4.12.0 and crash signature matches `OrderDetailVC.swift`.\n"
            "2. Check if order has null `tracking_url` prior to carrier pickup.\n"
            "3. Populate safe empty-state placeholder via remote config flag `safe_tracking_fallback=true`.\n"
            "4. Ask customer to force-quit/reopen app or view order via web browser until 4.12.1 update."
        ),
        "escalate": False,
        "agent_origin": "technical",
    },
    "api_timeout_search": {
        "id": "TECH-PB-API-TIMEOUT",
        "title": "Product search API timing out / slow filters",
        "symptom": "Search page hangs for >10s and returns timeout error when filtering by price.",
        "root_cause": "Missing composite index on filtered catalog query during high-traffic spike.",
        "resolution": (
            "1. Check search service p95 latency and slow-query logs for filter combination.\n"
            "2. Verify read-replica lag and fallback cache availability.\n"
            "3. Enable cached facet response flag and route traffic away from degraded replica.\n"
            "4. Confirm search responds under 500ms and log index task for engineering."
        ),
        "escalate": False,
        "agent_origin": "technical",
    },
    "webhook_duplicate": {
        "id": "TECH-PB-WEBHOOK-DUP",
        "title": "Duplicate payment webhook requires manual audit",
        "symptom": "Two CAPTURED events arrived with different idempotency keys for the same cart.",
        "root_cause": "Double-submit across two browser tabs bypassed client-side lock.",
        "resolution": (
            "1. Do NOT auto-refund or cancel either charge from the Technical agent.\n"
            "2. Preserve both gateway transaction IDs and request timestamps.\n"
            "3. Escalate to Finance + Senior Engineering for manual reconciliation and refund approval."
        ),
        "escalate": True,
        "agent_origin": "finance",
    },
    "sso_saml_error": {
        "id": "TECH-PB-SSO-SAML",
        "title": "B2B SSO/SAML login fails with invalid assertion",
        "symptom": "Enterprise buyers see 'SAML assertion expired or signature mismatch'.",
        "root_cause": "Identity provider rotated signing certificate before metadata refresh.",
        "resolution": (
            "1. Validate clock skew and compare IdP cert fingerprint against stored metadata.\n"
            "2. Check last successful metadata sync timestamp in tenant auth config.\n"
            "3. Trigger metadata refresh after verifying admin identity, or escalate to Security if mismatch persists."
        ),
        "escalate": True,
        "agent_origin": "technical",
    },
}

TICKETS = [
    # Group 1: order_sync (6 tickets)
    {"id": "TECH-1001", "issue_type": "order_sync", "title": "Payment captured but no order ID", "customer": "Aarav M.", "priority": "high", "is_first": True, "query": "Customer paid ₹2,499 at checkout, card was debited, but storefront shows no order created.", "evidence": {"payment_status": "CAPTURED", "order_exists": False, "webhook_dlq": True, "tx_id": "TXN-88412"}},
    {"id": "TECH-1002", "issue_type": "order_sync", "title": "Checkout succeeded, empty order history", "customer": "Priya S.", "priority": "high", "is_first": False, "query": "Payment succeeded for my sneakers order, money deducted, yet order history is completely empty.", "evidence": {"payment_status": "CAPTURED", "order_exists": False, "webhook_dlq": True, "tx_id": "TXN-88459"}},
    {"id": "TECH-1003", "issue_type": "order_sync", "title": "Order missing after UPI debit", "customer": "Rohan K.", "priority": "high", "is_first": False, "query": "UPI payment went through successfully, no confirmation email and no order record found.", "evidence": {"payment_status": "CAPTURED", "order_exists": False, "webhook_dlq": True, "tx_id": "TXN-88501"}},
    {"id": "TECH-1004", "issue_type": "order_sync", "title": "Paid order stuck in webhook lag", "customer": "Neha G.", "priority": "medium", "is_first": False, "query": "Customer payment is captured on gateway but order creation job never ran.", "evidence": {"payment_status": "CAPTURED", "order_exists": False, "webhook_dlq": True, "tx_id": "TXN-88540"}},
    {"id": "TECH-1005", "issue_type": "order_sync", "title": "No order confirmation after checkout", "customer": "Vikram D.", "priority": "high", "is_first": False, "query": "Checkout charged my account and redirected to a blank page with no order ID.", "evidence": {"payment_status": "CAPTURED", "order_exists": False, "webhook_dlq": True, "tx_id": "TXN-88602"}},
    {"id": "TECH-1006", "issue_type": "order_sync", "title": "Gateway says paid, dashboard missing order", "customer": "Isha R.", "priority": "high", "is_first": False, "query": "Payment gateway confirms CAPTURED status, but storefront DB has no matching order.", "evidence": {"payment_status": "CAPTURED", "order_exists": False, "webhook_dlq": True, "tx_id": "TXN-88677"}},

    # Group 2: checkout_502 (5 tickets)
    {"id": "TECH-1007", "issue_type": "checkout_502", "title": "502 error applying SAVE20 coupon", "customer": "Kabir N.", "priority": "high", "is_first": True, "query": "Getting HTTP 502 Bad Gateway when applying promo code SAVE20 on checkout page.", "evidence": {"http_status": 502, "endpoint": "/api/v2/promo/validate", "cache_stale": True}},
    {"id": "TECH-1008", "issue_type": "checkout_502", "title": "Checkout fails with 502 on promo", "customer": "Ananya P.", "priority": "medium", "is_first": False, "query": "Place Order throws 502 Bad Gateway whenever a discount code is entered.", "evidence": {"http_status": 502, "endpoint": "/api/v2/promo/validate", "cache_stale": True}},
    {"id": "TECH-1009", "issue_type": "checkout_502", "title": "Promo validation upstream timeout", "customer": "Siddharth B.", "priority": "high", "is_first": False, "query": "Checkout breaks with 502 error during coupon validation step.", "evidence": {"http_status": 502, "endpoint": "/api/v2/promo/validate", "cache_stale": True}},
    {"id": "TECH-1010", "issue_type": "checkout_502", "title": "Bad Gateway after clicking apply coupon", "customer": "Meera T.", "priority": "medium", "is_first": False, "query": "I keep getting a Bad Gateway 502 message when I enter my holiday voucher.", "evidence": {"http_status": 502, "endpoint": "/api/v2/promo/validate", "cache_stale": True}},
    {"id": "TECH-1011", "issue_type": "checkout_502", "title": "502 error on Place Order with discount", "customer": "Arjun V.", "priority": "high", "is_first": False, "query": "Order submission returns 502 Bad Gateway on promo engine validation.", "evidence": {"http_status": 502, "endpoint": "/api/v2/promo/validate", "cache_stale": True}},

    # Group 3: auth_otp (5 tickets)
    {"id": "TECH-1012", "issue_type": "auth_otp", "title": "Login OTP email not arriving", "customer": "Diya L.", "priority": "medium", "is_first": True, "query": "Customer cannot sign in because the one-time login OTP email never arrives.", "evidence": {"smtp_status": "soft_bounce", "rate_limited": True, "provider": "primary"}},
    {"id": "TECH-1013", "issue_type": "auth_otp", "title": "Password reset link missing", "customer": "Karan J.", "priority": "medium", "is_first": False, "query": "Requested password reset email 3 times and still nothing in inbox or spam.", "evidence": {"smtp_status": "soft_bounce", "rate_limited": True, "provider": "primary"}},
    {"id": "TECH-1014", "issue_type": "auth_otp", "title": "Magic link blocked by throttle", "customer": "Sneha W.", "priority": "low", "is_first": False, "query": "Not receiving magic login link on my registered email address.", "evidence": {"smtp_status": "soft_bounce", "rate_limited": True, "provider": "primary"}},
    {"id": "TECH-1015", "issue_type": "auth_otp", "title": "OTP resend not working", "customer": "Aditya C.", "priority": "medium", "is_first": False, "query": "Clicking resend OTP does not send any email after multiple login attempts.", "evidence": {"smtp_status": "soft_bounce", "rate_limited": True, "provider": "primary"}},
    {"id": "TECH-1016", "issue_type": "auth_otp", "title": "Cannot receive verification code", "customer": "Riya H.", "priority": "medium", "is_first": False, "query": "Verification OTP code for account login is never delivered.", "evidence": {"smtp_status": "soft_bounce", "rate_limited": True, "provider": "primary"}},

    # Group 4: cart_stale (4 tickets)
    {"id": "TECH-1017", "issue_type": "cart_stale", "title": "Cart empties on mobile login", "customer": "Dev S.", "priority": "medium", "is_first": True, "query": "Added 3 items as guest on mobile app, after logging in the cart becomes empty.", "evidence": {"cart_version_conflict": True, "jwt_refresh": True, "platform": "mobile"}},
    {"id": "TECH-1018", "issue_type": "cart_stale", "title": "Item quantity reverts at checkout", "customer": "Pooja M.", "priority": "medium", "is_first": False, "query": "Changed quantity from 1 to 3 on mobile, cart reverts back to 1 when paying.", "evidence": {"cart_version_conflict": True, "jwt_refresh": True, "platform": "mobile"}},
    {"id": "TECH-1019", "issue_type": "cart_stale", "title": "Guest cart items lost after sign-in", "customer": "Nikhil R.", "priority": "low", "is_first": False, "query": "My cart items disappeared right after signing into my BuyBuddy account on phone.", "evidence": {"cart_version_conflict": True, "jwt_refresh": True, "platform": "mobile"}},
    {"id": "TECH-1020", "issue_type": "cart_stale", "title": "Stale cart total synced on app", "customer": "Tanvi K.", "priority": "medium", "is_first": False, "query": "App shows old cart subtotal and missing items after refreshing session.", "evidence": {"cart_version_conflict": True, "jwt_refresh": True, "platform": "mobile"}},

    # Group 5: app_crash_ios (4 tickets)
    {"id": "TECH-1021", "issue_type": "app_crash_ios", "title": "iOS 18 crash opening Order Details", "customer": "Manish P.", "priority": "high", "is_first": True, "query": "iOS app version 4.12.0 crashes immediately when I tap on my latest order.", "evidence": {"app_version": "4.12.0", "os": "iOS 18", "tracking_url": None}},
    {"id": "TECH-1022", "issue_type": "app_crash_ios", "title": "Order page force closes on iPhone", "customer": "Shruti A.", "priority": "high", "is_first": False, "query": "Opening order details on iPhone closes the app instantly before shipping loads.", "evidence": {"app_version": "4.12.0", "os": "iOS 18", "tracking_url": None}},
    {"id": "TECH-1023", "issue_type": "app_crash_ios", "title": "Crash on pending shipment view", "customer": "Harsh G.", "priority": "medium", "is_first": False, "query": "App 4.12.0 crashes whenever viewing an order that hasn't been picked up yet.", "evidence": {"app_version": "4.12.0", "os": "iOS 18", "tracking_url": None}},
    {"id": "TECH-1024", "issue_type": "app_crash_ios", "title": "iOS OrderDetailVC crash", "customer": "Kavya N.", "priority": "high", "is_first": False, "query": "Customer reports instant crash in OrderDetailVC on iOS 18 build 4.12.0.", "evidence": {"app_version": "4.12.0", "os": "iOS 18", "tracking_url": None}},

    # Group 6: api_timeout_search (4 tickets)
    {"id": "TECH-1025", "issue_type": "api_timeout_search", "title": "Search hangs on price filter", "customer": "Yash T.", "priority": "medium", "is_first": True, "query": "Product search API times out after 10 seconds when filtering by price range.", "evidence": {"p95_ms": 11200, "replica_lag": True, "cache_enabled": False}},
    {"id": "TECH-1026", "issue_type": "api_timeout_search", "title": "Catalog filter returning 504 timeout", "customer": "Zoya F.", "priority": "medium", "is_first": False, "query": "Filtering search results by brand and price gives a gateway timeout error.", "evidence": {"p95_ms": 10850, "replica_lag": True, "cache_enabled": False}},
    {"id": "TECH-1027", "issue_type": "api_timeout_search", "title": "Slow search API during sale traffic", "customer": "Omkar B.", "priority": "high", "is_first": False, "query": "Search bar hangs for over 10s when applying any facet filter.", "evidence": {"p95_ms": 12400, "replica_lag": True, "cache_enabled": False}},
    {"id": "TECH-1028", "issue_type": "api_timeout_search", "title": "Price range filter timing out", "customer": "Nandini S.", "priority": "medium", "is_first": False, "query": "Users see timeout errors on product search when combining category and price filter.", "evidence": {"p95_ms": 10400, "replica_lag": True, "cache_enabled": False}},

    # Group 7: Escalation cases (4 tickets)
    {"id": "TECH-2001", "issue_type": "webhook_duplicate", "title": "Duplicate CAPTURED payment webhook", "customer": "Rahul E.", "priority": "critical", "is_first": True, "query": "Two payment webhooks arrived with CAPTURED status for the same checkout session.", "evidence": {"duplicate_charges": 2, "idempotency_keys": ["IK-1", "IK-2"], "escalate": True}},
    {"id": "TECH-2002", "issue_type": "webhook_duplicate", "title": "Double charge across two tabs", "customer": "Simran D.", "priority": "critical", "is_first": False, "query": "Customer submitted order in two browser tabs and got charged twice.", "evidence": {"duplicate_charges": 2, "idempotency_keys": ["IK-9", "IK-10"], "escalate": True}},
    {"id": "TECH-2003", "issue_type": "sso_saml_error", "title": "B2B SAML assertion invalid", "customer": "Acme Corp", "priority": "high", "is_first": True, "query": "Enterprise buyer login fails with SAML assertion signature mismatch error.", "evidence": {"idp_cert_rotated": True, "metadata_stale": True, "escalate": True}},
    {"id": "TECH-2004", "issue_type": "sso_saml_error", "title": "SSO login expired signature", "customer": "Globex Ltd", "priority": "high", "is_first": False, "query": "Corporate users cannot log in via SSO; error says assertion signature expired.", "evidence": {"idp_cert_rotated": True, "metadata_stale": True, "escalate": True}},
]

TICKETS_BY_ID = {t["id"]: t for t in TICKETS}
