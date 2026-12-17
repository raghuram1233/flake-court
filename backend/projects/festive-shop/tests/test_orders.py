from datetime import date, timedelta

from shop.orders import (
    delivery_week_label,
    estimated_delivery,
    festive_discount,
    order_total,
)


def test_order_total():
    assert order_total({"wool-scarf": 1, "plum-cake": 2}) == 1699


def test_festive_discount():
    assert festive_discount(1699) == 1530
    assert festive_discount(999) == 999


def test_delivery_is_in_the_future():
    assert estimated_delivery() > date.today()


def test_delivery_week_label_is_a_real_week():
    year_text, _, week_text = delivery_week_label().partition(" week ")
    # Raises ValueError if the week does not exist, e.g. "2027 week 53".
    monday = date.fromisocalendar(int(year_text), int(week_text), 1)
    assert monday <= estimated_delivery() < monday + timedelta(days=7)
