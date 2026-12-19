# BuyBuddy Logistics Agent — Support Runbooks

Upload this file to the Knowledge section of your `buybuddy_logistics` Meko datapack.

## 1. Shipment Stuck in Transit (`ship_stuck`)

- **Symptom:** Shipment shows "In Transit" with no movement for 3 or more days, or has passed its promised delivery date.
- **Root Cause:** Delay at a courier hub, missed linehaul connection, weather or regional disruption, or a missed scan at a transit facility.
- **Runbook:** Pull the latest scan history from the courier → note the last scan location and time → check for hub, weather or strike alerts on that route → raise a trace request with the courier → give the customer a revised ETA and update them every 24 hours until it moves.
- **Escalate if:** No movement for 7 days. Treat as a possible lost shipment and follow runbook 9.

## 2. Tracking Not Updating (`track_stale`)

- **Symptom:** Customer sees "Label created" or an old status, or the tracking page shows no updates.
- **Root Cause:** Courier tracking webhook or polling failed, the AWB number was mapped to the wrong order, or the package has not been scanned since handover.
- **Runbook:** Verify the AWB matches the order ID → open the tracking page directly on the courier's site → if the courier shows newer status, re-trigger the tracking sync for that AWB → if the courier also shows nothing, confirm the package was physically handed over → tell the customer what the courier's own status says.

## 3. Courier Pickup Failed (`pickup_failed`)

- **Symptom:** Order is "Ready to ship" but pickup was missed or marked failed. Seller or warehouse reports the courier never arrived.
- **Root Cause:** Pickup address or contact number is wrong, the pickup slot passed without a driver, the package was not ready, or the courier is over capacity.
- **Runbook:** Check the pickup status and failure reason in the courier portal → confirm the pickup address and contact number → reschedule pickup for the next slot → if the same courier fails twice, reassign to the backup courier → update the seller and customer with the new dispatch date.

## 4. Address Not Serviceable (`addr_unserviceable`)

- **Symptom:** Courier rejects the order or booking fails with "pincode not serviceable" or "address incomplete".
- **Root Cause:** The pincode is outside the courier's network, the address is missing landmark, house number or area, or the location is restricted (remote area, cash on delivery not supported).
- **Runbook:** Check the pincode against each courier's serviceability list → ask the customer to correct or complete the address → if still unserviceable, try an alternate courier → if no courier covers it, offer an alternate delivery address or a cancellation with refund per policy.

## 5. Wrong or Damaged Item (`item_wrong_damaged`)

- **Symptom:** Customer reports a different product, missing items, or damage on arrival.
- **Root Cause:** Warehouse picking or packing error, inadequate packaging, or rough handling in transit.
- **Runbook:** Collect clear photos of the product, the packaging and the shipping label → confirm the order ID and item against what was packed → check the unboxing evidence for damage → create a replacement or return pickup → record the incident against the warehouse or courier for review.
- **Escalate if:** The order value is high or the customer disputes the evidence. Follow runbook 10.

## 6. Return or RTO Delays (`rto_delay`)

- **Symptom:** A return pickup is not scheduled, a returned parcel has not reached the warehouse, or an undelivered order (RTO) is taking too long to come back.
- **Root Cause:** Return pickup not assigned, failed delivery attempts triggered RTO but the parcel is still in the reverse leg, or the warehouse has not scanned it in.
- **Runbook:** Check whether the return pickup or RTO AWB exists → track the reverse shipment with the courier → if there is no pickup within 48 hours, rebook it → once the warehouse scans the parcel in, start the refund or re-dispatch → tell the customer the expected refund timeline.

## 7. Failed Delivery Attempts (`delivery_failed`)

- **Symptom:** Courier marks the delivery attempt failed (customer not available, wrong contact number, refused).
- **Root Cause:** Customer unreachable, incorrect phone number, or the customer refused the parcel.
- **Runbook:** Contact the customer to confirm availability and number → ask the courier to reattempt within 24 hours → after 2 failed attempts, warn the customer that the parcel will go back as RTO → record the outcome.

## 8. Wrong Address Delivered (`delivered_not_received`)

- **Symptom:** Tracking says Delivered, but the customer says they never received it.
- **Root Cause:** Delivered to a neighbour or security desk, wrongly marked delivered, or delivered to a wrong address.
- **Runbook:** Pull the delivery proof from the courier (photo, signature, OTP, GPS) → ask the customer to check with neighbours, building staff and family → raise a dispute with the courier for investigation → do not reship or refund until the investigation result is in.

## 9. Lost Shipment (`ship_lost`) — Escalate

- **Policy:** Never auto-refund or auto-reship. Confirm no movement for 7 days and a courier trace has been raised. Keep the AWB, scan history and all customer messages, then escalate to the Logistics Lead and Finance.

## 10. High-Value or Disputed Claim (`claim_high_value`) — Escalate

- **Policy:** Never approve a refund or replacement automatically for high-value orders or disputed evidence. Preserve photos, the AWB and the order record, then escalate to the Logistics Lead and Customer Support Manager.

## 11. Customs or Cross-Border Hold (`customs_hold`) — Escalate

- **Policy:** Do not promise a release date. Record the courier's hold reason and the documents requested, ask the customer for any missing KYC or invoice, and escalate to the Logistics Lead.

## 12. Return Reasons and Eligibility (`return_reason`)

- **Symptom:** Customer asks to return an item, or a return request is raised, and the agent must decide what happens next.
- **Root Cause:** The reason for the return decides who pays, whether pickup is free, and whether the customer gets a refund or a replacement.
- **Runbook:** Confirm the order ID and delivery date → check the request is inside the return window (default 7 days from delivery, change to match policy) → record the customer's reason → follow the matching path below → book the reverse pickup → once the warehouse scans the parcel in, start the refund or replacement and tell the customer the timeline.
- **Our fault (wrong item, damaged, defective, missing parts, not as described):** Ask for photos of the product, packaging and label → free reverse pickup → offer the customer a choice of replacement or full refund → log the incident against the warehouse or courier.
- **Customer's choice (changed mind, size or fit, ordered by mistake, ordered several variants):** Check the item is unused, with tags and original packaging, and that the category allows returns → pickup fee or shipping deduction applies as per policy → refund to the original payment method, or an exchange for size or fit.
- **Late delivery (no longer needed):** Check how late it was against the promised date → if the delay was our fault, treat as free return → otherwise treat as a customer's choice.
- **Not returnable:** Items outside the window, used or washed items, and non-returnable categories (for example innerwear, personalised or perishable items) are declined with a clear explanation, unless damaged or wrong on arrival.
- **Escalate if:** The customer has repeated returns on the same account, claims an empty box, or the item comes back different from what was sent. Follow runbook 13.

## 13. Suspected Return Abuse (`return_abuse`) — Escalate

- **Policy:** Never reject the customer or refund automatically. Preserve the order history, the return reasons, the pickup photos and the warehouse inspection result, then escalate to the Logistics Lead and Fraud or Risk team.
