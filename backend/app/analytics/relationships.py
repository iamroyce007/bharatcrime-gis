"""Association analysis between recorded crime rates and geographic context variables.

Reports Pearson (linear, on log scales) and Spearman (monotonic, rank-based) correlations, an OLS
regression with heteroskedasticity-robust (HC3) standard errors, and Moran's I on the regression residuals.
Significant residual autocorrelation means observations are not independent and OLS inference is
over-confident — a spatial model (spatial lag/error) would be required. None of this establishes causation.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats

from app.analytics.spatial_stats import global_morans_i
from app.gis.weights import SpatialWeights

CAUSATION_NOTE = ("Association is not causation. Aggregate district-level relationships cannot be applied to individuals "
                  "(ecological fallacy), and both variables may be driven by unmeasured factors such as reporting practices, "
                  "policing intensity or urbanisation.")


def pearson_with_ci(x: np.ndarray, y: np.ndarray) -> dict:
    r, p = stats.pearsonr(x, y)
    n = len(x)
    if n > 3 and abs(r) < 1:
        z = np.arctanh(r)
        se = 1 / np.sqrt(n - 3)
        lo, hi = np.tanh(z - 1.96 * se), np.tanh(z + 1.96 * se)
    else:
        lo, hi = np.nan, np.nan
    return {"r": float(r), "p_value": float(p), "ci95": [float(lo), float(hi)]}


def analyse_relationship(df: pd.DataFrame, x_col: str, y_col: str, weights: SpatialWeights | None,
                         log_x: bool = True, log_y: bool = True) -> dict:
    data = df[["district_id", x_col, y_col]].replace([np.inf, -np.inf], np.nan).dropna()
    data = data[(data[x_col] >= 0) & (data[y_col] >= 0)]
    n = len(data)
    if n < 10:
        return {"status": "insufficient_data", "n": n, "message": "At least 10 districts with both values are required."}
    x = np.log1p(data[x_col].to_numpy(float)) if log_x else data[x_col].to_numpy(float)
    y = np.log1p(data[y_col].to_numpy(float)) if log_y else data[y_col].to_numpy(float)
    pear = pearson_with_ci(x, y)
    rho, p_s = stats.spearmanr(data[x_col], data[y_col])
    X = sm.add_constant(x)
    fit = sm.OLS(y, X).fit(cov_type="HC3")
    result = {
        "status": "ok", "n": n,
        "transform": {"x": "log1p" if log_x else "none", "y": "log1p" if log_y else "none"},
        "pearson": pear,
        "spearman": {"rho": float(rho), "p_value": float(p_s)},
        "ols": {
            "formula": f"{'log1p(' + y_col + ')' if log_y else y_col} ~ {'log1p(' + x_col + ')' if log_x else x_col}",
            "coef": float(fit.params[1]), "intercept": float(fit.params[0]),
            "std_err_hc3": float(fit.bse[1]), "p_value": float(fit.pvalues[1]),
            "ci95": [float(v) for v in fit.conf_int()[1]], "r_squared": float(fit.rsquared), "aic": float(fit.aic),
            "interpretation": (f"A 1% higher {x_col} is associated with ≈{fit.params[1]:.2f}% different {y_col} (elasticity, log–log)"
                               if log_x and log_y else None),
        },
        "scatter": [{"district_id": d, "x": float(a), "y": float(b)} for d, a, b in zip(data["district_id"], data[x_col], data[y_col])],
        "fit_line": _fit_line(data[x_col].to_numpy(float), fit, log_x, log_y),
        "causation_note": CAUSATION_NOTE,
    }
    if weights is not None:
        ids = data["district_id"].tolist()
        sub = weights.subset(ids)
        m = global_morans_i(fit.resid, sub.row_standardised(), permutations=499)
        result["residual_morans_i"] = {
            "I": m.I, "z": m.z_normal, "p_permutation": m.p_permutation,
            "interpretation": ("Residuals are spatially autocorrelated: OLS assumptions are violated and a spatial "
                               "regression model is recommended." if (m.p_permutation or 1) < 0.05 else
                               "No significant spatial autocorrelation in residuals."),
        }
    return result


def _fit_line(x_raw: np.ndarray, fit, log_x: bool, log_y: bool) -> list[dict]:
    xs = np.linspace(np.nanmin(x_raw), np.nanmax(x_raw), 40)
    xt = np.log1p(xs) if log_x else xs
    yt = fit.params[0] + fit.params[1] * xt
    ys = np.expm1(yt) if log_y else yt
    return [{"x": float(a), "y": float(b)} for a, b in zip(xs, ys)]
