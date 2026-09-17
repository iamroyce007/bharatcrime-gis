"""Interpretable model zoo for aggregate count targets."""
from __future__ import annotations

import logging

import numpy as np
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import PoissonRegressor
from sklearn.metrics import mean_absolute_error, mean_poisson_deviance, mean_squared_error, r2_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import FunctionTransformer, StandardScaler

log = logging.getLogger(__name__)

_XGB_ERROR: str | None = None
try:  # XGBoost needs an OpenMP runtime (libgomp / libomp); degrade gracefully and say so.
    from xgboost import XGBRegressor
except Exception as exc:  # noqa: BLE001
    XGBRegressor = None
    _XGB_ERROR = f"XGBoost unavailable: {type(exc).__name__}. Install the OpenMP runtime (macOS: brew install libomp)."


def xgboost_status() -> dict:
    return {"available": XGBRegressor is not None, "message": _XGB_ERROR}


class NaiveLastYear:
    """Persistence baseline: ŷ_t = count_{t−1}."""

    def __init__(self, features: list[str]):
        self.idx = features.index("lag1_count")

    def fit(self, X, y):
        return self

    def predict(self, X):
        return np.nan_to_num(np.asarray(X)[:, self.idx], nan=0.0)


def _signed_log(X):
    X = np.asarray(X, dtype=float)
    return np.sign(X) * np.log1p(np.abs(X))


def make_model(name: str, features: list[str], seed: int = 42):
    if name == "naive":
        return NaiveLastYear(features)
    if name == "poisson":
        return make_pipeline(SimpleImputer(strategy="median"), FunctionTransformer(_signed_log), StandardScaler(),
                             PoissonRegressor(alpha=1e-3, max_iter=1000))
    if name == "random_forest":
        return make_pipeline(SimpleImputer(strategy="median"),
                             RandomForestRegressor(n_estimators=150, max_depth=10, min_samples_leaf=5, max_features=0.6, n_jobs=-1, random_state=seed))
    if name == "xgboost":
        if XGBRegressor is None:
            raise RuntimeError(_XGB_ERROR)
        return XGBRegressor(n_estimators=500, max_depth=5, learning_rate=0.05, subsample=0.8, colsample_bytree=0.8,
                            objective="count:poisson", random_state=seed, n_jobs=-1)
    raise ValueError(f"unknown model {name}")


MODEL_INFO = {
    "naive": {"label": "Baseline — last year's count", "family": "baseline"},
    "poisson": {"label": "Poisson regression (GLM, log link)", "family": "baseline"},
    "random_forest": {"label": "Random Forest", "family": "tree ensemble"},
    "xgboost": {"label": "XGBoost (Poisson objective)", "family": "gradient boosting"},
}


def metrics(y_true, y_pred) -> dict:
    y_true = np.asarray(y_true, dtype=float)
    y_pred = np.clip(np.asarray(y_pred, dtype=float), 1e-6, None)
    out = {
        "mae": float(mean_absolute_error(y_true, y_pred)),
        "rmse": float(np.sqrt(mean_squared_error(y_true, y_pred))),
        "r2": float(r2_score(y_true, y_pred)) if len(y_true) > 1 else None,
        "poisson_deviance": float(mean_poisson_deviance(y_true, y_pred)),
        "n": int(len(y_true)),
    }
    denom = np.abs(y_true).sum()
    out["wape_pct"] = float(np.abs(y_true - y_pred).sum() / denom * 100) if denom else None
    return out
