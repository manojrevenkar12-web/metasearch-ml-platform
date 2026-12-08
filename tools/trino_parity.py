"""The rendered Trino SQL returns what DuckDB returns, on a slice of the simulated fares.

python tools/trino_parity.py load > load.sql         # CREATE + INSERT for Trino's memory catalog
python tools/trino_parity.py compare <name> out.csv  # Trino's CSV output against DuckDB for contract <name>
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import numpy as np

from msp import config
from msp.features import offline
from msp.platform.contracts import load_all
from msp.world import fares as fw

ROOT = Path(__file__).resolve().parents[1]


def slice_world():
    cfg = config.load(ROOT)
    f = fw.simulate(cfg.world, {}, 1)
    s = fw.searches(cfg.world, 1)
    keep = (s.route < 2) & (s.d >= 40) & (s.d < 50) & (s.t >= 20)
    sub = s.take(np.flatnonzero(keep)[:60])
    small = fw.Fares(f.price[:2, :50, :], f.base[:2], 50)
    return small, sub


def load_sql() -> str:
    f, s = slice_world()
    snap = offline.snapshots(f)
    cols = zip(snap["route"], snap["dep"], snap["obs_day"], snap["price"], strict=True)
    rows = [f"({int(r)}, {int(d)}, {int(o)}, {float(p)!r})" for r, d, o, p in cols if 40 <= d < 50]
    srows = [f"({i}, {int(r)}, {int(d)}, {int(t)})" for i, (r, d, t) in enumerate(zip(s.route, s.d, s.t, strict=True))]
    return (
        "CREATE TABLE fare_snapshots (route integer, dep integer, obs_day integer, price double);\n"
        "CREATE TABLE searches (id bigint, route integer, dep integer, t integer);\n"
        f"INSERT INTO fare_snapshots VALUES {', '.join(rows)};\n"
        f"INSERT INTO searches VALUES {', '.join(srows)};\n"
    )


def compare(name: str, path: str) -> int:
    contract = next(c for c in load_all(ROOT) if c.name == name)
    f, s = slice_world()
    want = offline.compute(f, s, contract.features)
    with open(path) as fh:
        got = np.array([[float(x) if x != "" else np.nan for x in row[1:]] for row in csv.reader(fh)])
    ok = np.allclose(got, want, rtol=1e-9, atol=1e-9, equal_nan=True)
    verdict = "matches" if ok else "DIFFERS FROM"
    print(f"{name}: {got.shape[0]} searches x {got.shape[1]} features, Trino {verdict} DuckDB")
    return 0 if ok and got.shape == want.shape else 1


if __name__ == "__main__":
    if sys.argv[1] == "load":
        print(load_sql())
    else:
        sys.exit(compare(sys.argv[2], sys.argv[3]))
