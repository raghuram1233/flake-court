"""pytest plugin that applies one Flake Court condition to a test session.

Loaded with `-p flakecourt.pytest_plugin`. It reads the condition from
environment variables, so the project under test needs no changes:

  FLAKE_NOW        frozen UTC time, ISO format (e.g. 2026-12-31T22:00:00)
  FLAKE_TZ_OFFSET  hours added to UTC to get local time (e.g. 5.5)
  FLAKE_ORDER      default | reversed | shuffle-1 | shuffle-2 ...
  FLAKE_SEED       seed for Python's global `random`
"""

import os
import random

_freezer = None


def pytest_configure(config):
    global _freezer
    random.seed(int(os.environ.get("FLAKE_SEED", "0")))
    now = os.environ.get("FLAKE_NOW")
    if now:
        from freezegun import freeze_time

        _freezer = freeze_time(now, tz_offset=float(os.environ.get("FLAKE_TZ_OFFSET", "0")))
        _freezer.start()


def pytest_unconfigure(config):
    if _freezer is not None:
        _freezer.stop()


def pytest_collection_modifyitems(session, config, items):
    order = os.environ.get("FLAKE_ORDER", "default")
    if order == "reversed":
        items.reverse()
    elif order.startswith("shuffle-"):
        random.Random(order).shuffle(items)
