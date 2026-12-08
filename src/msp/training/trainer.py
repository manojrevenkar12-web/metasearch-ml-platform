"""Training for the fare-advice model: buy now, or wait a week?

The model gets the contract's raw features plus ratios that make routes comparable. It estimates the
probability that waiting is cheaper; the serving code advises "wait" above 0.5.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score


def design_matrix(raw: np.ndarray, names: tuple[str, ...], days_out: np.ndarray, base: np.ndarray) -> np.ndarray:
    """Raw contract features -> model inputs. Missing or zero prices become NaN, which the booster routes."""
    col = {n: raw[:, i] for i, n in enumerate(names)}
    with np.errstate(divide="ignore", invalid="ignore"):
        now = np.where(col["price_now"] > 0, col["price_now"], np.nan)
        feats = [
            days_out.astype(float),
            now / base,
            now / np.where(col["price_lag_1d"] > 0, col["price_lag_1d"], np.nan),
            now / np.where(col["price_lag_3d"] > 0, col["price_lag_3d"], np.nan),
            now / np.where(col["price_lag_7d"] > 0, col["price_lag_7d"], np.nan),
            col["vol_7d"],
        ]
        if "price_ref_7d" in col:
            feats.append(now / np.where(col["price_ref_7d"] > 0, col["price_ref_7d"], np.nan))
    return np.column_stack(feats)


@dataclass
class FareModel:
    version: str
    features: tuple[str, ...]
    model: HistGradientBoostingClassifier
    trained_on: str  # data hash
    offline_auc: float
    offline_brier: float = float("nan")
    train_matrix_sample: np.ndarray = field(repr=False, default_factory=lambda: np.zeros((0, 0)))

    def predict(self, x: np.ndarray) -> np.ndarray:
        return self.model.predict_proba(x)[:, 1]


def data_hash(x: np.ndarray, y: np.ndarray) -> str:
    h = hashlib.sha256(np.ascontiguousarray(np.nan_to_num(np.round(x, 6), nan=-1.0)).tobytes())
    h.update(np.ascontiguousarray(y).tobytes())
    return h.hexdigest()[:16]


def train(version: str, features: tuple[str, ...], x: np.ndarray, y: np.ndarray, x_val=None, y_val=None) -> FareModel:
    m = HistGradientBoostingClassifier(
        max_iter=120, learning_rate=0.08, max_leaf_nodes=31, min_samples_leaf=40, l2_regularization=1.0, random_state=0
    )
    m.fit(x, y.astype(int))
    auc = brier = float("nan")
    if x_val is not None and y_val is not None and len(np.unique(y_val)) == 2:
        pv = m.predict_proba(x_val)[:, 1]
        auc = float(roc_auc_score(y_val, pv))
        brier = float(np.mean((pv - y_val) ** 2))
    step = max(1, x.shape[0] // 4000)
    return FareModel(version, features, m, data_hash(x, y), auc, brier, x[::step].copy())
