from flakecourt.analysis import analyze, days_from_new_year


def cond(now, tz=0.0, order="default", seed=0):
    return {"now": now, "tz_offset": tz, "order": order, "seed": seed}


def test_days_from_new_year_uses_local_time():
    assert days_from_new_year(cond("2026-12-30T12:00:00")) == -2
    assert days_from_new_year(cond("2027-01-02T12:00:00")) == 1
    # 22:00 UTC on Dec 31 is already Jan 1 in India (UTC+5.5)
    assert days_from_new_year(cond("2026-12-31T22:00:00", tz=5.5)) == 0


def test_finds_date_as_cause():
    results = []
    for day in range(20, 32):
        for order in ("default", "reversed"):
            results.append({
                "condition": cond(f"2026-12-{day}T12:00:00", order=order),
                "passed": day < 29,
                "failed_tests": [] if day < 29 else ["test_x"],
            })
    a = analyze(results)
    assert a["cause"] == "date"
    assert a["factors"][0]["split"]["when"] == "the date is Dec 29 to Dec 31"


def test_finds_order_as_cause():
    results = [
        {"condition": cond(f"2026-06-{d:02d}T12:00:00", order=o), "passed": o != "reversed", "failed_tests": []}
        for d in range(1, 21) for o in ("default", "reversed")
    ]
    a = analyze(results)
    assert a["cause"] == "order"


def test_all_pass():
    a = analyze([{"condition": cond("2026-06-01T00:00:00"), "passed": True, "failed_tests": []}])
    assert a["cause"] is None and a["verdict"] == "All 1 runs passed."
