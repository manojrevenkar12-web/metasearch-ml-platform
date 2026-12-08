"""The offline feature store: fare snapshots in a table, features computed by SQL as of each search.

The SQL is written once, in the platform, from the features a contract declares. Every join is point-in-time:
a feature for a search at day t only sees snapshots observed on or before t. A team writing its own join is
the failure this prevents: a team's own `price_ref_7d` with a flipped sign reads the fare a week *after* the
search, which is the answer to "should I wait?". Under the platform's as-of join that row is simply not there.

The SQL runs on DuckDB here and is transpiled to Trino with sqlglot (`sql/trino/`), so the same definitions
would run against the data lake.
"""

from __future__ import annotations

import duckdb
import numpy as np
import sqlglot

from msp.world.fares import MAX_DAYS_OUT, Fares, Searches

LAGS = {"price_now": 0, "price_lag_1d": 1, "price_lag_3d": 3, "price_lag_7d": 7}
BASE_FEATURES = (*LAGS, "vol_7d")


def snapshots(fares: Fares) -> dict[str, np.ndarray]:
    r, d, k = np.meshgrid(
        np.arange(fares.price.shape[0]), np.arange(fares.days), np.arange(MAX_DAYS_OUT + 1), indexing="ij"
    )
    return {
        "route": r.ravel().astype(np.int32),
        "dep": d.ravel().astype(np.int32),
        "obs_day": (d - k).ravel().astype(np.int32),
        "price": fares.price.ravel(),
    }


def feature_sql(features: tuple[str, ...], point_in_time: bool = True) -> str:
    """SQL for the requested features. point_in_time=False reproduces a hand-written join with a leak."""
    cols = []
    for name in features:
        if name in LAGS:
            cols.append(f"MAX(CASE WHEN f.obs_day = s.t - {LAGS[name]} THEN f.price END) AS {name}")
        elif name == "vol_7d":
            cols.append("STDDEV_SAMP(CASE WHEN f.obs_day BETWEEN s.t - 7 AND s.t THEN LN(f.price) END) AS vol_7d")
        elif name == "price_ref_7d":
            # meant as "the fare a week before the search"; the team's hand-written version has the sign flipped
            # and reads the fare a week *after* it, which no serving path can know
            off = 7 if point_in_time else -7
            cols.append(f"MAX(CASE WHEN f.obs_day = s.t - ({off}) THEN f.price END) AS price_ref_7d")
        else:
            raise KeyError(f"no feature definition for {name}")
    join_window = "AND f.obs_day <= s.t" if point_in_time else ""
    return (
        "SELECT s.id, " + ", ".join(cols) + "\n"
        "FROM searches s\n"
        "JOIN fare_snapshots f ON f.route = s.route AND f.dep = s.dep " + join_window + "\n"
        "GROUP BY s.id ORDER BY s.id"
    )


def to_trino(sql: str) -> str:
    return sqlglot.transpile(sql, read="duckdb", write="trino", pretty=True)[0]


def compute(fares: Fares, s: Searches, features: tuple[str, ...], point_in_time: bool = True) -> np.ndarray:
    """Features for every search, in search order, as an [n, len(features)] array."""
    con = duckdb.connect()
    snap = snapshots(fares)
    con.register("fare_snapshots", snap)
    con.register(
        "searches",
        {
            "id": np.arange(s.n, dtype=np.int64),
            "route": s.route.astype(np.int32),
            "dep": s.d.astype(np.int32),
            "t": s.t.astype(np.int32),
        },
    )
    out = con.execute(feature_sql(features, point_in_time)).fetchnumpy()
    con.close()
    return np.column_stack([np.asarray(out[f], dtype=float) for f in features])
