"""The online feature store: what the serving path actually sees, and how old it is.

A fare feed updates the online store once a day. Incidents change what serving sees without changing the
offline truth: an outage freezes the values, a schema rename makes a field disappear, a unit change scales it.
`OnlineStore` is the service's in-process store (a Kafka consumer keeps it fed in production);
`serving_view` produces the same thing for a whole day of searches in the study.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from msp.features.offline import LAGS
from msp.world.fares import MAX_DAYS_OUT, Fares, Searches


@dataclass
class OnlineStore:
    """Latest feature values per key, with the time they were written."""

    values: dict[str, dict[str, float]] = field(default_factory=dict)
    written_at: dict[str, float] = field(default_factory=dict)

    def put(self, key: str, features: dict[str, float], at: float | None = None) -> None:
        self.values[key] = dict(features)
        self.written_at[key] = time.time() if at is None else at

    def get(self, key: str, now: float | None = None) -> tuple[dict[str, float] | None, float]:
        """Features and their age in hours; (None, inf) if the key was never written."""
        if key not in self.values:
            return None, float("inf")
        now = time.time() if now is None else now
        return self.values[key], (now - self.written_at[key]) / 3600.0


@dataclass
class DayView:
    raw: np.ndarray  # [n, features] as served
    age_hours: np.ndarray  # [n]
    broken_fields: list[str]  # fields that are missing or wrong online today


def serving_view(
    fares: Fares, s: Searches, day: int, features: tuple[str, ...], incidents: dict[str, Any], fixed: set[str]
) -> DayView:
    """Online features for the searches of one day, with that day's incidents applied.

    fixed: incident ids already repaired by then (e.g. "schema_rename:0"); a repaired incident has no effect.
    """
    feed_day = day  # the feed has today's snapshot
    for i, ev in enumerate(incidents.get("feed_outage", [])):
        if f"feed_outage:{i}" not in fixed and ev["start"] <= day < ev["start"] + ev["days"]:
            feed_day = ev["start"] - 1
    age = np.full(s.n, 6.0 + 24.0 * (day - feed_day))
    cols = []
    for name in features:
        if name in LAGS:
            cols.append(fares.price[s.route, s.d, np.clip(s.d - (feed_day - LAGS[name]), 0, MAX_DAYS_OUT)])
        elif name == "vol_7d":
            ks = np.clip(s.d[:, None] - (feed_day - np.arange(8))[None, :], 0, MAX_DAYS_OUT)
            cols.append(np.std(np.log(fares.price[s.route[:, None], s.d[:, None], ks]), axis=1, ddof=1))
        elif name == "price_ref_7d":
            # online there is only the past: the fare a week before today's snapshot
            cols.append(fares.price[s.route, s.d, np.clip(s.d - (feed_day - 7), 0, MAX_DAYS_OUT)])
        else:
            raise KeyError(name)
    raw = np.column_stack(cols)
    broken = []
    for kind in ("schema_rename", "unit_change"):
        for i, ev in enumerate(incidents.get(kind, [])):
            key = f"{kind}:{i}"
            if key in fixed or day < ev["start"] or ev["feature"] not in features:
                continue
            j = features.index(ev["feature"])
            raw[:, j] = np.nan if kind == "schema_rename" else raw[:, j] * ev["factor"]
            broken.append(key)
    for i, ev in enumerate(incidents.get("feed_outage", [])):
        if f"feed_outage:{i}" not in fixed and ev["start"] <= day < ev["start"] + ev["days"]:
            broken.append(f"feed_outage:{i}")
    return DayView(raw, age, broken)
