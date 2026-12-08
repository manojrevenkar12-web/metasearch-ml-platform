"""Simulated airfares with a known future, and the searches people make against them.

For each route and departure day the fare is observed once a day from 68 days out to departure:
    price = route base x season x booking curve(days out) x exp(deviation)
The deviation follows an AR(1) process, so a fare that is high today tends to fall back, and the curve has a
sweet spot about a month out. Whether waiting a week pays off is therefore partly predictable, which is what a
"buy now or wait" model has to learn. A drift incident moves the sweet spot for every fare observed after it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from msp.rng import stream

MAX_DAYS_OUT = 68  # 60-day booking window + 7 days of lags + today


@dataclass
class Fares:
    price: np.ndarray  # [route, departure_day, days_out] GBP
    base: np.ndarray  # [route]
    days: int  # departure days simulated

    def at(self, r: np.ndarray, d: np.ndarray, k: np.ndarray) -> np.ndarray:
        return self.price[r, d, np.clip(k, 0, MAX_DAYS_OUT)]


def curve(k: np.ndarray, sweet_spot_day: float, depth: float, late_rise: float) -> np.ndarray:
    k = k.astype(float)
    return (
        1.0
        + late_rise * np.clip((7 - k) / 7, 0, None)
        + 0.10 * np.clip((14 - k) / 14, 0, None)
        - depth * np.exp(-(((k - sweet_spot_day) / 9.0) ** 2))
        + 0.04 * k / 60.0
    )


def simulate(world: dict[str, Any], incidents: dict[str, Any], seed: int) -> Fares:
    f = world["fares"]
    g = stream(seed, "fares")
    routes = f["routes"]
    days = f["weeks"] * 7 + f["window_days"] + 2
    base = g.uniform(*f["base_price"], size=routes)
    k = np.arange(MAX_DAYS_OUT + 1)
    d = np.arange(days)
    t = d[:, None] - k[None, :]  # observation day of each (departure, days out)

    c = f["curve"]
    shape = curve(k, c["sweet_spot_day"], c["sweet_spot_depth"], c["late_rise"])[None, :].repeat(days, axis=0)
    for ev in incidents.get("drift", []):
        new = curve(k, ev["sweet_spot_day"], c["sweet_spot_depth"], ev["late_rise"])[None, :].repeat(days, axis=0)
        shape = np.where(t >= ev["start"], new, shape)
    season = 1 + 0.15 * np.sin(2 * np.pi * d / 91.0)

    z = np.zeros((routes, days, MAX_DAYS_OUT + 1))
    eps = g.normal(0, f["noise"], size=z.shape)
    z[:, :, MAX_DAYS_OUT] = eps[:, :, MAX_DAYS_OUT] / np.sqrt(1 - f["ar"] ** 2)
    for kk in range(MAX_DAYS_OUT - 1, -1, -1):  # time runs towards departure: days out falls
        z[:, :, kk] = f["ar"] * z[:, :, kk + 1] + eps[:, :, kk]
    price = base[:, None, None] * season[None, :, None] * shape[None, :, :] * np.exp(z)
    return Fares(np.round(price, 2), base, days)


@dataclass
class Searches:
    """Searches in arrival order. t: day of the search; k: days to departure; d = t + k."""

    route: np.ndarray
    t: np.ndarray
    k: np.ndarray
    week: np.ndarray

    @property
    def d(self) -> np.ndarray:
        return self.t + self.k

    @property
    def n(self) -> int:
        return int(self.route.size)

    def take(self, idx: np.ndarray) -> Searches:
        return Searches(self.route[idx], self.t[idx], self.k[idx], self.week[idx])


def searches(world: dict[str, Any], seed: int) -> Searches:
    f = world["fares"]
    g = stream(seed, "searches")
    per = f["searches_per_week"]
    weeks = f["weeks"]
    n = per * weeks
    week = np.repeat(np.arange(weeks), per)
    t = week * 7 + g.integers(0, 7, n)
    order = np.argsort(t, kind="stable")
    k = g.integers(1, f["window_days"] + 1, n)
    route = g.integers(0, f["routes"], n)
    return Searches(route[order], t[order], k[order], week[order])


def outcome(fares: Fares, s: Searches, wait_days: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Price now, price after waiting, and the truth label (waiting was cheaper)."""
    now = fares.at(s.route, s.d, s.k)
    later = fares.at(s.route, s.d, np.maximum(0, s.k - wait_days))
    return now, later, later < now


def regret(advice_wait: np.ndarray, now: np.ndarray, later: np.ndarray) -> np.ndarray:
    """EUR a traveller loses against the better of buying now or a week later."""
    paid = np.where(advice_wait, later, now)
    return paid - np.minimum(now, later)
