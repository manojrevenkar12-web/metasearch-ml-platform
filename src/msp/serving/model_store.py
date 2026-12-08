"""The production fare-advice model and its online features, as the service holds them.

At start-up the service trains the contract's model on a simulated world (so the demo runs with no data
lake) and loads one day of online features into the store. In production the model comes from the release
step of the contract's DAG and the store is fed by the Kafka consumer (`msp.features.kafka`).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from msp import config
from msp.features import offline, online
from msp.platform.contracts import Contract, load_all
from msp.training import trainer
from msp.world import fares as fw

TODAY = 56  # the simulated "today": eight weeks of history behind it


@dataclass
class Production:
    contract: Contract
    model: trainer.FareModel
    base: np.ndarray  # route base fares, the model's normaliser
    store: online.OnlineStore
    today: int
    known_broken: set[str] = field(default_factory=set)  # features the skew check has flagged and masked

    def key(self, route: int, departure: int) -> str:
        return f"{route}:{departure}"


def load(root: Path, seed: int = 7) -> Production:
    cfg = config.load(root)
    contract = next(c for c in load_all(root) if c.name == "fare_advice")
    assert contract.training and contract.label
    w = cfg.world
    f = fw.simulate(w, {}, seed)
    s = fw.searches(w, seed)
    _, _, y = fw.outcome(f, s, w["fares"]["wait_days"])
    lo = TODAY - contract.label.delay_days - 7 * contract.training.window_weeks
    idx = np.flatnonzero((s.t > lo) & (s.t <= TODAY - contract.label.delay_days))
    feats = contract.features
    raw = offline.compute(f, s.take(idx), feats)
    x = trainer.design_matrix(raw, feats, s.k[idx], f.base[s.route[idx]])
    val = s.t[idx] > TODAY - contract.label.delay_days - 7
    model = trainer.train(f"fare_advice-d{TODAY}", feats, x[~val], y[idx][~val], x[val], y[idx][val])
    store = online.OnlineStore()
    # today's snapshot: every route and departure still bookable
    r, d = np.meshgrid(
        np.arange(f.price.shape[0]), np.arange(TODAY, min(f.days, TODAY + fw.MAX_DAYS_OUT)), indexing="ij"
    )
    r, d = r.ravel(), d.ravel()
    today = fw.Searches(route=r, t=np.full(r.size, TODAY), k=d - TODAY, week=np.full(r.size, TODAY // 7))
    view = online.serving_view(f, today, TODAY, feats, {}, set())
    import time

    now = time.time()
    for i in range(r.size):
        store.put(f"{r[i]}:{d[i]}", dict(zip(feats, map(float, view.raw[i]), strict=True)), at=now - 6 * 3600)
    return Production(contract, model, f.base, store, TODAY)


def advise(p: Production, route: int, departure: int, now: float | None = None) -> dict:
    assert p.contract.serving
    if not 0 <= route < p.base.size:
        raise KeyError(f"unknown route {route}")
    feats, age = p.store.get(p.key(route, departure), now)
    if feats is None:
        raise KeyError(f"no online features for route {route}, departure day {departure}")
    names = p.contract.features
    raw = np.array([[feats.get(n, np.nan) for n in names]], dtype=float)
    masked = sorted(p.known_broken & set(names))
    stale = age > p.contract.serving.freshness_slo_hours
    if stale:
        masked = list(names)
    fallback = None
    if masked:
        fallback = p.contract.serving.fallback
        for n in masked:
            raw[0, names.index(n)] = np.nan
    days_out = departure - p.today
    x = trainer.design_matrix(raw, names, np.array([days_out]), p.base[[route]])
    prob = float(p.model.predict(x)[0])
    if fallback == "buy_now":
        prob = 0.0
    return {
        "advice": "wait" if prob > 0.5 else "buy_now",
        "p_wait_cheaper": round(prob, 4),
        "model_version": p.model.version,
        "trained_on": p.model.trained_on,
        "feature_age_hours": round(age, 2),
        "masked_features": masked,
        "fallback": fallback,
    }
