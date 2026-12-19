"""32 synthetic e-commerce logistics support tickets with repeated issues and playbooks."""


def _pb(pb_id, title, symptom, root_cause, steps, escalate=False):
    return {
        "id": pb_id,
        "title": title,
        "symptom": symptom,
        "root_cause": root_cause,
        "resolution": "\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1)),
        "escalate": escalate,
        "agent_origin": "logistics",
    }


PLAYBOOKS = {
    "ship_stuck": _pb(
        "LOG-PB-SHIP-STUCK",
        "Shipment stuck in transit",
        "Shipment shows In Transit with no movement for 3+ days or has passed its promised delivery date.",
        "Courier hub delay, missed linehaul connection, weather or regional disruption, or a missed transit scan.",
        [
            "Pull the latest scan history from the courier and note the last scan location and time.",
            "Check hub, weather or strike alerts on that route.",
            "Raise a trace request with the courier.",
            "Give the customer a revised ETA and update them every 24 hours until it moves.",
            "If there is no movement for 7 days, treat it as a possible lost shipment.",
        ],
    ),
    "track_stale": _pb(
        "LOG-PB-TRACK-STALE",
        "Tracking not updating",
        "Customer sees Label created or an old status, or the tracking page shows no updates.",
        "Courier tracking webhook or polling failed, AWB mapped to the wrong order, or no scan since handover.",
        [
            "Verify the AWB number matches the order ID.",
            "Open the tracking page directly on the courier site.",
            "If the courier shows newer status, re-trigger the tracking sync for that AWB.",
            "If the courier shows nothing, confirm the package was physically handed over.",
            "Tell the customer what the courier's own status says.",
        ],
    ),
    "pickup_failed": _pb(
        "LOG-PB-PICKUP-FAILED",
        "Courier pickup failed",
        "Order is Ready to ship but the pickup was missed or marked failed.",
        "Wrong pickup address or contact number, missed slot, package not ready, or courier over capacity.",
        [
            "Check the pickup status and failure reason in the courier portal.",
            "Confirm the pickup address and contact number.",
            "Reschedule pickup for the next slot.",
            "If the same courier fails twice, reassign to the backup courier.",
            "Update the seller and customer with the new dispatch date.",
        ],
    ),
    "addr_unserviceable": _pb(
        "LOG-PB-ADDR-UNSERVICEABLE",
        "Address not serviceable",
        "Courier rejects the booking with pincode not serviceable or address incomplete.",
        "Pincode outside the courier network, missing landmark or house number, or a restricted location.",
        [
            "Check the pincode against each courier's serviceability list.",
            "Ask the customer to correct or complete the address.",
            "If still unserviceable, try an alternate courier.",
            "If no courier covers it, offer another address or cancellation with refund.",
        ],
    ),
    "item_wrong_damaged": _pb(
        "LOG-PB-ITEM-WRONG-DAMAGED",
        "Wrong or damaged item received",
        "Customer reports a different product, missing items, or damage on arrival.",
        "Warehouse picking or packing error, inadequate packaging, or rough handling in transit.",
        [
            "Collect photos of the product, packaging and shipping label.",
            "Confirm the order ID and item against what was packed.",
            "Check the evidence for damage.",
            "Create a replacement or free return pickup.",
            "Log the incident against the warehouse or courier for review.",
        ],
    ),
    "rto_delay": _pb(
        "LOG-PB-RTO-DELAY",
        "Return or RTO delayed",
        "Return pickup not scheduled, returned parcel not at the warehouse, or RTO taking too long.",
        "Return pickup not assigned, reverse leg still in transit, or warehouse has not scanned it in.",
        [
            "Check whether a return pickup or RTO AWB exists.",
            "Track the reverse shipment with the courier.",
            "If there is no pickup within 48 hours, rebook it.",
            "Once the warehouse scans the parcel in, start the refund or re-dispatch.",
            "Tell the customer the expected refund timeline.",
        ],
    ),
    "delivery_failed": _pb(
        "LOG-PB-DELIVERY-FAILED",
        "Failed delivery attempts",
        "Courier marks the delivery attempt failed (customer unavailable, wrong number, refused).",
        "Customer unreachable, incorrect phone number, or the customer refused the parcel.",
        [
            "Contact the customer to confirm availability and phone number.",
            "Ask the courier to reattempt within 24 hours.",
            "After 2 failed attempts, warn the customer the parcel will return as RTO.",
            "Record the outcome on the ticket.",
        ],
    ),
    "delivered_not_received": _pb(
        "LOG-PB-DELIVERED-NOT-RECEIVED",
        "Marked delivered but not received",
        "Tracking says Delivered but the customer says the parcel never arrived.",
        "Delivered to a neighbour or security desk, wrongly marked delivered, or delivered to a wrong address.",
        [
            "Pull delivery proof from the courier (photo, signature, OTP, GPS).",
            "Ask the customer to check with neighbours, building staff and family.",
            "Raise a dispute with the courier for investigation.",
            "Do not reship or refund until the investigation result is in.",
        ],
    ),
    "return_reason": _pb(
        "LOG-PB-RETURN-REASON",
        "Return request and eligibility",
        "Customer asks to return an item and the agent must decide what happens next.",
        "The return reason decides who pays, whether pickup is free, and refund versus replacement.",
        [
            "Confirm the order ID and that it is inside the return window (default 7 days from delivery).",
            "Record the customer's reason: our fault, customer's choice, or late delivery.",
            "Our fault (wrong, damaged, defective): free pickup, replacement or full refund.",
            "Customer's choice (size, changed mind): item must be unused with tags; pickup fee per policy.",
            "Decline non-returnable categories and out-of-window requests with a clear explanation.",
            "Book the reverse pickup, then refund or replace once the warehouse scans it in.",
        ],
    ),
    "ship_lost": _pb(
        "LOG-PB-SHIP-LOST",
        "Lost shipment (escalation)",
        "No movement for 7+ days after a trace request, or the courier cannot locate the parcel.",
        "Parcel misrouted, damaged in a hub, or dropped from the courier network.",
        [
            "Confirm no movement for 7 days and that a courier trace is raised.",
            "Keep the AWB, scan history and all customer messages.",
            "Do not auto-refund or auto-reship.",
            "Escalate to the Logistics Lead and Finance for the loss claim.",
        ],
        escalate=True,
    ),
    "claim_high_value": _pb(
        "LOG-PB-CLAIM-HIGH-VALUE",
        "High-value or disputed claim (escalation)",
        "A high-value order is reported damaged or wrong, or the customer disputes the evidence.",
        "High-value claims carry fraud risk and need a human decision on refund or replacement.",
        [
            "Preserve photos, the AWB and the order record.",
            "Do not approve a refund or replacement automatically.",
            "Escalate to the Logistics Lead and the Customer Support Manager.",
        ],
        escalate=True,
    ),
    "customs_hold": _pb(
        "LOG-PB-CUSTOMS-HOLD",
        "Customs or cross-border hold (escalation)",
        "International parcel held at customs and not moving.",
        "Missing KYC or invoice, duty unpaid, or documents rejected by customs.",
        [
            "Record the hold reason and the documents the courier asked for.",
            "Ask the customer for any missing KYC or invoice.",
            "Do not promise a release date.",
            "Escalate to the Logistics Lead.",
        ],
        escalate=True,
    ),
    "return_abuse": _pb(
        "LOG-PB-RETURN-ABUSE",
        "Suspected return abuse (escalation)",
        "Repeated returns on one account, empty-box claims, or a returned item that differs from what was sent.",
        "Possible return fraud or abuse of the returns policy.",
        [
            "Preserve order history, return reasons, pickup photos and the warehouse inspection result.",
            "Do not reject the customer or refund automatically.",
            "Escalate to the Logistics Lead and the Fraud/Risk team.",
        ],
        escalate=True,
    ),
}


def _t(tid, issue_type, title, customer, priority, is_first, query, **evidence):
    return {
        "id": tid,
        "issue_type": issue_type,
        "title": title,
        "customer": customer,
        "priority": priority,
        "is_first": is_first,
        "query": query,
        "evidence": evidence,
    }


TICKETS = [
    # Group 1: Shipments stuck in transit (4 tickets)
    _t("LOG-1001", "ship_stuck", "Parcel stuck at Jaipur hub", "Aarav M.", "high", True, "My parcel BB1001 has been stuck in transit at the Jaipur hub for 4 days.", days_no_scan=4, last_scan="Jaipur hub"),
    _t("LOG-1002", "ship_stuck", "Order late past promised date", "Priya K.", "medium", False, "Shipment is delayed and passed the promised delivery date by 3 days.", days_late=3, last_scan="Delhi sort centre"),
    _t("LOG-1003", "ship_stuck", "No movement after weather alert", "Karan S.", "medium", False, "Parcel not moving for 5 days since the storm warning on the route.", days_no_scan=5, weather_alert=True),
    _t("LOG-1004", "ship_stuck", "Missed linehaul connection", "Meera T.", "medium", False, "Order BB1010 in transit but no movement since it missed the linehaul to Mumbai.", days_no_scan=3, missed_linehaul=True),
    # Group 2: Tracking not updating (3 tickets)
    _t("LOG-1005", "track_stale", "Stuck on label created", "Rohan D.", "low", True, "Tracking shows label created since yesterday and is not updating.", status="LABEL_CREATED", hours=30),
    _t("LOG-1006", "track_stale", "AWB mapped to wrong order", "Sneha P.", "medium", False, "The AWB on my order page shows someone else's parcel in tracking.", awb_order_mismatch=True),
    _t("LOG-1007", "track_stale", "Courier sync failed", "Vikram L.", "low", False, "Where is my order? The tracking page has no updates for 2 days.", webhook_failed=True, courier_has_newer_status=True),
    # Group 3: Courier pickup failed (3 tickets)
    _t("LOG-1008", "pickup_failed", "Courier never came", "Seller: Ananya Crafts", "high", True, "The courier never came for pickup of our ready orders today.", slot_missed=True, orders_waiting=12),
    _t("LOG-1009", "pickup_failed", "Pickup failed wrong contact", "Seller: Urban Threads", "medium", False, "Pickup failed because the contact number on the booking was wrong.", failure_reason="CONTACT_UNREACHABLE"),
    _t("LOG-1010", "pickup_failed", "Second pickup missed", "Seller: Kitchen Hub", "high", False, "Pickup missed for the second time with the same courier.", attempts=2, backup_courier_available=True),
    # Group 4: Address not serviceable (3 tickets)
    _t("LOG-1011", "addr_unserviceable", "Pincode not serviceable", "Devika R.", "medium", True, "Courier says my pincode is not serviceable for this order.", pincode="335001", serviceable_couriers=0),
    _t("LOG-1012", "addr_unserviceable", "Address incomplete", "Harsh V.", "low", False, "Booking failed with address incomplete, no landmark.", missing_fields=["landmark", "house_number"]),
    _t("LOG-1013", "addr_unserviceable", "Remote area no COD", "Lakshmi N.", "medium", False, "Cash on delivery is unserviceable at my address in a remote village.", cod_supported=False, alt_courier_ok=True),
    # Group 5: Wrong or damaged item (4 tickets)
    _t("LOG-1014", "item_wrong_damaged", "Damaged on arrival", "Ishaan B.", "high", True, "The ceramic lamp I received is broken and the box was crushed.", photos_attached=True, packaging_damaged=True),
    _t("LOG-1015", "item_wrong_damaged", "Wrong item received", "Pooja G.", "medium", False, "I ordered a blue kurta but got a different product, a red shirt.", expected_sku="KUR-BLU-M", received_sku="SHT-RED-L"),
    _t("LOG-1016", "item_wrong_damaged", "Missing part in box", "Arjun C.", "medium", False, "The mixer arrived with a missing part, the lid is not in the box.", missing_items=["lid"]),
    _t("LOG-1017", "item_wrong_damaged", "Defective on first use", "Nisha F.", "medium", False, "The kettle is defective and not working at all.", photos_attached=False, days_since_delivery=2),
    # Group 6: Return or RTO delays (3 tickets)
    _t("LOG-1018", "rto_delay", "Return pickup not scheduled", "Tanvi H.", "medium", True, "My return pickup was never scheduled even after 3 days.", pickup_awb=None, days_waiting=3),
    _t("LOG-1019", "rto_delay", "Refund not received after return", "Manish J.", "high", False, "The returned parcel was delivered to the warehouse but my refund not received.", warehouse_scanned=False, days_waiting=6),
    _t("LOG-1020", "rto_delay", "RTO taking too long", "Sana Q.", "medium", False, "Order marked RTO a week ago and the reverse shipment is still not back.", rto_days=7, reverse_awb="RTO-8841"),
    # Group 7: Failed delivery attempts (2 tickets)
    _t("LOG-1021", "delivery_failed", "Customer not available", "Gaurav W.", "low", True, "Delivery failed because customer not available at the address.", attempts=1),
    _t("LOG-1022", "delivery_failed", "Customer refused parcel", "Ritu A.", "medium", False, "Delivery attempt failed, parcel refused at the door by a family member.", attempts=2, refused=True),
    # Group 8: Delivered but not received (2 tickets)
    _t("LOG-1023", "delivered_not_received", "Marked delivered, not received", "Dev K.", "high", True, "Tracking says marked delivered yesterday but I never received it.", proof_photo=False, gps_match=False),
    _t("LOG-1024", "delivered_not_received", "Left with security desk", "Anita M.", "medium", False, "It was marked delivered but the security desk says they did not receive it.", signature="unreadable", gps_match=True),
    # Group 9: Return requests (4 tickets)
    _t("LOG-1025", "return_reason", "Return for size", "Kavya S.", "low", True, "I want to return order BB1001, size is too small.", reason="size", days_since_delivery=3, category="shoes"),
    _t("LOG-1026", "return_reason", "Changed my mind inside window", "Rahul N.", "low", False, "I want to return my shirt BB1002, changed my mind.", reason="changed_mind", days_since_delivery=5, category="shirt"),
    _t("LOG-1027", "return_reason", "Return outside window", "Shreya L.", "low", False, "Please refund order BB1002, I received it 12 days ago and don't want it.", reason="changed_mind", days_since_delivery=12, category="shirt"),
    _t("LOG-1028", "return_reason", "Non-returnable category", "Imran Z.", "low", False, "Can I return the innerwear pack BB1003? Changed my mind.", reason="changed_mind", days_since_delivery=2, category="innerwear"),
    # Group 10: Escalation cases (4 tickets)
    _t("LOG-2001", "ship_lost", "Parcel lost after 7 days", "Rahul E.", "critical", True, "My parcel has had no trace for 7 days and the courier says it is lost.", days_no_scan=8, trace_raised=True, escalate=True),
    _t("LOG-2002", "claim_high_value", "Damaged phone, high value", "Simran D.", "critical", True, "My high value phone BB1004 arrived damaged and I want a refund.", order_value=45999, photos_attached=True, escalate=True),
    _t("LOG-2003", "customs_hold", "International parcel held at customs", "Acme Imports", "high", True, "Our international parcel is held at customs and asks for an invoice.", hold_reason="MISSING_INVOICE", escalate=True),
    _t("LOG-2004", "return_abuse", "Repeated returns, empty box", "Account BB-7781", "high", True, "Customer reports an empty box again, with repeated returns on this account.", returns_90d=5, empty_box_claims=2, escalate=True),
]

TICKETS_BY_ID = {t["id"]: t for t in TICKETS}
