"""The decisions. Pure functions of (order, dated rules, claim, time): no database, no network, no model.

When a rule is silent or a fact is missing the answer is "human", with the reason recorded.
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

DHAKA = timezone(timedelta(hours=6))


@dataclass
class Decision:
    outcome: str            # do | refuse | human | ask | approve | review
    code: str               # reply template
    why: list[str] = field(default_factory=list)


def _change(order, rule, verb):
    done = {"cancel": "already_cancelled", "address": "address_cancelled"}[verb]
    if order["status"] == "cancelled":
        return Decision("refuse", done)
    if order["status"] is None or "conflicting_rows" in order["flags"]:
        return Decision("human", f"{verb}_human", ["order status is unknown in the export"])
    if order["status"] == "delivered":
        return Decision("refuse", f"{verb}_delivered")
    if rule is None:
        return Decision("human", f"{verb}_human", ["brand policy does not cover this"])
    if rule["payments"] and order["payment"] not in rule["payments"]:
        return Decision("human", f"{verb}_human", [f"policy covers only {'/'.join(rule['payments'])} orders"])
    if order["status"] in rule["statuses"]:
        return Decision("do", {"cancel": "cancelled", "address": "address_changed"}[verb])
    return Decision("refuse", f"{verb}_shipped")


def cancel(order, rules):
    return _change(order, rules["cancel"], "cancel")


def address(order, rules):
    return _change(order, rules["address_change"], "address")


def return_days(order, rule, sent_at: datetime) -> int:
    for sale in rule["sale_items"]:
        if sale["match"] in order["item"].lower() and sent_at.astimezone(DHAKA).month in sale["months"]:
            return rule["sale_days"]
    return rule["days"]


def _within(order, sent_at: datetime, limit: timedelta) -> bool | None:
    """True if provably inside the window, else None. Delivery cannot precede the order, so an order younger than
    the window is inside it. There is no delivery date, so "too late" can never be proven from this data."""
    if order["order_date"] is None:
        return None
    start = datetime.combine(order["order_date"], datetime.min.time(), DHAKA)
    return True if timedelta(0) <= sent_at - start <= limit else None


def refund(order, rules, reason: str, sent_at: datetime, *, photo: bool, photo_ok: bool, recent_auto_bdt: int,
           auto_enabled: bool, limit: int) -> Decision:
    if order["total_bdt"] is None or order["status"] is None or "conflicting_rows" in order["flags"]:
        return Decision("human", "refund_human", ["order total or status is unknown in the export"])
    if order["status"] != "delivered":
        if order["payment"] == "COD":
            return Decision("refuse", "refund_nothing_paid")
        if order["status"] == "cancelled":
            return Decision("review", "refund_pending", ["prepaid order was cancelled; check it was not already refunded"])
        return Decision("human", "refund_human", [f"order is '{order['status']}', not delivered"])
    if reason in ("unspecified", None):
        return Decision("ask", "refund_reason")
    if reason == "not_received":
        return Decision("human", "refund_human", ["marked delivered, but the customer says it never came"])

    why: list[str] = []
    if reason == "changed_mind":
        rule = rules["returns"]
        if rule is None:
            return Decision("human", "refund_human", ["brand policy does not cover returns"])
        if not rule["accepted"]:
            return Decision("refuse", "return_refused")
        days = return_days(order, rule, sent_at)
        why.append(f"return: staff must receive the item and check it is {rule['condition']}")
        if not _within(order, sent_at, timedelta(days=days)):
            why.append(f"delivery date unknown, so the {days}-day window cannot be confirmed")
    else:
        rule = rules["dead_on_arrival"] if reason == "dead_on_arrival" else rules["damaged"]
        if rule is None:
            why.append("brand policy does not cover this kind of damage")
        else:
            if rule["photo_required"] and not photo:
                return Decision("ask", "refund_photo", ["policy requires a photo"])
            if rule["photo_required"] and not photo_ok:
                why.append("the photo check did not clearly confirm the damage")
            hours = rule["report_within_hours"]
            if hours and not _within(order, sent_at, timedelta(hours=hours)):
                why.append(f"delivery time unknown, so the {hours}-hour limit cannot be confirmed")
    if order["payment"] == "COD":
        why.append("cash on delivery: there is no original payment method to refund to")
    if order["total_bdt"] > limit:
        why.append(f"BDT {order['total_bdt']:,} is above the BDT {limit:,} limit")
    elif recent_auto_bdt + order["total_bdt"] > limit:
        why.append(f"this customer's automatic refunds would pass BDT {limit:,} in 24 hours")
    if not auto_enabled:
        why.append("automatic refunds are switched off for this brand")
    return Decision("review", "refund_pending", why) if why else Decision("approve", "refund_auto")
