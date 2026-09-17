"""Temporal analysis: robust trend estimates, seasonality and day-of-week structure.

* Trend: Theil–Sen slope (median of pairwise slopes, robust to outliers) with Kendall's τ test,
  plus Mann–Kendall-style interpretation. Suitable for short annual series.
* Seasonality: STL decomposition (period 12) when ≥ 24 monthly observations exist; otherwise a
  simple monthly index (month mean / overall mean).
* Day of week: χ² goodness-of-fit test against a uniform distribution (point data only).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def trend_test(years, values) -> dict:
    x = np.asarray(years, dtype=float)
    y = np.asarray(values, dtype=float)
    ok = np.isfinite(x) & np.isfinite(y)
    x, y = x[ok], y[ok]
    if len(x) < 4:
        return {"status": "insufficient_data", "n": int(len(x)), "message": "At least 4 time points are needed for a trend test."}
    slope, intercept, lo, hi = stats.theilslopes(y, x, 0.95)
    tau, p = stats.kendalltau(x, y)
    mean = float(np.mean(y)) if np.mean(y) else np.nan
    direction = "no statistically significant monotonic trend"
    if p < 0.05:
        direction = "statistically significant increasing trend" if slope > 0 else "statistically significant decreasing trend"
    return {
        "status": "ok", "n": int(len(x)), "method": "Theil–Sen slope with Kendall's τ",
        "slope_per_year": float(slope), "slope_ci95": [float(lo), float(hi)],
        "slope_pct_of_mean": float(slope / mean * 100) if mean and np.isfinite(mean) else None,
        "kendall_tau": float(tau), "p_value": float(p), "interpretation": direction,
    }


def seasonal_profile(monthly: pd.DataFrame) -> dict:
    """monthly: columns [year, month, count] (already filtered and summed)."""
    if monthly.empty:
        return {"status": "insufficient_data", "message": "No monthly data in this dataset."}
    s = monthly.groupby(["year", "month"])["count"].sum().sort_index()
    idx = pd.PeriodIndex([pd.Period(year=int(y), month=int(m), freq="M") for y, m in s.index])
    series = pd.Series(s.values, index=idx.to_timestamp())
    series = series.asfreq("MS")
    by_month = series.groupby(series.index.month).mean()
    index = (by_month / series.mean()).reindex(range(1, 13))
    out: dict = {
        "status": "ok",
        "n_months": int(series.notna().sum()),
        "monthly_index": [{"month": MONTHS[m - 1], "index": None if pd.isna(v) else round(float(v), 4)} for m, v in index.items()],
        "series": [{"date": d.strftime("%Y-%m"), "count": None if pd.isna(v) else int(v)} for d, v in series.items()],
    }
    if series.notna().sum() >= 24 and not series.isna().any():
        from statsmodels.tsa.seasonal import STL

        res = STL(series.astype(float), period=12, robust=True).fit()
        var_resid = np.var(res.resid)
        strength = max(0.0, 1 - var_resid / np.var(res.seasonal + res.resid)) if np.var(res.seasonal + res.resid) > 0 else 0.0
        out["stl"] = {
            "method": "STL (Cleveland et al. 1990), period = 12, robust",
            "seasonal_strength": round(float(strength), 4),
            "components": [{"date": d.strftime("%Y-%m"), "trend": round(float(t), 2), "seasonal": round(float(se), 2), "resid": round(float(r), 2)}
                           for d, t, se, r in zip(series.index, res.trend, res.seasonal, res.resid)],
        }
        kw = stats.kruskal(*[g.values for _, g in (series - res.trend).groupby(series.index.month)])
        out["month_effect_test"] = {"method": "Kruskal–Wallis on detrended values by calendar month",
                                    "H": float(kw.statistic), "p_value": float(kw.pvalue)}
    else:
        out["stl"] = None
        out["note"] = "STL requires ≥ 24 consecutive months; showing a simple monthly index."
    return out


def weekday_profile(points: pd.DataFrame) -> dict:
    if points is None or points.empty:
        return {"status": "insufficient_data", "message": "Day-of-week analysis requires dated point-level records."}
    counts = points["date"].dt.dayofweek.value_counts().reindex(range(7), fill_value=0).sort_index()
    chi2, p = stats.chisquare(counts.values)
    return {
        "status": "ok", "n": int(counts.sum()),
        "counts": [{"day": WEEKDAYS[i], "count": int(v), "share": round(float(v / counts.sum() * 100), 2)} for i, v in counts.items()],
        "test": {"method": "χ² goodness-of-fit vs. uniform weekdays", "chi2": float(chi2), "p_value": float(p),
                 "interpretation": "weekday distribution differs from uniform" if p < 0.05 else "no evidence against a uniform weekday distribution"},
    }
