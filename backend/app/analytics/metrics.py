"""Descriptive metrics. Rates are only produced where a real population denominator exists."""
from __future__ import annotations

import numpy as np
import pandas as pd

METRICS = {
    "count": {"label": "Reported cases", "unit": "cases", "requires_population": False},
    "rate": {"label": "Cases per 100,000 population", "unit": "per 100k", "requires_population": True},
    "yoy": {"label": "Year-over-year change", "unit": "%", "requires_population": False},
    "share": {"label": "Crime-category share", "unit": "% of recorded cases", "requires_population": False},
    "density": {"label": "Spatial density", "unit": "cases per 1,000 km²", "requires_population": False},
}


def rate_per_100k(count, population):
    count = np.asarray(count, dtype=float)
    population = np.asarray(population, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where((population > 0) & np.isfinite(population), count / population * 1e5, np.nan)


def pct_change(current, previous):
    current = np.asarray(current, dtype=float)
    previous = np.asarray(previous, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(previous > 0, (current - previous) / previous * 100.0, np.nan)


def attach_population(df: pd.DataFrame, population: pd.DataFrame) -> pd.DataFrame:
    """Join population by (district_id, year). A table without years is treated as a static denominator.
    Missing denominators stay NaN — nothing is interpolated or imputed."""
    if population is None or population.empty:
        return df.assign(population=np.nan)
    pop = population.copy()
    if "year" not in pop.columns or pop["year"].isna().all():
        pop = pop.drop(columns=[c for c in ["year"] if c in pop.columns]).drop_duplicates("district_id")
        return df.merge(pop[["district_id", "population"]], on="district_id", how="left")
    pop["year"] = pop["year"].astype(int)
    return df.merge(pop[["district_id", "year", "population"]], on=["district_id", "year"], how="left")


def class_breaks(values, k: int = 6, method: str = "quantile") -> list[float]:
    v = np.asarray([x for x in values if x is not None and np.isfinite(x)], dtype=float)
    if len(v) == 0:
        return []
    if method == "equal":
        return np.linspace(v.min(), v.max(), k + 1).round(4).tolist()
    return np.unique(np.quantile(v, np.linspace(0, 1, k + 1))).round(4).tolist()


def safe_records(df: pd.DataFrame) -> list[dict]:
    """JSON-safe records (NaN/inf -> None)."""
    out = df.replace([np.inf, -np.inf], np.nan).astype(object)
    return out.where(pd.notna(out), None).to_dict("records")
