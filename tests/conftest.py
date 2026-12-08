from __future__ import annotations

import copy
from pathlib import Path

import pytest

from msp import config

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def cfg():
    return config.load(ROOT)


@pytest.fixture(scope="session")
def small_cfg(cfg):
    """Twelve weeks, fewer searches, every incident early enough to happen: fast enough for unit tests."""
    c = copy.deepcopy(cfg)
    c.world["fares"].update(weeks=12, searches_per_week=2500, routes=12)
    c.world["incidents"]["dev"] = {
        "feed_outage": [{"start": 30, "days": 2}],
        "schema_rename": [{"start": 45, "feature": "price_lag_3d"}],
        "unit_change": [{"start": 55, "feature": "price_now", "factor": 100}],
        "leaky_feature": [{"week": 6}],
        "drift": [{"start": 60, "sweet_spot_day": 14, "late_rise": 1.0}],
        "bad_assistant": [{"week": 3, "rate": 0.06}],
    }
    return c
