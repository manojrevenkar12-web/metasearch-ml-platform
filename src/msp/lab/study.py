"""Run every design on every seed of a split and summarise, with paired bootstrap intervals.

Designs are compared on the same worlds. Regret differences are resampled by day (a day's searches share a
model, a feed and the same fares), pooled over seeds.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

import numpy as np
from threadpoolctl import threadpool_limits

from msp.config import Config
from msp.lab import ops
from msp.rng import stream

SCALARS = (
    "regret_per_1k",
    "saving_vs_always_buy_per_1k",
    "regret_after_drift_per_1k",
    "fallback_share",
    "retrains",
    "releases_rejected",
    "drift_alarms",
    "leaky_model_served_days",
    "searches_served_broken",
    "assistant_wrong_per_10k",
    "assistant_bad_shipped",
    "assistant_good_blocked",
    "training_cost",
    "compute_cost",
    "silent_detect_days_max",
    "leak_offline_auc",
    "leak_online_auc",
)


def _mean(rows: list[dict[str, Any]], k: str) -> float | None:
    vals = [r[k] for r in rows if r.get(k) is not None]
    return round(float(np.mean(vals)), 3) if vals else None


def _day_sums(reg: np.ndarray, days: np.ndarray) -> np.ndarray:
    return np.bincount(days, weights=reg, minlength=int(days.max()) + 1)


def paired(a: list[np.ndarray], b: list[np.ndarray], n_searches: int, boot: int, g: np.random.Generator):
    """Mean difference in regret per 1k searches (b - a) with a 95% interval, resampling days."""
    diffs = np.concatenate([y - x for x, y in zip(a, b, strict=True)])
    point = diffs.sum() / n_searches * 1000
    idx = g.integers(0, diffs.size, size=(boot, diffs.size))
    bs = diffs[idx].sum(1) / n_searches * 1000
    lo, hi = np.percentile(bs, [2.5, 97.5])
    return {"diff_per_1k": round(float(point), 1), "ci95": [round(float(lo), 1), round(float(hi), 1)]}


def derive(summary: dict[str, dict[str, Any]], cfg: Config) -> dict[str, float]:
    p, t = summary["platform"], summary["team_owned"]
    weeks = cfg.world["fares"]["weeks"]

    def share(a: float, b: float) -> float:
        return round(1 - a / b, 4) if b else 0.0

    return {
        "regret_reduction_vs_team_owned": share(p["regret_per_1k"], t["regret_per_1k"]),
        "broken_searches_reduction_by_skew_check": share(
            p["searches_served_broken"], summary["minus_skew_check"]["searches_served_broken"]
        ),
        "training_cost_reduction_by_spot": share(p["training_cost"], summary["minus_spot"]["training_cost"]),
        "assistant_wrong_reduction_by_gate": share(
            p["assistant_wrong_per_10k"], summary["minus_eval_gate"]["assistant_wrong_per_10k"]
        ),
        "weeks": weeks,
    }


def run(cfg: Config, split: str, progress=print) -> dict[str, Any]:
    seeds = cfg.lab["seeds"][split]
    names = cfg.design_names()
    per_seed: dict[str, list[dict[str, Any]]] = {n: [] for n in names}
    day_regret: dict[str, list[np.ndarray]] = {n: [] for n in names}
    n_served = 0
    day_counts: list[np.ndarray] = []
    with threadpool_limits(1):
        for seed in seeds:
            W = ops.build_world(cfg, split, seed)
            days = W.s.t[W.s.t >= 14]
            n_served += days.size
            day_counts.append(np.bincount(days, minlength=int(days.max()) + 1).astype(float))
            for n in names:
                r = ops.run(cfg, W, n)
                day_regret[n].append(_day_sums(r.pop("regret_array"), days))
                r.pop("rate_shift", None)
                per_seed[n].append({"seed": seed, **r})
                progress(f"{split} seed {seed} {n}: regret/1k {r['regret_per_1k']:.0f}")
    g = stream(0, f"bootstrap:{split}")
    boot = cfg.lab["bootstrap"]
    summary = {n: {k: _mean(per_seed[n], k) for k in SCALARS} for n in names}
    comparisons = {
        "platform_vs_team_owned": paired(day_regret["platform"], day_regret["team_owned"], n_served, boot, g),
        **{
            f"{n}_vs_platform": paired(day_regret["platform"], day_regret[n], n_served, boot, g)
            for n in names
            if n not in ("platform", "team_owned")
        },
    }
    derived = derive(summary, cfg)
    weekly = {}
    cnt = np.sum(day_counts, axis=0)
    for n in ("team_owned", "platform", "minus_pit_and_canary", "monthly_retrain", "minus_drift_retrain"):
        reg = np.sum(day_regret[n], axis=0)
        wk = np.arange(reg.size) // 7
        r = np.bincount(wk, weights=reg) / np.maximum(1, np.bincount(wk, weights=cnt)) * 1000
        weekly[n] = [round(float(v), 1) for v in r[2:]]
    out = {
        "split": split,
        "seeds": seeds,
        "summary": summary,
        "comparisons": comparisons,
        "derived": derived,
        "weekly_regret_per_1k": weekly,
        "per_seed": per_seed,
    }
    out["result_hash"] = hashlib.sha256(
        json.dumps({"summary": summary, "comparisons": comparisons, "derived": derived}, sort_keys=True).encode()
    ).hexdigest()[:16]
    return out


def write(root, split: str, out: dict[str, Any]) -> str:
    from pathlib import Path

    p = Path(root) / "results" / f"{split}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, indent=1, sort_keys=True, default=_jsonable) + "\n")
    return out["result_hash"]


def _jsonable(v: Any) -> Any:
    if isinstance(v, np.generic):
        return v.item()
    raise TypeError(type(v))
