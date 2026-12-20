"""
Rent terms for a property.

A property's rent is set per month, for a number of months (1 to 12; 12 by
default). The total for that period is the actual rental price, and it is
what is kept in the property's "price" field, which tenancies, agreements,
payments and reports already use as the rent.

Properties created before this existed only have "price" (a yearly rent):
they count as 12 months at price / 12 a month.
"""
import calendar
from datetime import date, datetime, timedelta

DEFAULT_MONTHS = 12


def _months(value) -> int:
    try:
        n = int(float(value))
    except (TypeError, ValueError):
        return DEFAULT_MONTHS
    return n if 1 <= n <= 12 else DEFAULT_MONTHS


def rent_terms(property_item: dict) -> dict:
    months = _months(property_item.get("rent_months"))
    total = float(property_item.get("price") or 0)
    monthly = property_item.get("monthly_price")
    monthly = float(monthly) if monthly not in (None, "") else (round(total / months, 2) if months else total)
    return {"monthly_price": monthly, "rent_months": months, "total": total}


def apply_rent_terms(property_item: dict, monthly_price=None, rent_months=None, price=None) -> str:
    """Set a property's rent from the form. Returns an error message, or ""."""
    months = _months(rent_months if rent_months not in (None, "") else property_item.get("rent_months"))
    if monthly_price not in (None, ""):
        try:
            monthly = float(monthly_price)
        except (TypeError, ValueError):
            return "Enter the rent per month as a number"
        if monthly <= 0:
            return "The rent per month must be more than zero"
        property_item["monthly_price"] = round(monthly, 2)
        property_item["rent_months"] = months
        property_item["price"] = round(monthly * months, 2)
    elif price not in (None, ""):
        # Older forms send only the total
        total = float(price)
        if total <= 0:
            return "The price must be more than zero"
        property_item["price"] = round(total, 2)
        property_item["rent_months"] = months
        property_item["monthly_price"] = round(total / months, 2)
    elif rent_months not in (None, "") and property_item.get("price"):
        # Only the number of months changed: keep the monthly rent
        monthly = rent_terms(property_item)["monthly_price"]
        property_item["rent_months"] = months
        property_item["monthly_price"] = monthly
        property_item["price"] = round(monthly * months, 2)
    return ""


def add_months(day: date, months: int) -> date:
    m = day.month - 1 + months
    year, month = day.year + m // 12, m % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def rental_end_date(start: str, months: int) -> str:
    """Last day of a rental starting on `start` (YYYY-MM-DD) and lasting
    `months` months: 1 Feb 2027 for 12 months ends 31 Jan 2028."""
    d = datetime.strptime(start[:10], "%Y-%m-%d").date()
    return (add_months(d, _months(months)) - timedelta(days=1)).isoformat()


def period_at_signing(start, end, months, signed_on: date = None) -> dict:
    """The tenancy period that applies when the tenant signs on `signed_on`
    (today by default):
      - the planned start is still ahead (signing early): keep the planned dates
      - the planned start has passed while the agreement waited for a
        signature, or there are no dates: start on the signing day and run
        for the property's number of months
    Returns {"start_date", "end_date", "adjusted"}."""
    signed_on = signed_on or date.today()
    planned_start = planned_end = None
    try:
        planned_start = datetime.strptime(str(start)[:10], "%Y-%m-%d").date() if start else None
        planned_end = datetime.strptime(str(end)[:10], "%Y-%m-%d").date() if end else None
    except ValueError:
        planned_start = planned_end = None
    if planned_start and planned_end and planned_start >= signed_on:
        return {"start_date": planned_start.isoformat(), "end_date": planned_end.isoformat(), "adjusted": False}
    new_start = signed_on.isoformat()
    return {"start_date": new_start, "end_date": rental_end_date(new_start, months), "adjusted": True}
