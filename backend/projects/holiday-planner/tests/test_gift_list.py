from planner.gifts import GiftList


def test_add_gift():
    gifts = GiftList()
    gifts.add("wool scarf")
    assert gifts.items == ["wool scarf"]


def test_new_list_is_empty():
    assert GiftList().items == []


def test_two_lists_are_separate():
    a, b = GiftList(["candle"]), GiftList(["mittens"])
    a.add("cocoa")
    assert b.items == ["mittens"]
