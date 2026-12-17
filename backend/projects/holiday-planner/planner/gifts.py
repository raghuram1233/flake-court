"""Holiday Planner: secret santa, a shared gift list and order receipts.

Three bugs on purpose, each caused by a different condition:
  - receipt_date: timezone
  - GiftList / DEFAULT_LIST: test order
  - secret_santa: random seed
"""

import random
from datetime import date, datetime


def receipt_date() -> date:
    """The date printed on the customer's receipt, in their own timezone."""
    # BUG: uses the UTC date. Late in the evening in India, or early in the
    # morning in the US, the receipt shows the wrong day.
    return datetime.utcnow().date()


class GiftList:
    def __init__(self, items=[]):  # BUG: the default list is shared by every GiftList
        self.items = items

    def add(self, item: str):
        self.items.append(item)


def secret_santa(names: list[str]) -> dict[str, str]:
    """Who gives a gift to whom. Nobody should draw their own name."""
    receivers = names[:]
    random.shuffle(receivers)
    # BUG: a plain shuffle can leave someone paired with themselves.
    return dict(zip(names, receivers))
