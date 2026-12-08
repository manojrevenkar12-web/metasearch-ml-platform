"""Training-serving skew: the online values a model was served, against the offline values recomputed later.

The platform logs the online features of a sample of requests and recomputes them offline a few hours later.
Any feature whose online values disagree with offline beyond a tolerance, or whose distribution has moved, is
flagged with its name; that is what turns a silent schema rename into an alert.
"""

from __future__ import annotations

import numpy as np

from msp.monitoring.drift import psi


def compare(online: np.ndarray, offline: np.ndarray, names: tuple[str, ...], psi_max: float, rel_tol: float = 0.01):
    """Return [(feature, mismatch share, psi)] for features that disagree."""
    flagged = []
    for j, name in enumerate(names):
        on, off = online[:, j], offline[:, j]
        bad = ~np.isfinite(on) | (np.abs(on - off) > rel_tol * np.maximum(1e-9, np.abs(off)))
        share = float(bad.mean())
        p = psi(off, on)
        if share > 0.05 or p > psi_max:
            flagged.append((name, share, p))
    return flagged
