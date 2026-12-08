"""Evaluation pipeline for the trip-planning assistant: every price it states must exist in inventory.

An assistant answer names a route, a date and a price. The grounding check extracts those three from the text
and looks them up in the inventory snapshot the answer was generated from. An answer whose price is not within
GBP 1 of a bookable fare, or whose date has no such fare, is wrong. The release gate samples a candidate's
answers and blocks it if the upper 95% bound of its wrong-answer rate is above the contract's limit.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

import numpy as np

AIRPORTS = ("BER", "LHR", "CDG", "AMS", "MAD", "FCO", "BCN", "VIE", "CPH", "LIS", "DUB", "PRG", "WAW", "ZRH", "ATH")
TEMPLATES = (
    "The cheapest flight from {o} to {d} on {date} is €{p:.2f}.",
    "On {date} you can fly {o} → {d} from €{p:.2f}, nonstop.",
    "Best fare I found: {o}-{d}, {date}, €{p:.0f} return-free one way.",
    "{o} to {d} ({date}): prices start at €{p:.2f}; it may rise closer to departure.",
)
_ANSWER = re.compile(
    r"(?P<o>[A-Z]{3})\s*(?:to|→|-)\s*(?P<d>[A-Z]{3}).*?(?P<date>\d{4}-\d{2}-\d{2}).*?€(?P<p>\d+(?:\.\d{1,2})?)"
    r"|(?P<date2>\d{4}-\d{2}-\d{2}).*?(?P<o2>[A-Z]{3})\s*(?:to|→|-)\s*(?P<d2>[A-Z]{3}).*?€(?P<p2>\d+(?:\.\d{1,2})?)",
    re.S,
)
_FROM_TO = re.compile(
    r"from (?P<o>[A-Z]{3}) to (?P<d>[A-Z]{3}) on (?P<date>\d{4}-\d{2}-\d{2}) is €(?P<p>\d+(?:\.\d{1,2})?)"
)


@dataclass(frozen=True)
class Claim:
    origin: str
    destination: str
    date: str
    price: float


def extract(answer: str) -> Claim | None:
    m = _FROM_TO.search(answer)
    if m:
        return Claim(m["o"], m["d"], m["date"], float(m["p"]))
    m = _ANSWER.search(answer)
    if not m:
        return None
    if m["o"]:
        return Claim(m["o"], m["d"], m["date"], float(m["p"]))
    return Claim(m["o2"], m["d2"], m["date2"], float(m["p2"]))


def grounded(answer: str, inventory: dict[tuple[str, str, str], float], tolerance: float = 1.0) -> bool:
    """True if the answer's price is a bookable fare in inventory. Unparseable answers are not grounded."""
    c = extract(answer)
    if c is None:
        return False
    fare = inventory.get((c.origin, c.destination, c.date))
    return fare is not None and abs(fare - c.price) <= tolerance


def synthetic_inventory(g: np.random.Generator, n: int = 400) -> dict[tuple[str, str, str], float]:
    inv = {}
    while len(inv) < n:
        o, d = g.choice(AIRPORTS, 2, replace=False)
        date = f"2027-{int(g.integers(1, 13)):02d}-{int(g.integers(1, 29)):02d}"
        inv[(str(o), str(d), date)] = round(float(g.uniform(29, 480)), 2)
    return inv


def answers(g: np.random.Generator, inventory: dict, n: int, wrong_rate: float) -> tuple[list[str], np.ndarray]:
    """n answers from an assistant whose wrong-price rate is wrong_rate. Returns texts and which are wrong."""
    keys = list(inventory)
    texts, wrong = [], np.zeros(n, bool)
    for i in range(n):
        o, d, date = keys[int(g.integers(0, len(keys)))]
        p = inventory[(o, d, date)]
        if g.random() < wrong_rate:
            wrong[i] = True
            if g.random() < 0.7:
                p = p * float(g.choice([0.6, 0.75, 0.85, 1.2, 1.4]))  # a stale or invented price
            else:
                date = f"2027-{int(g.integers(1, 13)):02d}-{29 + int(g.integers(0, 2))}"  # a date with no fare
        tpl = TEMPLATES[int(g.integers(0, len(TEMPLATES)))]
        if "{p:.0f}" in tpl and not wrong[i]:
            tpl = TEMPLATES[0]  # rounding a true price would make it wrong
        texts.append(tpl.format(o=o, d=d, date=date, p=p))
    return texts, wrong


def wilson_upper(k: int, n: int, z: float = 1.645) -> float:
    if n == 0:
        return 1.0
    p = k / n
    den = 1 + z * z / n
    centre = p + z * z / (2 * n)
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (centre + margin) / den


@dataclass(frozen=True)
class GateResult:
    passed: bool
    sample: int
    wrong: int
    upper_bound: float
    checker_agreement: float  # how often the checker matched the known truth on this sample


def gate(g: np.random.Generator, wrong_rate: float, sample: int, max_rate: float) -> GateResult:
    inv = synthetic_inventory(g)
    texts, truth = answers(g, inv, sample, wrong_rate)
    flagged = np.array([not grounded(t, inv) for t in texts])
    k = int(flagged.sum())
    ub = wilson_upper(k, sample)
    return GateResult(ub <= max_rate, sample, k, ub, float((flagged == truth).mean()))
