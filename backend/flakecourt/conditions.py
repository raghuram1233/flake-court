"""Generate the conditions a test is run under: date, timezone, test order, seed."""

import random
from datetime import datetime, timedelta, timezone

TZ_OFFSETS = [-8.0, -5.0, 0.0, 1.0, 5.5, 9.0]
ORDERS = ["default", "reversed", "shuffle-1", "shuffle-2"]
SEEDS = list(range(8))


def generate(n: int = 100, seed: int | None = None) -> list[dict]:
    """Return n conditions. About 60% of dates fall near a New Year,
    where date bugs hide; the rest are spread over the whole year."""
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        year = rng.choice([2024, 2025, 2026])
        if rng.random() < 0.6:
            new_year = datetime(year + 1, 1, 1, tzinfo=timezone.utc)
            now = new_year + timedelta(hours=rng.uniform(-8 * 24, 6 * 24))
        else:
            start = datetime(year, 1, 1, tzinfo=timezone.utc)
            now = start + timedelta(hours=rng.uniform(0, 365 * 24))
        out.append(
            {
                "now": now.replace(tzinfo=None, microsecond=0).isoformat(),
                "tz_offset": rng.choice(TZ_OFFSETS),
                "order": rng.choice(ORDERS),
                "seed": rng.choice(SEEDS),
            }
        )
    return out


def local_time(cond: dict) -> datetime:
    """The time the code under test sees: frozen UTC plus the offset."""
    return datetime.fromisoformat(cond["now"]) + timedelta(hours=cond["tz_offset"])


def to_env(cond: dict) -> dict[str, str]:
    return {
        "FLAKE_NOW": cond["now"],
        "FLAKE_TZ_OFFSET": str(cond["tz_offset"]),
        "FLAKE_ORDER": cond["order"],
        "FLAKE_SEED": str(cond["seed"]),
    }
