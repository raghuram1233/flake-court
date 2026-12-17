from datetime import date

from planner.gifts import receipt_date, secret_santa

FRIENDS = ["Asha", "Ben", "Chen", "Divya", "Eli"]


def test_receipt_shows_local_date():
    assert receipt_date() == date.today()


def test_secret_santa_nobody_draws_themselves():
    pairs = secret_santa(FRIENDS)
    assert sorted(pairs.values()) == sorted(FRIENDS)
    assert all(giver != receiver for giver, receiver in pairs.items())
