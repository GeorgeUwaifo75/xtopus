"""
Commissions for Sub-Administrators and Agents.

Each Sub-Administrator and Agent account has a commission rate: a percentage
of a tenant's rent (0 by default, and 0 for accounts that existed before this).
When a tenant's rent payment is confirmed (an Administrator verifies an offline
payment, or a Paystack payment is confirmed), the Sub-Administrator or Agent
who processed that tenant, by requesting the tenant's assignment that was
approved, earns rate% of the rent, provided the rate is above 0.

The commission is recorded as "unpaid". When the Administrator pays it, it is
marked paid and registered as a "Commission" expense, which appears in the
expenses and Profit & Loss reports.
"""
import logging
from datetime import datetime

from database import new_id

logger = logging.getLogger(__name__)

EARNER_CATEGORIES = ("Sub-Administrator", "Agent")


def commission_rate(user: dict) -> float:
    """The account's commission percentage (0 when not set)."""
    try:
        rate = float((user or {}).get("commission_rate") or 0)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, min(100.0, rate))


def parse_rate(value):
    """A commission rate from a form: a number from 0 to 100, or None if invalid."""
    if value in (None, ""):
        return 0.0
    try:
        rate = float(value)
    except (TypeError, ValueError):
        return None
    if rate < 0 or rate > 100:
        return None
    return round(rate, 2)


def processor_for(data: dict, tenant_id: str, property_id: str):
    """The Sub-Administrator or Agent who processed this tenancy: the one whose
    assignment request for this tenant and property was approved (the latest,
    if there were several). None if an Administrator assigned the tenant."""
    users = {u.get("user_id"): u for u in data.get("users", [])}
    keys = {property_id}
    prop = next((p for p in data.get("properties", []) if property_id in (p.get("_id"), p.get("id"))), None)
    if prop:
        keys |= {prop.get("_id"), prop.get("id")}
    keys.discard(None)
    approved = [r for r in data.get("tenant_requests", [])
                if r.get("user_id") == tenant_id and r.get("property_id") in keys and r.get("status") == "approved"]
    approved.sort(key=lambda r: r.get("approved_at") or r.get("decided_at") or r.get("created_at") or "")
    for request in reversed(approved):
        staff = users.get(request.get("requested_by"))
        if staff and staff.get("user_category") in EARNER_CATEGORIES:
            return staff
    return None


def record_commission(data: dict, tenant: dict, property_id: str, rent_amount, payment_reference: str, source: str):
    """Add the commission earned on a confirmed rent payment to data (the caller
    saves). Returns the commission, or None when nothing is due."""
    try:
        rent = float(rent_amount or 0)
    except (TypeError, ValueError):
        rent = 0.0
    if rent <= 0:
        return None
    staff = processor_for(data, tenant.get("user_id"), property_id)
    rate = commission_rate(staff)
    if not staff or rate <= 0:
        return None
    commissions = data.setdefault("commissions", [])
    if any(c.get("tenant_id") == tenant.get("user_id") and c.get("payment_reference") == payment_reference
           for c in commissions):
        return None   # already recorded for this payment
    prop = next((p for p in data.get("properties", []) if property_id in (p.get("_id"), p.get("id"))), {}) or {}
    now = datetime.now().isoformat()
    commission = {
        "_id": new_id("com"),
        "staff_id": staff.get("user_id"),
        "staff_name": f"{staff.get('first_name', '')} {staff.get('last_name', '')}".strip() or staff.get("user_id"),
        "staff_category": staff.get("user_category"),
        "tenant_id": tenant.get("user_id"),
        "tenant_name": f"{tenant.get('first_name', '')} {tenant.get('last_name', '')}".strip() or tenant.get("user_id"),
        "property_id": prop.get("_id") or property_id,
        "property_name": prop.get("name") or tenant.get("assigned_property_name", ""),
        "rental_start_date": tenant.get("rental_start_date"),
        "rental_end_date": tenant.get("rental_end_date"),
        "rent_amount": round(rent, 2),
        "rate": rate,
        "amount": round(rent * rate / 100, 2),
        "payment_reference": payment_reference,
        "payment_source": source,
        "status": "unpaid",
        "earned_at": now,
        "created_at": now,
    }
    commissions.append(commission)
    logger.info(f"Commission {commission['amount']} ({rate}%) earned by {staff.get('user_id')} on {tenant.get('user_id')}'s rent")
    return commission


def pay_commissions(data: dict, commissions: list, paid_by: dict, method: str, reference: str, paid_on: str, note: str) -> list:
    """Mark commissions paid and register one "Commission" expense per staff
    member paid. The caller checks access and saves. Returns the expenses."""
    now = datetime.now().isoformat()
    by_staff = {}
    for c in commissions:
        by_staff.setdefault(c.get("staff_id"), []).append(c)
    expenses = []
    for staff_id, items in by_staff.items():
        total = round(sum(float(c.get("amount") or 0) for c in items), 2)
        props = sorted({c.get("property_name") or "" for c in items} - {""})
        expense = {
            "_id": new_id("exp"),
            "description": f"Commission paid to {items[0].get('staff_name')} ({staff_id}): "
                           f"{len(items)} tenanc{'y' if len(items) == 1 else 'ies'}" + (f" - {', '.join(props)}" if props else ""),
            "amount": total,
            "category": "Commission",
            "staff_id": staff_id,
            "commission_ids": [c.get("_id") for c in items],
            "property_id": items[0].get("property_id") if len({c.get("property_id") for c in items}) == 1 else None,
            "property_ids": sorted({c.get("property_id") for c in items} - {None}),
            "payment_method": method,
            "payment_reference": reference,
            "paid_on": paid_on,
            "note": note,
            "created_by": paid_by.get("user_id"),
            "created_at": now,
            "status": "verified",
        }
        data.setdefault("expenses", []).append(expense)
        for c in items:
            c.update(status="paid", paid_at=now, paid_on=paid_on, paid_by=paid_by.get("user_id"),
                     paid_method=method, paid_reference=reference, paid_note=note, expense_id=expense["_id"])
        expenses.append(expense)
    return expenses
