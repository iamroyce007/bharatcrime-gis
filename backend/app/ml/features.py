"""Leakage-safe feature construction for a district × year panel.

Unit of analysis: district-year (aggregate). Target: recorded count in year t for the selected category.
Every temporal feature uses only information available at the end of year t−1:

    lag1_count, lag2_count           counts in t−1, t−2
    lag1_rate                         rate per 100k in t−1 (only if population exists)
    roll3_mean_rate                   mean rate over t−3..t−1
    lag1_growth                       % change t−2 → t−1
    spatial_lag1_rate                 mean lag1 rate of contiguous neighbours (t−1 information only)
    log_population, population_density
    context variables                 static district covariates (e.g. road density)
    year_index                        linear time index

No individual-level information exists in, or can be derived from, these features.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from app.gis.weights import SpatialWeights


def build_panel(records: pd.DataFrame, population: pd.DataFrame, area: pd.Series, context: pd.DataFrame | None,
                weights: SpatialWeights | None) -> tuple[pd.DataFrame, list[str]]:
    """records: [district_id, year, count] (already filtered to one category or total)."""
    counts = records.groupby(["district_id", "year"], as_index=False)["count"].sum()
    districts = counts["district_id"].unique()
    years = np.arange(counts["year"].min(), counts["year"].max() + 1)
    grid = pd.MultiIndex.from_product([districts, years], names=["district_id", "year"]).to_frame(index=False)
    panel = grid.merge(counts, on=["district_id", "year"], how="left")  # missing years stay NaN (not zero)

    has_pop = population is not None and not population.empty
    if has_pop:
        pop = population.dropna(subset=["year"]).astype({"year": int})
        panel = panel.merge(pop[["district_id", "year", "population"]], on=["district_id", "year"], how="left")
        panel["rate"] = panel["count"] / panel["population"] * 1e5
    else:
        panel["population"] = np.nan
        panel["rate"] = np.nan

    panel = panel.sort_values(["district_id", "year"]).reset_index(drop=True)
    g = panel.groupby("district_id", sort=False)
    panel["lag1_count"] = g["count"].shift(1)
    panel["lag2_count"] = g["count"].shift(2)
    panel["lag1_growth"] = (panel["lag1_count"] - panel["lag2_count"]) / panel["lag2_count"].replace(0, np.nan) * 100
    features = ["lag1_count", "lag2_count", "lag1_growth"]
    if has_pop:
        panel["lag1_rate"] = g["rate"].shift(1)
        panel["roll3_mean_rate"] = g["rate"].transform(lambda s: s.shift(1).rolling(3, min_periods=2).mean())
        panel["log_population"] = np.log(panel["population"])
        panel["population_density"] = panel["population"] / panel["district_id"].map(area)
        features += ["lag1_rate", "roll3_mean_rate", "log_population", "population_density"]
        if weights is not None:
            panel["spatial_lag1_rate"] = _spatial_lag(panel, "lag1_rate", weights)
            features.append("spatial_lag1_rate")
    if context is not None and not context.empty:
        ctx_cols = [c for c in context.columns if c != "district_id"]
        panel = panel.merge(context, on="district_id", how="left")
        features += ctx_cols
    panel["year_index"] = panel["year"] - panel["year"].min()
    features.append("year_index")
    return panel, features


def _spatial_lag(panel: pd.DataFrame, col: str, weights: SpatialWeights) -> pd.Series:
    W = weights.row_standardised()
    index = {d: i for i, d in enumerate(weights.ids)}
    out = pd.Series(np.nan, index=panel.index)
    for year, grp in panel.groupby("year"):
        vec = np.full(weights.n, np.nan)
        rows = [index[d] for d in grp["district_id"] if d in index]
        vals = grp.loc[grp["district_id"].isin(index), col].to_numpy(float)
        vec[rows] = vals
        valid = ~np.isnan(vec)
        filled = np.where(valid, vec, 0.0)
        num = W @ filled
        den = W @ valid.astype(float)
        with np.errstate(divide="ignore", invalid="ignore"):
            lag = np.where(den > 0, num / den, np.nan)
        out.loc[grp.index[grp["district_id"].isin(index)]] = lag[rows]
    return out
