"""Festive Shop: a tiny online shop for winter gifts.

This code has a bug on purpose. It works all year, then breaks around
New Year. Flake Court finds it and proves the fix works.
"""

from datetime import date, timedelta

PRICES = {
    "wool-scarf": 799,
    "plum-cake": 450,
    "fairy-lights": 299,
    "hot-chocolate": 199,
}

DELIVERY_DAYS = 2


def order_total(items: dict[str, int]) -> int:
    """Total price in rupees for {product: quantity}."""
    return sum(PRICES[name] * qty for name, qty in items.items())


def festive_discount(total: int) -> int:
    """10% off orders of 1000 rupees or more."""
    return total - total // 10 if total >= 1000 else total


def estimated_delivery() -> date:
    return date.today() + timedelta(days=DELIVERY_DAYS)


def delivery_week_label() -> str:
    """Label shown at checkout, e.g. "2026 week 51"."""
    d = estimated_delivery()
    # BUG: mixes the calendar year with the ISO week number.
    # Jan 1, 2027 is in ISO week 53 of 2026, so this prints "2027 week 53".
    return f"{d.year} week {d.isocalendar()[1]}"
