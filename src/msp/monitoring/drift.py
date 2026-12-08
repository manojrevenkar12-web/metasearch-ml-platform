"""Population stability index (PSI): how far a live distribution has moved from a reference one."""

from __future__ import annotations

import numpy as np


def psi(reference: np.ndarray, live: np.ndarray, bins: int = 10) -> float:
    """PSI over reference quantile bins. NaN is its own bin, so a feature that goes missing shows up."""
    ref, liv = np.asarray(reference, float), np.asarray(live, float)
    if ref.size == 0 or liv.size == 0:
        return 0.0
    ref_ok, liv_ok = ref[np.isfinite(ref)], liv[np.isfinite(liv)]
    edges = np.unique(np.quantile(ref_ok, np.linspace(0, 1, bins + 1))) if ref_ok.size else np.array([0.0, 1.0])
    edges[0], edges[-1] = -np.inf, np.inf

    def dist(v: np.ndarray, ok: np.ndarray) -> np.ndarray:
        counts = np.histogram(ok, edges)[0].astype(float)
        counts = np.append(counts, v.size - ok.size)  # missing
        return np.clip(counts / max(1, v.size), 1e-4, None)

    p, q = dist(ref, ref_ok), dist(liv, liv_ok)
    return float(np.sum((q - p) * np.log(q / p)))


def max_feature_psi(reference: np.ndarray, live: np.ndarray) -> tuple[float, int]:
    """Largest PSI over the columns, and which column."""
    vals = [psi(reference[:, j], live[:, j]) for j in range(reference.shape[1])]
    j = int(np.argmax(vals))
    return float(vals[j]), j
