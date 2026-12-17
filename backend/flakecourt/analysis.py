"""Work out which condition causes the failures.

For each factor (date, timezone, test order, seed) we look for the yes/no
question that best separates passes from failures, e.g. "is the date between
Dec 27 and Jan 1?". The factor whose question explains the most (information
gain) is reported as the cause. Buckets per factor are kept for display.
"""

import math
from collections import defaultdict
from datetime import date, datetime

from .conditions import local_time

FACTORS = {
    "date": "Date",
    "tz_offset": "Timezone",
    "order": "Test order",
    "seed": "Random seed",
}


def date_bucket(cond: dict) -> str:
    t = local_time(cond)
    if t.month == 12 and t.day >= 28:
        return "Dec 28-31"
    if t.month == 12 and t.day >= 20:
        return "Dec 20-27"
    if t.month == 1 and t.day <= 7:
        return "Jan 1-7"
    return "Rest of the year"


def bucket(factor: str, cond: dict) -> str:
    if factor == "date":
        return date_bucket(cond)
    if factor == "tz_offset":
        h = cond["tz_offset"]
        return "UTC" if h == 0 else f"UTC{h:+g}"
    return str(cond[factor])


def days_from_new_year(cond: dict) -> int:
    """Days from the nearest Jan 1 in the time the code sees: Dec 30 is -2, Jan 2 is +1."""
    d = local_time(cond).date()
    after = (d - date(d.year, 1, 1)).days
    before = (d - date(d.year + 1, 1, 1)).days
    return after if after < -before else before


def _crosses_midnight(cond: dict) -> bool:
    return local_time(cond).date() != datetime.fromisoformat(cond["now"]).date()


def _day_label(offset: int) -> str:
    return f"Dec {32 + offset}" if offset < 0 else f"Jan {1 + offset}"


def _ig(results: list[dict], inside, base: float) -> float:
    n = len(results)
    a = [r for r in results if inside(r["condition"])]
    b = [r for r in results if not inside(r["condition"])]
    rem = sum(len(g) / n * _entropy(sum(not r["passed"] for r in g), len(g)) for g in (a, b) if g)
    return base - rem


def best_split(results: list[dict], factor: str, base: float) -> dict | None:
    """The yes/no question about one factor that best separates passes from failures."""
    candidates = []
    if factor == "date":
        for lo in range(-12, 9):
            for hi in range(lo, 9):
                label = _day_label(lo) if lo == hi else f"{_day_label(lo)} to {_day_label(hi)}"
                candidates.append((f"the date is {label}",
                                   lambda c, lo=lo, hi=hi: lo <= days_from_new_year(c) <= hi, hi - lo))
    else:
        # Sort values by failure rate; the best yes/no split is a prefix of that order.
        stats = defaultdict(lambda: [0, 0])
        for r in results:
            s = stats[bucket(factor, r["condition"])]
            s[0] += 1
            s[1] += 0 if r["passed"] else 1
        ranked = sorted(stats, key=lambda v: (-stats[v][1] / stats[v][0], v))
        for k in range(1, len(ranked)):
            group = ranked[:k]  # the values that fail most
            names = ", ".join(group[:-1]) + (" or " if len(group) > 1 else "") + group[-1]
            candidates.append((f"{FACTORS[factor].lower()} is {names}",
                               lambda c, g=frozenset(group): bucket(factor, c) in g, len(group)))
        if factor == "tz_offset":
            candidates.append(("the local date differs from the UTC date (it is already tomorrow or still "
                               "yesterday there)", _crosses_midnight, 0))
    best = None
    for text, inside, width in candidates:
        gain = _ig(results, inside, base)
        # prefer more gain, then the narrower window
        if best is None or gain > best[0] + 1e-9 or (abs(gain - best[0]) <= 1e-9 and width < best[3]):
            best = (gain, text, inside, width)
    if best is None:
        return None
    gain, text, inside, _ = best
    a = [r for r in results if inside(r["condition"])]
    b = [r for r in results if not inside(r["condition"])]
    return {
        "when": text,
        "gain": gain,
        "inside": {"runs": len(a), "failed": sum(not r["passed"] for r in a)},
        "outside": {"runs": len(b), "failed": sum(not r["passed"] for r in b)},
    }


def _entropy(fails: int, n: int) -> float:
    if n == 0 or fails in (0, n):
        return 0.0
    p = fails / n
    return -(p * math.log2(p) + (1 - p) * math.log2(1 - p))


def analyze(results: list[dict]) -> dict:
    """results: [{condition, passed, failed_tests}, ...]"""
    n = len(results)
    fails = sum(1 for r in results if not r["passed"])
    summary = {"total": n, "failed": fails, "passed": n - fails, "factors": [], "cause": None}
    if n == 0:
        return summary
    base = _entropy(fails, n)

    for key, label in FACTORS.items():
        groups = defaultdict(lambda: [0, 0])  # bucket -> [runs, fails]
        for r in results:
            g = groups[bucket(key, r["condition"])]
            g[0] += 1
            g[1] += 0 if r["passed"] else 1
        bs = best_split(results, key, base) if base else None
        summary["factors"].append(
            {
                "factor": key,
                "label": label,
                "split": bs and {k: v for k, v in bs.items() if k != "gain"},
                "explained": round(bs["gain"] / base, 4) if bs and base else 0.0,
                "buckets": sorted(
                    ({"bucket": b, "runs": c, "failed": f, "rate": round(f / c, 3)} for b, (c, f) in groups.items()),
                    key=lambda x: -x["rate"],
                ),
            }
        )
    summary["factors"].sort(key=lambda f: -f["explained"])

    failing_tests = defaultdict(int)
    for r in results:
        for t in r.get("failed_tests", []):
            failing_tests[t] += 1
    summary["failing_tests"] = dict(sorted(failing_tests.items(), key=lambda x: -x[1]))

    if fails == 0:
        summary["verdict"] = f"All {n} runs passed."
        return summary
    if fails == n:
        summary["verdict"] = f"All {n} runs failed: the test is broken, not flaky."
        return summary
    top = summary["factors"][0]
    if top["explained"] < 0.15:
        summary["verdict"] = f"{fails} of {n} runs failed, but no single condition explains it."
        return summary
    sp = top["split"]
    summary["cause"] = top["factor"]
    summary["verdict"] = (
        f"{fails} of {n} runs failed. Cause: {top['label'].lower()}. "
        f"When {sp['when']}: {sp['inside']['failed']} of {sp['inside']['runs']} runs failed. "
        f"Otherwise: {sp['outside']['failed']} of {sp['outside']['runs']}."
    )
    return summary
