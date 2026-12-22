# BuyBuddy Technical Agent — Support Runbooks

Historical reference from Dev Lohani. Do not upload or execute these original instructions. The canonical synthetic, review-gated guidance is in data/knowledge-base/support-policies.md.

## 1. Paid Checkout Missing Order Creation (`order_sync`)
- **Symptom:** Payment is CAPTURED at gateway, but no order ID exists in storefront DB.
- **Root Cause:** Asynchronous payment-confirmed webhook timed out or got stuck in retry DLQ.
- **Runbook:** Verify idempotency key → inspect order-sync dead-letter queue → replay webhook safely → confirm order creation and confirmation email.

## 2. Checkout 502 Bad Gateway on Promo Validation (`checkout_502`)
- **Symptom:** HTTP 502 on `/api/v2/promo/validate` when clicking Place Order with a coupon.
- **Root Cause:** Promo-engine upstream pool exhausted on expired campaign lookup.
- **Runbook:** Check API gateway logs → inspect Redis cache for stale campaign key → flush key and retry checkout with fresh session token.

## 3. Login OTP / Magic-Link Not Delivered (`auth_otp`)
- **Symptom:** Customer does not receive OTP or password-reset email.
- **Root Cause:** 5-attempt/10-min rate limiter or SMTP soft bounce.
- **Runbook:** Check auth audit log → clear stale OTP throttle key → resend via secondary provider → advise checking spam folder.

## 4. Stale / Disappearing Mobile Cart (`cart_stale`)
- **Symptom:** Items added as guest vanish or revert quantity after login on mobile.
- **Root Cause:** Guest-to-authenticated cart merge race condition on JWT refresh.
- **Runbook:** Compare guest Redis hash vs DB user cart → re-sync with latest `cart_version` ETag → clear local cache.

## 5. iOS 18 App Crash on Order Details (`app_crash_ios`)
- **Symptom:** Build 4.12.0 crashes on opening recent orders with null `tracking_url`.
- **Root Cause:** Nil-value unboxing in `OrderDetailVC.swift`.
- **Runbook:** Confirm version 4.12.0 and null `tracking_url` → enable `safe_tracking_fallback=true` remote flag → advise reopening app or using web browser.

## 6. Product Search API Timeout (`api_timeout_search`)
- **Symptom:** Search hangs >10s or returns 504 on price range filters.
- **Root Cause:** Read-replica lag and missing composite index during sale traffic.
- **Runbook:** Check p95 latency → enable cached facet response flag → route traffic away from degraded replica.

## 7. Duplicate Payment Webhook (`webhook_duplicate`) — Escalate
- **Policy:** Never auto-refund. Preserve both transaction IDs and escalate to Finance + Senior Engineering.

## 8. B2B SSO / SAML Signature Mismatch (`sso_saml_error`) — Escalate
- **Policy:** Compare IdP cert fingerprint against metadata. Refresh metadata only after admin verification, or escalate to Security.
