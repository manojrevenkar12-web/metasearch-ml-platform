"""Twenty-six weeks of a travel search engine's ML, run day by day under one operating model.

Every design sees the same fares, searches, incidents and random draws. What differs is what the platform
does: point-in-time features, freshness and skew checks with a fallback, a canary on feature distributions,
drift-triggered retraining, an eval gate for the assistant, and spot training.

Each day: the production fare model advises every search (buy now or wait a week) from online features, or
falls back to "buy now" when a check says its inputs cannot be trusted. Regret is what the traveller loses
against the better of the two. At day ends: scheduled or drift-triggered retrains, releases, detections, fixes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
from sklearn.metrics import roc_auc_score

from msp import cost as costmod
from msp.config import Config
from msp.features import offline, online, skew
from msp.llm import evals
from msp.monitoring.drift import psi
from msp.rng import stream
from msp.training import trainer
from msp.world import fares as fw

LEAK = "price_ref_7d"


@dataclass
class World:
    """Everything a seed fixes, computed once and shared by all designs."""

    seed: int
    split: str
    incidents: dict[str, Any]
    fares: fw.Fares
    s: fw.Searches
    now: np.ndarray
    later: np.ndarray
    wait_better: np.ndarray
    offline_pit: np.ndarray  # [n, base features + leak] point in time
    leak_naive: np.ndarray  # [n] the leaky hand-written join
    by_day: dict[int, np.ndarray]
    models: dict[tuple, trainer.FareModel | None] = field(default_factory=dict)


def build_world(cfg: Config, split: str, seed: int) -> World:
    w = cfg.world
    inc = w["incidents"][split]
    fares = fw.simulate(w, inc, seed)
    s = fw.searches(w, seed)
    now, later, y = fw.outcome(fares, s, w["fares"]["wait_days"])
    feats = (*offline.BASE_FEATURES, LEAK)
    pit = offline.compute(fares, s, feats, point_in_time=True)
    naive = offline.compute(fares, s, (LEAK,), point_in_time=False)[:, 0]
    days = {int(d): np.flatnonzero(s.t == d) for d in np.unique(s.t)}
    return World(seed, split, inc, fares, s, now, later, y, pit, naive, days)


def _features(leak_in_contract: bool) -> tuple[str, ...]:
    return (*offline.BASE_FEATURES, LEAK) if leak_in_contract else tuple(offline.BASE_FEATURES)


def _offline_raw(W: World, idx: np.ndarray, feats: tuple[str, ...], naive_leak: bool) -> np.ndarray:
    raw = W.offline_pit[idx][:, : len(feats)].copy()
    if naive_leak and LEAK in feats:
        raw[:, feats.index(LEAK)] = W.leak_naive[idx]
    return raw


def _train(W: World, end_day: int, start_day: int, feats: tuple[str, ...], naive_leak: bool, version: str):
    key = (end_day, start_day, feats, naive_leak)
    if key in W.models:
        return W.models[key]
    labelled = (W.s.t <= end_day - 7) & (W.s.t >= start_day)
    idx = np.flatnonzero(labelled)
    if idx.size < 2000:
        return None
    raw = _offline_raw(W, idx, feats, naive_leak)
    x = trainer.design_matrix(raw, feats, W.s.k[idx], W.fares.base[W.s.route[idx]])
    y = W.wait_better[idx]
    val = W.s.t[idx] > end_day - 14
    m = trainer.train(version, feats, x[~val], y[~val], x[val], y[val]) if (~val).sum() > 1000 else None
    W.models[key] = m
    return m


def _profile(W: World, idx: np.ndarray, edges: list[int]) -> np.ndarray:
    """Share of searches where waiting paid off, per days-out band."""
    b = np.digitize(W.s.k[idx], edges[1:-1])
    y = W.wait_better[idx]
    return np.array([y[b == i].mean() if np.any(b == i) else np.nan for i in range(len(edges) - 1)])


@dataclass
class Incident:
    key: str
    kind: str
    start: int
    detected: int | None = None
    repaired: int | None = None
    searches_served_broken: int = 0


def run(cfg: Config, W: World, design_name: str) -> dict[str, Any]:
    d = cfg.design(design_name)
    pol = cfg.designs["policy"]
    w = cfg.world
    det = w["detection"]
    inc = W.incidents
    weeks = w["fares"]["weeks"]
    last_day = weeks * 7 - 1

    advice = np.zeros(W.s.n, bool)
    fallback = np.zeros(W.s.n, bool)
    p_served = np.zeros(W.s.n)
    served_by_model = np.zeros(W.s.n, bool)
    profiles: dict[str, np.ndarray] = {}
    model: trainer.FareModel | None = None
    last_good: trainer.FareModel | None = None  # the last model in production without the leak
    model_naive_leak = False
    leak_fixed = False
    leak_week = inc.get("leaky_feature", [{}])[0].get("week", 10**6)
    window_start_floor = 0
    fixed: set[str] = set()
    incidents: dict[str, Incident] = {}
    for kind in ("feed_outage", "schema_rename", "unit_change"):
        for i, ev in enumerate(inc.get(kind, [])):
            incidents[f"{kind}:{i}"] = Incident(f"{kind}:{i}", kind, ev["start"])
    log: dict[str, Any] = {"retrains": 0, "rejected": [], "drift_alarms": [], "leak": {}}
    compute = 0.0
    pending_drift_retrain: int | None = None
    last_alarm = -100

    for day in range(0, last_day + 1):
        idx = W.by_day.get(day, np.array([], int))
        week = day // 7
        feats = model.features if model else tuple(offline.BASE_FEATURES)
        if idx.size and model is not None:
            sub = W.s.take(idx)
            view = online.serving_view(W.fares, sub, day, feats, inc, fixed)
            raw = view.raw
            fb = np.zeros(idx.size, bool)  # searches answered by the fallback, not the model as trained
            masked: list[str] = []
            if d["freshness_slo"] and np.any(view.age_hours > pol["freshness_slo_hours"]):
                masked += [f for f in feats if f != LEAK]  # every fare feature is stale
            # silent data problems: a skew check finds them within hours; otherwise a person finds them days later
            for key in view.broken_fields:
                ev = incidents.get(key)
                if ev is None or ev.kind == "feed_outage":
                    continue
                if ev.detected is None:
                    if d["skew_check"]:
                        # the real check: online values against an offline recompute of the same searches
                        off = W.offline_pit[idx][:, : len(feats)]
                        if day >= ev.start + det["platform_hours"] / 24 and skew.compare(
                            raw, off, feats, pol["skew_psi_max"]
                        ):
                            ev.detected = day
                    elif day >= ev.start + det["manual_days"]:
                        ev.detected = day
                if ev.detected is not None and d["skew_check"]:
                    masked.append(W.incidents[ev.kind][int(key.split(":")[1])]["feature"])
            if masked:
                fb[:] = True
                if pol["fallback"] == "mask":
                    raw = raw.copy()
                    for f in set(masked):
                        raw[:, feats.index(f)] = np.nan
            x = trainer.design_matrix(raw, feats, sub.k, W.fares.base[sub.route])
            p = model.predict(x)
            if masked and pol["fallback"] == "buy_now":
                p = np.zeros_like(p)
            for key in view.broken_fields:
                ev = incidents.get(key)
                if ev is not None and not masked:
                    ev.searches_served_broken += idx.size
            advice[idx] = p > 0.5
            fallback[idx] = fb
            p_served[idx] = p
            served_by_model[idx] = ~fb
        # drift: once labels mature, the share of searches where waiting paid off is compared per days-out band
        # with the share in the model's training window; a change in how fares move shows up here first
        if d["drift_retrain"] and model is not None and day - last_alarm > 14 and model.version in profiles:
            lo, hi = day - pol["label_delay_days"] - 6, day - pol["label_delay_days"]
            m = (W.s.t >= lo) & (W.s.t <= hi)
            if m.sum() > 1000:
                live = _profile(W, np.flatnonzero(m), pol["drift_buckets"])
                shift = float(np.nanmax(np.abs(live - profiles[model.version])))
                log.setdefault("rate_shift", []).append((day, round(shift, 3)))
                if shift > pol["drift_rate_shift_max"]:
                    log["drift_alarms"].append(day)
                    last_alarm = day
                    pending_drift_retrain = day + pol["drift_retrain_after_days"]
                    window_start_floor = lo
        # end of day: repairs of detected silent problems happen the next day
        for ev in incidents.values():
            if ev.kind == "feed_outage":
                o = inc["feed_outage"][int(ev.key.split(":")[1])]
                if day == ev.start:
                    ev.detected = (
                        day if d["freshness_slo"] else min(ev.start + det["manual_days"], ev.start + o["days"])
                    )
                if day == ev.start + o["days"] - 1:
                    ev.repaired = day + 1
            elif ev.detected is not None and ev.repaired is None and day >= ev.detected:
                ev.repaired = day + 1
                fixed.add(ev.key)
        # leaky model in production: found by a person after a while, then rolled back
        if model_naive_leak and "shipped_day" in log["leak"] and day >= log["leak"]["shipped_day"] + det["manual_days"]:
            log["leak"]["rolled_back_day"] = day
            model, model_naive_leak, leak_fixed = last_good, False, True
        # retraining
        end_of_week = day % 7 == 6
        scheduled = end_of_week and (week == 1 or (week > 1 and (week + 1) % d["retrain_every_weeks"] == 0))
        drift_now = pending_drift_retrain is not None and day >= pending_drift_retrain
        if (scheduled or drift_now) and day < last_day:
            leak_in_contract = week + 1 >= leak_week
            cfeats = _features(leak_in_contract)
            naive = leak_in_contract and not d["enforce_pit"] and not leak_fixed
            start = max(window_start_floor, day - 7 - pol["training_window_weeks"] * 7 + 1)
            if drift_now:
                pending_drift_retrain = None
            cand = _train(W, day, start, cfeats, naive, f"w{week}d{day}")
            if cand is None:
                continue
            log["retrains"] += 1
            profiles[cand.version] = _profile(
                W, np.flatnonzero((W.s.t <= day - 7) & (W.s.t >= start)), pol["drift_buckets"]
            )
            compute += costmod.training_run(w["cost"], d["spot"])
            nxt = W.by_day.get(day + 1, np.array([], int))
            if naive and "trained_day" not in log["leak"]:
                # how the leak looks: great offline, worse on what serving actually sees
                ahead = np.flatnonzero((W.s.t > day) & (W.s.t <= day + 7))
                sub = W.s.take(ahead)
                v = online.serving_view(W.fares, sub, day + 1, cfeats, {}, set())
                xa = trainer.design_matrix(v.raw, cfeats, sub.k, W.fares.base[sub.route])
                log["leak"].update(
                    trained_day=day,
                    offline_auc=cand.offline_auc,
                    online_auc=float(roc_auc_score(W.wait_better[ahead], cand.predict(xa))),
                )
            release = True
            if d["canary"] and nxt.size:
                # parity canary: the candidate's own offline feature definitions, recomputed for a slice of
                # tomorrow's searches, must agree with what serving will hand it
                g = stream(W.seed, f"canary:{day}")
                can = nxt[g.random(nxt.size) < pol["canary_share"]]
                sub = W.s.take(can)
                v = online.serving_view(W.fares, sub, day + 1, cfeats, inc, fixed)
                flagged = skew.compare(v.raw, _offline_raw(W, can, cfeats, naive), cfeats, pol["skew_psi_max"])
                if flagged:
                    release = False
                    name, share, _ = max(flagged, key=lambda f: f[1])
                    log["rejected"].append({"day": day, "feature": name, "mismatch": round(share, 3), "leaky": naive})
                    if naive:
                        leak_fixed = True  # the team switches to the platform's point-in-time definition
            if release:
                if not model_naive_leak and model is not None:
                    last_good = model
                model = cand
                model_naive_leak = naive
                if naive:
                    log["leak"].setdefault("shipped_day", day + 1)

    # ---- assistant
    a = w["assistant"]
    bad = {b["week"]: b["rate"] for b in inc.get("bad_assistant", [])}
    prod_rate = a["base_wrong_price_rate"]
    wrong = 0.0
    shipped_bad = blocked_bad = blocked_good = 0
    for week in range(weeks):
        cand_rate = bad.get(week, a["base_wrong_price_rate"])
        ok = True
        if d["eval_gate"]:
            res = evals.gate(stream(W.seed, f"eval:{week}"), cand_rate, a["eval_sample"], pol["eval_gate_max_rate"])
            ok = res.passed
        if ok:
            prod_rate = cand_rate
            shipped_bad += week in bad
        else:
            blocked_bad += week in bad
            blocked_good += week not in bad
        wrong += a["answers_per_week"] * prod_rate
    compute += 0.0

    # ---- summary
    served = W.s.t >= 14  # from the first model on
    reg = fw.regret(advice, W.now, W.later)
    base_reg = fw.regret(np.zeros(W.s.n, bool), W.now, W.later)
    per_k = 1000.0 / served.sum()
    inc_out = {
        k: {
            "kind": v.kind,
            "detected_after_days": None if v.detected is None else v.detected - v.start,
            "repaired_after_days": None if v.repaired is None else v.repaired - v.start,
            "searches_served_broken": v.searches_served_broken,
        }
        for k, v in incidents.items()
    }
    drift_start = inc.get("drift", [{}])[0].get("start")
    first_alarm_after = [
        a_ - drift_start for a_ in log["drift_alarms"] if drift_start is not None and a_ >= drift_start
    ]
    post = served & (W.s.t >= (drift_start or 10**6) + 14)
    return {
        "design": design_name,
        "regret_per_1k": float(reg[served].sum() * per_k),
        "saving_vs_always_buy_per_1k": float((base_reg[served] - reg[served]).sum() * per_k),
        "advice_accuracy": float(((advice == W.wait_better) | fallback)[served & ~fallback].mean())
        if np.any(served & ~fallback)
        else 0.0,
        "fallback_share": float(fallback[served].mean()),
        "regret_after_drift_per_1k": float(reg[post].sum() * 1000.0 / max(1, post.sum())),
        "retrains": log["retrains"],
        "releases_rejected": len(log["rejected"]),
        "rejections": log["rejected"],
        "drift_alarms": len(log["drift_alarms"]),
        "drift_detected_after_days": first_alarm_after[0] if first_alarm_after else None,
        "leak": log["leak"],
        "rate_shift": log.get("rate_shift", []),
        "leaky_model_served_days": (log["leak"].get("rolled_back_day", last_day + 1) - log["leak"]["shipped_day"])
        if "shipped_day" in log["leak"]
        else 0,
        "incidents": inc_out,
        "searches_served_broken": int(sum(v.searches_served_broken for v in incidents.values())),
        "silent_detect_days_max": max(
            (v.detected - v.start if v.detected is not None else last_day + 1 - v.start)
            for v in incidents.values()
            if v.kind != "feed_outage"
        )
        if any(v.kind != "feed_outage" for v in incidents.values())
        else 0,
        "leak_offline_auc": log["leak"].get("offline_auc"),
        "leak_online_auc": log["leak"].get("online_auc"),
        "assistant_wrong_per_10k": float(wrong / (a["answers_per_week"] * weeks) * 10000),
        "assistant_bad_shipped": shipped_bad,
        "assistant_bad_blocked": blocked_bad,
        "assistant_good_blocked": blocked_good,
        "compute_cost": float(compute + w["cost"]["serving_per_week"] * weeks),
        "training_cost": float(compute),
        "regret_array": reg[served],
    }


__all__ = ["World", "build_world", "psi", "run"]
