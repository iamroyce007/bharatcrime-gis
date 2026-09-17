"""Analytics orchestration: turns store frames into API-ready results.

All functions are dataset-scoped and cached (TTL) because the underlying data are immutable per dataset.
"""
from __future__ import annotations

import logging
from functools import lru_cache

import numpy as np
import pandas as pd

from app.analytics import clustering, kde, relationships, similarity, spatial_stats, temporal
from app.analytics.metrics import METRICS, attach_population, class_breaks, pct_change, rate_per_100k, safe_records
from app.core.cache import ttl_cached
from app.gis.weights import SpatialWeights, queen_weights
from app.services import reference
from app.services.store import get_store

log = logging.getLogger(__name__)

INDIA_BBOX = (68.0, 6.0, 98.0, 37.5)


class AnalysisUnavailable(ValueError):
    """Raised when data do not support the requested analysis (e.g. rates without population)."""


# ----------------------------------------------------------------------------------------------
# lookups
# ----------------------------------------------------------------------------------------------
def _cats(category: str | None) -> list[str] | None:
    if not category or category == "all":
        return None
    return [c for c in category.split(",") if c]


@lru_cache(maxsize=4)
def _district_weights(_backend: str) -> SpatialWeights:
    return queen_weights(get_store().districts_gdf())


def district_weights() -> SpatialWeights:
    return _district_weights(get_store().backend)


def district_lookup() -> pd.DataFrame:
    d = get_store().districts_gdf()
    return pd.DataFrame(d.drop(columns="geometry")).set_index("id")


def state_lookup() -> pd.DataFrame:
    s = get_store().states_gdf()
    return pd.DataFrame(s.drop(columns="geometry")).set_index("id")


def category_labels() -> dict[str, str]:
    return {c["id"]: c["label"] for c in reference.category_taxonomy()["categories"]}


def dataset_envelope(dataset_id: str) -> dict:
    m = get_store().dataset(dataset_id)
    return {"id": m["dataset_id"], "name": m["name"], "kind": m["kind"], "notice": m.get("notice")}


# ----------------------------------------------------------------------------------------------
# core panels
# ----------------------------------------------------------------------------------------------
@ttl_cached(maxsize=128)
def district_year_panel(dataset_id: str, category: str | None = None, years: tuple | None = None) -> pd.DataFrame:
    """[district_id, state_code, year, count, population, rate, area_km2, density] for mapped districts."""
    store = get_store()
    rec = store.records(dataset_id, years=years, categories=_cats(category))
    rec = rec[rec["district_id"].notna()]
    panel = rec.groupby(["district_id", "state_code", "year"], as_index=False)["count"].sum()
    panel["year"] = panel["year"].astype(int)
    panel = attach_population(panel, store.population(dataset_id))
    panel["rate"] = rate_per_100k(panel["count"], panel["population"])
    area = district_lookup()["area_km2"]
    panel["area_km2"] = panel["district_id"].map(area)
    panel["density"] = panel["count"] / panel["area_km2"] * 1000
    return panel


@ttl_cached(maxsize=128)
def state_year_panel(dataset_id: str, category: str | None = None) -> pd.DataFrame:
    """State totals include non-territorial police units (GRP etc.). Rates only when every mapped district has population."""
    store = get_store()
    rec = store.records(dataset_id, categories=_cats(category))
    counts = rec.groupby(["state_code", "year"], as_index=False)["count"].sum()
    dp = district_year_panel(dataset_id, category)
    pop = dp.groupby(["state_code", "year"]).agg(population=("population", "sum"),
                                                 missing_pop=("population", lambda s: int(s.isna().sum()))).reset_index()
    out = counts.merge(pop, on=["state_code", "year"], how="left")
    out.loc[(out["missing_pop"].fillna(1) > 0) | (out["population"] <= 0), "population"] = np.nan
    out["rate"] = rate_per_100k(out["count"], out["population"])
    out["area_km2"] = out["state_code"].map(state_lookup()["area_km2"])
    out["density"] = out["count"] / out["area_km2"] * 1000
    out["year"] = out["year"].astype(int)
    return out


def population_available(dataset_id: str) -> bool:
    pop = get_store().population(dataset_id)
    return pop is not None and not pop.empty


def dataset_years(dataset_id: str) -> list[int]:
    return sorted(district_year_panel(dataset_id)["year"].unique().tolist())


# ----------------------------------------------------------------------------------------------
# summary / choropleth / explorer
# ----------------------------------------------------------------------------------------------
@ttl_cached()
def summary(dataset_id: str) -> dict:
    store = get_store()
    rec = store.records(dataset_id)
    years = sorted(rec["year"].unique().astype(int).tolist())
    national = rec.groupby("year")["count"].sum()
    latest = years[-1] if years else None
    by_cat = rec[rec["year"] == latest].groupby("category_id")["count"].sum().sort_values(ascending=False) if latest else pd.Series()
    labels = category_labels()
    return {
        "total_reported_cases": int(rec["count"].sum()),
        "latest_year": latest,
        "latest_year_cases": int(national.get(latest, 0)) if latest else 0,
        "states_covered": int(rec["state_code"].nunique()),
        "districts_covered": int(rec["district_id"].dropna().nunique()),
        "crime_categories": int(rec["category_id"].nunique()),
        "years_available": years,
        "population_available": population_available(dataset_id),
        "has_points": store.has_points(dataset_id),
        "has_monthly": store.has_monthly(dataset_id),
        "national_series": [{"year": int(y), "count": int(v)} for y, v in national.items()],
        "latest_year_by_category": [{"category_id": c, "label": labels.get(c, c), "count": int(v)} for c, v in by_cat.items()],
    }


def _metric_values(panel: pd.DataFrame, prev: pd.DataFrame | None, metric: str, total_panel: pd.DataFrame | None, key: str) -> pd.Series:
    if metric == "count":
        return panel.set_index(key)["count"].astype(float)
    if metric == "rate":
        return panel.set_index(key)["rate"]
    if metric == "density":
        return panel.set_index(key)["density"]
    if metric == "yoy":
        cur = panel.set_index(key)["count"]
        before = prev.set_index(key)["count"].reindex(cur.index) if prev is not None else pd.Series(np.nan, index=cur.index)
        return pd.Series(pct_change(cur.values, before.values), index=cur.index)
    if metric == "share":
        cur = panel.set_index(key)["count"]
        tot = total_panel.set_index(key)["count"].reindex(cur.index)
        return cur / tot * 100
    raise AnalysisUnavailable(f"Unknown metric {metric}")


@ttl_cached(maxsize=256)
def choropleth(dataset_id: str, year: int, category: str | None, metric: str, level: str = "district",
               state_code: str | None = None, breaks_method: str = "quantile") -> dict:
    warnings: list[str] = []
    if metric not in METRICS:
        raise AnalysisUnavailable(f"Unknown metric '{metric}'")
    if METRICS[metric]["requires_population"] and not population_available(dataset_id):
        raise AnalysisUnavailable("⚠ Population denominator unavailable. Rate calculation disabled.")
    if metric == "share" and not _cats(category):
        warnings.append("Crime-category share needs a specific category; 'All categories' is 100% everywhere.")
    if level == "state":
        full = state_year_panel(dataset_id, category)
        total = state_year_panel(dataset_id, None) if metric == "share" else None
        key = "state_code"
    else:
        full = district_year_panel(dataset_id, category)
        total = district_year_panel(dataset_id, None) if metric == "share" else None
        key = "district_id"
        if state_code:
            full = full[full["state_code"] == state_code]
            total = total[total["state_code"] == state_code] if total is not None else None
    panel = full[full["year"] == year]
    if panel.empty:
        raise AnalysisUnavailable(f"No records for {year}.")
    prev = full[full["year"] == year - 1]
    if metric == "yoy" and prev.empty:
        warnings.append(f"No {year - 1} data: year-over-year change unavailable for {year}.")
    values = _metric_values(panel, prev if not prev.empty else None, metric, total[total["year"] == year] if total is not None else None, key)
    missing = int(values.isna().sum())
    if metric == "rate" and missing:
        warnings.append(f"⚠ Population denominator missing for {missing} {level}s — shown as 'no data', not zero.")
    names = (district_lookup() if level == "district" else state_lookup())["name"]
    p = panel.set_index(key)
    rows = [{"id": i, "name": names.get(i, i), "value": None if pd.isna(v) else round(float(v), 4),
             "count": int(p.loc[i, "count"]), "rate": None if pd.isna(p.loc[i, "rate"]) else round(float(p.loc[i, "rate"]), 3),
             "population": None if pd.isna(p.loc[i, "population"]) else float(p.loc[i, "population"])}
            for i, v in values.items()]
    return {
        "level": level, "year": year, "category": category or "all", "metric": metric, "metric_info": METRICS[metric],
        "values": rows, "breaks": class_breaks(values.dropna().values, 6, breaks_method),
        "diverging": metric == "yoy", "warnings": warnings,
        "national_rate": _national_rate(full, year) if metric in {"rate", "count"} else None,
    }


def _national_rate(panel: pd.DataFrame, year: int) -> float | None:
    p = panel[(panel["year"] == year) & panel["population"].notna()]
    if p.empty:
        return None
    return round(float(p["count"].sum() / p["population"].sum() * 1e5), 3)


@ttl_cached(maxsize=256)
def trends(dataset_id: str, level: str, ids: tuple, categories: tuple, year_from: int | None, year_to: int | None,
           metric: str = "count") -> dict:
    if metric == "rate" and not population_available(dataset_id):
        raise AnalysisUnavailable("⚠ Population denominator unavailable. Rate calculation disabled.")
    labels = category_labels()
    series = []
    cat_list = list(categories) or [None]
    id_list = list(ids) or ["IN"]
    names = {**state_lookup()["name"].to_dict(), **district_lookup()["name"].to_dict(), "IN": "India (all covered units)"}
    for cat in cat_list:
        for gid in id_list:
            if gid == "IN":
                panel = state_year_panel(dataset_id, cat)
                df = panel.groupby("year").agg(count=("count", "sum"), population=("population", lambda s: s.sum(min_count=len(s)))).reset_index()
                df["rate"] = rate_per_100k(df["count"], df["population"])
            elif level == "state":
                panel = state_year_panel(dataset_id, cat)
                df = panel[panel["state_code"] == gid]
            else:
                panel = district_year_panel(dataset_id, cat)
                df = panel[panel["district_id"] == gid]
            if year_from:
                df = df[df["year"] >= year_from]
            if year_to:
                df = df[df["year"] <= year_to]
            df = df.sort_values("year")
            vals = df[metric] if metric in df else df["count"]
            points = [{"year": int(y), "value": None if pd.isna(v) else round(float(v), 3), "count": int(c)}
                      for y, v, c in zip(df["year"], vals, df["count"])]
            first, last = (points[0], points[-1]) if points else (None, None)
            change = None
            if first and last and first["value"] and last["value"] is not None:
                change = round((last["value"] - first["value"]) / first["value"] * 100, 2)
            series.append({
                "key": f"{gid}:{cat or 'all'}", "id": gid, "name": names.get(gid, gid), "category": cat or "all",
                "category_label": labels.get(cat, "All categories") if cat else "All categories",
                "points": points, "pct_change_first_last": change,
                "trend": temporal.trend_test(df["year"], vals),
            })
    return {"metric": metric, "metric_info": METRICS.get(metric), "series": series}


@ttl_cached(maxsize=256)
def distribution(dataset_id: str, year_from: int, year_to: int, level: str | None, gid: str | None) -> dict:
    store = get_store()
    years = list(range(year_from, year_to + 1))
    kwargs = {}
    if level == "state" and gid:
        kwargs["state_codes"] = [gid]
    elif level == "district" and gid:
        kwargs["district_ids"] = [gid]
    rec = store.records(dataset_id, years=years, **kwargs)
    if rec.empty:
        raise AnalysisUnavailable("No records for this selection.")
    by_cat = rec.groupby("category_id")["count"].sum().sort_values(ascending=False)
    total = by_cat.sum()
    pop = None
    if population_available(dataset_id) and level in {"district", "state", None}:
        dp = district_year_panel(dataset_id, None)
        dp = dp[dp["year"].isin(years)]
        if level == "district" and gid:
            dp = dp[dp["district_id"] == gid]
        elif level == "state" and gid:
            dp = dp[dp["state_code"] == gid]
        if not dp.empty and not dp["population"].isna().any():
            pop = float(dp.groupby("year")["population"].sum().mean())
    labels = category_labels()
    groups = {c["id"]: c["group"] for c in reference.category_taxonomy()["categories"]}
    return {
        "years": [year_from, year_to], "level": level or "national", "id": gid, "total": int(total),
        "mean_population": pop,
        "categories": [{"category_id": c, "label": labels.get(c, c), "group": groups.get(c), "count": int(v),
                        "share": round(float(v / total * 100), 3),
                        "rate_per_100k_per_year": round(float(v / len(years) / pop * 1e5), 3) if pop else None}
                       for c, v in by_cat.items()],
    }


def ranking(dataset_id: str, year: int, category: str | None, level: str, state_code: str | None, sort: str,
            order: str, page: int, page_size: int, q: str | None = None) -> dict:
    panel = (state_year_panel if level == "state" else district_year_panel)(dataset_id, category)
    key = "state_code" if level == "state" else "district_id"
    cur = panel[panel["year"] == year].copy()
    if level == "district" and state_code:
        cur = cur[cur["state_code"] == state_code]
    prev = panel[panel["year"] == year - 1].set_index(key)["count"]
    cur["yoy"] = pct_change(cur["count"].values, cur[key].map(prev).values)
    total = (state_year_panel if level == "state" else district_year_panel)(dataset_id, None)
    tot = total[total["year"] == year].set_index(key)["count"]
    cur["share"] = cur["count"] / cur[key].map(tot) * 100 if _cats(category) else np.nan
    names = (state_lookup() if level == "state" else district_lookup())["name"]
    cur["name"] = cur[key].map(names)
    cur["state_name"] = cur["state_code"].map(state_lookup()["name"])
    if q:
        cur = cur[cur["name"].str.contains(q, case=False, na=False)]
    if sort not in {"count", "rate", "yoy", "share", "density", "name", "population"}:
        sort = "count"
    cur = cur.sort_values(sort, ascending=(order == "asc"), na_position="last")
    n = len(cur)
    page_df = cur.iloc[(page - 1) * page_size: page * page_size]
    cols = [key, "name", "state_code", "state_name", "year", "count", "population", "rate", "yoy", "share", "density"]
    rows = safe_records(page_df[cols].rename(columns={key: "id"}).round(3))
    return {"total": n, "page": page, "page_size": page_size, "rows": rows,
            "note": "Descriptive, sortable table only. Positions do not constitute an overall assessment of any area."}


# ----------------------------------------------------------------------------------------------
# temporal
# ----------------------------------------------------------------------------------------------
@ttl_cached()
def monthly_analysis(dataset_id: str, state_code: str | None, category: str | None) -> dict:
    store = get_store()
    if not store.has_monthly(dataset_id):
        return {"status": "insufficient_data", "message": "This dataset has no monthly resolution (NCRB tables are annual)."}
    m = store.monthly(dataset_id)
    if state_code:
        m = m[m["state_code"] == state_code]
    cats = _cats(category)
    if cats:
        m = m[m["category_id"].isin(cats)]
    return temporal.seasonal_profile(m)


@ttl_cached()
def weekday_analysis(dataset_id: str, category: str | None, district_id: str | None, years: tuple | None) -> dict:
    store = get_store()
    if not store.has_points(dataset_id):
        return {"status": "insufficient_data", "message": "Day-of-week analysis requires dated point-level records, which this dataset lacks."}
    pts = store.points(dataset_id, categories=_cats(category), district_ids=[district_id] if district_id else None, years=years)
    return temporal.weekday_profile(pts)


# ----------------------------------------------------------------------------------------------
# spatial statistics
# ----------------------------------------------------------------------------------------------
def _metric_vector(dataset_id: str, year: int, category: str | None, metric: str) -> pd.Series:
    if metric == "rate" and not population_available(dataset_id):
        raise AnalysisUnavailable("⚠ Population denominator unavailable. Rate calculation disabled.")
    if metric not in {"rate", "count", "density"}:
        raise AnalysisUnavailable("Spatial statistics support rate, count or density.")
    panel = district_year_panel(dataset_id, category)
    panel = panel[panel["year"] == year]
    if panel.empty:
        raise AnalysisUnavailable(f"No records for {year}.")
    return panel.set_index("district_id")[metric]


GI_TOOLTIP = ("Getis–Ord Gi* compares the sum of values in a district and its neighbours with the sum expected if values were "
              "randomly distributed. A large positive z-score marks a statistically significant cluster of high values; a large "
              "negative z-score marks a cluster of low values. It describes the spatial pattern of recorded values only — "
              "not the causes, and not any individual's risk.")


@ttl_cached(maxsize=128)
def hotspots_gistar(dataset_id: str, year: int, category: str | None, metric: str = "rate", fdr: bool = True) -> dict:
    values = _metric_vector(dataset_id, year, category, metric)
    W = district_weights()
    all_ids = W.ids
    valid = values.reindex(all_ids).dropna()
    sub = W.subset(valid.index.tolist())
    deg = np.asarray(sub.binary.sum(axis=1)).ravel()
    z, p = spatial_stats.getis_ord_gi_star(valid.to_numpy(float), sub.binary)
    z[deg == 0] = np.nan
    p[deg == 0] = np.nan
    q = spatial_stats.benjamini_hochberg(p)
    p_used = q if fdr else p
    res = pd.DataFrame({"district_id": valid.index, "value": valid.values, "z": z, "p": p, "q": q})
    res["classification"] = [spatial_stats.classify_gi(a, b) for a, b in zip(res["z"], p_used)]
    missing = [d for d in all_ids if d not in set(valid.index)]
    res = pd.concat([res, pd.DataFrame({"district_id": missing, "classification": "insufficient_data"})], ignore_index=True)
    names = district_lookup()["name"]
    res["name"] = res["district_id"].map(names)
    counts = res["classification"].value_counts().to_dict()
    moran = spatial_stats.global_morans_i(valid.to_numpy(float), sub.row_standardised(), permutations=999)
    return {
        "method": "Getis–Ord Gi*", "year": year, "category": category or "all", "metric": metric,
        "weights": {"type": W.method, "islands_connected": W.islands_connected},
        "multiple_testing": "Benjamini–Hochberg FDR" if fdr else "none (per-unit p-values)",
        "classes": spatial_stats.GI_CLASSES, "class_counts": counts,
        "results": safe_records(res.round(5)),
        "global_morans_i": vars(moran),
        "tooltip": GI_TOOLTIP,
        "notes": [f"{len(missing)} districts have insufficient data (no value or no population denominator)." if missing else None,
                  "Neighbourhood: shared boundary (queen contiguity); island districts linked to nearest mainland/island units."],
    }


@ttl_cached(maxsize=128)
def local_moran(dataset_id: str, year: int, category: str | None, metric: str = "rate", permutations: int = 999, alpha: float = 0.05) -> dict:
    values = _metric_vector(dataset_id, year, category, metric)
    W = district_weights()
    valid = values.reindex(W.ids).dropna()
    sub = W.subset(valid.index.tolist())
    Is, p_sim, quad = spatial_stats.local_morans_i(valid.to_numpy(float), sub.row_standardised(), permutations)
    label = np.where(p_sim <= alpha, quad, "not_significant")
    label = np.where(np.isnan(p_sim), "insufficient_data", label)
    res = pd.DataFrame({"district_id": valid.index, "value": valid.values, "local_i": Is, "p_sim": p_sim, "quadrant": quad, "classification": label})
    missing = [d for d in W.ids if d not in set(valid.index)]
    res = pd.concat([res, pd.DataFrame({"district_id": missing, "classification": "insufficient_data"})], ignore_index=True)
    return {
        "method": "Local Moran's I (LISA)", "year": year, "metric": metric, "alpha": alpha, "permutations": permutations,
        "classes": {"HH": "High values surrounded by high values", "LL": "Low values surrounded by low values",
                    "HL": "High value surrounded by low values (spatial outlier)", "LH": "Low value surrounded by high values (spatial outlier)",
                    "not_significant": "Not statistically significant", "insufficient_data": "Insufficient data"},
        "class_counts": res["classification"].value_counts().to_dict(),
        "results": safe_records(res.round(5)),
    }


@ttl_cached(maxsize=64)
def morans_i_series(dataset_id: str, category: str | None, metric: str = "rate") -> dict:
    out = []
    W = district_weights()
    for year in dataset_years(dataset_id):
        try:
            values = _metric_vector(dataset_id, year, category, metric).reindex(W.ids).dropna()
        except AnalysisUnavailable:
            continue
        sub = W.subset(values.index.tolist())
        m = spatial_stats.global_morans_i(values.to_numpy(float), sub.row_standardised(), permutations=499)
        out.append({"year": year, **{k: (None if isinstance(v, float) and np.isnan(v) else v) for k, v in vars(m).items()}})
    return {"metric": metric, "category": category or "all", "series": out,
            "interpretation": "I > E[I] indicates similar values cluster geographically; I < E[I] indicates dispersion."}


@ttl_cached(maxsize=64)
def kde_surface(dataset_id: str, years: tuple | None, category: str | None, bbox: tuple | None,
                bandwidth_m: float | None, district_id: str | None = None) -> dict:
    store = get_store()
    if not store.has_points(dataset_id):
        return {"status": "insufficient_data", "features": [], "type": "FeatureCollection",
                "message": "KDE requires point-level records. This dataset contains only aggregate district tables."}
    pts = store.points(dataset_id, bbox=bbox, years=years, categories=_cats(category), district_ids=[district_id] if district_id else None)
    if len(pts) > 60000:
        pts = pts.sample(60000, random_state=0)
    return kde.kde_grid(pts, bandwidth_m=bandwidth_m)


@ttl_cached(maxsize=16)
def point_coverage(dataset_id: str) -> dict:
    store = get_store()
    if not store.has_points(dataset_id):
        return {"available": False, "districts": []}
    pts = store.points(dataset_id)
    g = pts.groupby("district_id").agg(n=("lon", "size"), minx=("lon", "min"), miny=("lat", "min"), maxx=("lon", "max"), maxy=("lat", "max"))
    names = district_lookup()["name"]
    return {"available": True, "total": int(len(pts)),
            "years": sorted(pts["date"].dt.year.unique().astype(int).tolist()),
            "districts": [{"district_id": d, "name": names.get(d, d), "n": int(r.n), "bbox": [r.minx, r.miny, r.maxx, r.maxy]} for d, r in g.iterrows()]}


# ----------------------------------------------------------------------------------------------
# clustering & similarity
# ----------------------------------------------------------------------------------------------
def _feature_table(dataset_id: str, year: int, include_context: bool, categories: list[str] | None) -> tuple[pd.DataFrame, list[str]]:
    store = get_store()
    rec = store.records(dataset_id, years=[year], categories=categories)
    rec = rec[rec["district_id"].notna()]
    wide = rec.pivot_table(index="district_id", columns="category_id", values="count", aggfunc="sum")
    pop = district_year_panel(dataset_id)
    pop = pop[pop["year"] == year].set_index("district_id")
    log_cols = []
    if population_available(dataset_id):
        feats = wide.div(pop["population"].reindex(wide.index), axis=0) * 1e5
        feats.columns = [f"{c}_rate" for c in feats.columns]
        feats["population_density"] = pop["population"].reindex(wide.index) / pop["area_km2"].reindex(wide.index)
    else:
        feats = wide.div(wide.sum(axis=1), axis=0) * 100
        feats.columns = [f"{c}_share" for c in feats.columns]
    log_cols = [c for c in feats.columns if c.endswith("_rate")] + ["population_density"]
    if include_context:
        ctx = store.context_features(dataset_id)
        if ctx is not None and not ctx.empty:
            feats = feats.join(ctx.set_index("district_id"), how="left")
    return feats, log_cols


@ttl_cached(maxsize=64)
def district_clusters(dataset_id: str, year: int, method: str, k: int | None, eps: float | None, min_samples: int,
                      min_cluster_size: int, include_context: bool, category: str | None) -> dict:
    feats, log_cols = _feature_table(dataset_id, year, include_context, _cats(category))
    raw, X, excluded = clustering.prepare_features(feats, log_cols)
    if method == "kmeans":
        res = clustering.kmeans_clusters(raw, X, k)
    elif method == "dbscan":
        res = clustering.dbscan_clusters(raw, X, eps, min_samples)
    elif method == "hdbscan":
        res = clustering.hdbscan_clusters(raw, X, min_cluster_size)
    else:
        raise AnalysisUnavailable(f"Unknown clustering method {method}")
    if res.get("status") != "ok":
        return res
    labels = res.pop("labels")
    pca = clustering.pca_projection(X, list(raw.columns))
    names = district_lookup()["name"]
    res.update({
        "year": year, "features": list(raw.columns),
        "preprocessing": "log1p on rates and density, then z-standardisation (mean 0, SD 1) of every feature",
        "assignments": [{"district_id": d, "name": names.get(d, d), "label": int(l), "cluster": clustering.cluster_name(int(l)),
                         "pc1": round(float(c[0]), 4), "pc2": round(float(c[1]), 4)} for d, l, c in zip(raw.index, labels, pca["coords"])],
        "excluded_districts": excluded,
        "pca": {"explained_variance": pca["explained_variance"], "loadings": pca["loadings"]},
        "note": "Clusters group districts with similar statistical profiles. Names are neutral labels and carry no judgement.",
    })
    return res


@ttl_cached(maxsize=64)
def point_clusters(dataset_id: str, years: tuple | None, category: str | None, district_id: str | None, eps_m: float, min_samples: int) -> dict:
    store = get_store()
    if not store.has_points(dataset_id):
        return {"status": "insufficient_data", "message": "Geographic DBSCAN requires point-level records."}
    pts = store.points(dataset_id, years=years, categories=_cats(category), district_ids=[district_id] if district_id else None)
    if len(pts) > 40000:
        pts = pts.sample(40000, random_state=0)
    res = clustering.point_dbscan(pts, eps_m, min_samples)
    if res.get("status") == "ok":
        labels = res.pop("labels")
        sample = pts.assign(label=labels)
        sample = sample.sample(frac=1, random_state=0).groupby("label").head(400)
        res["points"] = [{"lon": float(a), "lat": float(b), "label": int(c)} for a, b, c in zip(sample.lon, sample.lat, sample.label)]
    return res


@ttl_cached(maxsize=64)
def _shares(dataset_id: str, year_from: int, year_to: int) -> pd.DataFrame:
    rec = get_store().records(dataset_id, years=list(range(year_from, year_to + 1)))
    return similarity.share_matrix(rec[rec["district_id"].notna()])


@ttl_cached(maxsize=256)
def district_profile(dataset_id: str, district_id: str, year: int | None = None) -> dict:
    lookup = district_lookup()
    if district_id not in lookup.index:
        raise KeyError(district_id)
    info = lookup.loc[district_id]
    panel = district_year_panel(dataset_id)
    years = sorted(panel["year"].unique().tolist())
    year = year or years[-1]
    mine = panel[panel["district_id"] == district_id].sort_values("year")
    cur = mine[mine["year"] == year]
    rec = get_store().records(dataset_id, years=[year], district_ids=[district_id])
    comp = rec.groupby("category_id")["count"].sum().sort_values(ascending=False)
    total = int(comp.sum())
    labels = category_labels()
    state_panel = state_year_panel(dataset_id)
    st = state_panel[(state_panel["state_code"] == info["state_code"]) & (state_panel["year"] == year)]
    nat = panel[panel["year"] == year]
    nat_rate = float(nat.dropna(subset=["population"])["count"].sum() / nat["population"].sum() * 1e5) if nat["population"].notna().any() else None
    # state and national composition for comparison (radar)
    st_rec = get_store().records(dataset_id, years=[year], state_codes=[info["state_code"]]).groupby("category_id")["count"].sum()
    nat_rec = get_store().records(dataset_id, years=[year]).groupby("category_id")["count"].sum()
    shares = _shares(dataset_id, year, year)
    W = district_weights()
    rate_now = None if cur.empty or pd.isna(cur["rate"].iloc[0]) else float(cur["rate"].iloc[0])
    return {
        "district_id": district_id, "name": info["name"], "state_code": info["state_code"], "state_name": info["state_name"],
        "area_km2": float(info["area_km2"]), "geography_version": info.get("geography_version"), "year": year,
        "population": None if cur.empty or pd.isna(cur["population"].iloc[0]) else float(cur["population"].iloc[0]),
        "reported_cases": total,
        "rate_per_100k": rate_now,
        "state_rate_per_100k": None if st.empty or pd.isna(st["rate"].iloc[0]) else float(st["rate"].iloc[0]),
        "national_rate_per_100k": nat_rate,
        "population_note": None if rate_now is not None else "⚠ Population denominator unavailable for this district-year. Rate not calculated.",
        "composition": [{"category_id": c, "label": labels.get(c, c), "count": int(v), "share": round(float(v / total * 100), 3) if total else None,
                         "state_share": round(float(st_rec.get(c, 0) / st_rec.sum() * 100), 3) if st_rec.sum() else None,
                         "national_share": round(float(nat_rec.get(c, 0) / nat_rec.sum() * 100), 3) if nat_rec.sum() else None}
                        for c, v in comp.items()],
        "history": safe_records(mine[["year", "count", "population", "rate"]].round(3)),
        "trend": temporal.trend_test(mine["year"], mine["count"]),
        "neighbours": [{"district_id": n, "name": lookup.loc[n, "name"]} for n in W.neighbours(district_id)] if district_id in W.ids else [],
        "similar_districts": [{**s, "name": lookup.loc[s["district_id"], "name"], "state_code": lookup.loc[s["district_id"], "state_code"]}
                              for s in similarity.most_similar(shares, district_id, 8)],
        "similarity_method": "cosine similarity of crime-category share vectors (Jensen–Shannon distance also shown)",
    }


def compare_districts(dataset_id: str, a: str, b: str, year: int | None) -> dict:
    pa, pb = district_profile(dataset_id, a, year), district_profile(dataset_id, b, year)
    shares = _shares(dataset_id, pa["year"], pa["year"])
    pair = similarity.pairwise(shares, a, b) if a in shares.index and b in shares.index else None
    return {"a": pa, "b": pb, "similarity": pair}


# ----------------------------------------------------------------------------------------------
# relationships
# ----------------------------------------------------------------------------------------------
def relationship_variables(dataset_id: str) -> list[dict]:
    out = []
    if population_available(dataset_id):
        out.append({"id": "population_density", "label": "Population density (per km²)", "source": "dataset population ÷ boundary area"})
    ctx = get_store().context_features(dataset_id)
    meta = get_store().dataset(dataset_id)
    if ctx is not None and not ctx.empty:
        for c in ctx.columns:
            if c != "district_id":
                out.append({"id": c, "label": c.replace("_", " ").capitalize(),
                            "source": ("synthetic (demo)" if meta["kind"] == "demo" else meta.get("provider"))})
    return out


@ttl_cached(maxsize=128)
def relationship(dataset_id: str, year: int, category: str | None, variable: str, response: str = "rate") -> dict:
    if response == "rate" and not population_available(dataset_id):
        raise AnalysisUnavailable("⚠ Population denominator unavailable. Rate calculation disabled.")
    panel = district_year_panel(dataset_id, category)
    panel = panel[panel["year"] == year].copy()
    if variable == "population_density":
        panel["population_density"] = panel["population"] / panel["area_km2"]
    else:
        ctx = get_store().context_features(dataset_id)
        if ctx is None or ctx.empty or variable not in ctx.columns:
            raise AnalysisUnavailable(f"Context variable '{variable}' is not available for this dataset.")
        panel = panel.merge(ctx[["district_id", variable]], on="district_id", how="left")
    res = relationships.analyse_relationship(panel, variable, response, district_weights())
    names = district_lookup()["name"]
    for s in res.get("scatter", []):
        s["name"] = names.get(s["district_id"], s["district_id"])
    res.update({"year": year, "category": category or "all", "variable": variable, "response": response})
    return res


# ----------------------------------------------------------------------------------------------
# data quality
# ----------------------------------------------------------------------------------------------
@ttl_cached(maxsize=16)
def data_quality(dataset_id: str) -> dict:
    store = get_store()
    report = store.quality_report(dataset_id)
    rec = store.records(dataset_id)
    lookup = district_lookup()
    pop = store.population(dataset_id)
    warnings = list(report.get("warnings", []))
    coverage = rec.groupby(["state_code", "year"])["count"].sum().reset_index()
    districts_with_records = set(rec["district_id"].dropna())
    districts_without_records = sorted(set(lookup.index) - districts_with_records)
    invalid_coords = None
    if store.has_points(dataset_id):
        pts = store.points(dataset_id)
        outside_india = ~(pts.lon.between(INDIA_BBOX[0], INDIA_BBOX[2]) & pts.lat.between(INDIA_BBOX[1], INDIA_BBOX[3]))
        invalid_coords = int(outside_india.sum() + pts[["lon", "lat"]].isna().any(axis=1).sum())
    pop_missing = report.get("districts_missing_population", [])
    if pop is None or pop.empty:
        warnings.append("⚠ Population denominator unavailable. Rate calculation disabled.")
    return {
        "dataset": dataset_envelope(dataset_id),
        "rows_imported": report.get("rows_imported"),
        "records_accepted": report.get("records_accepted", int(len(rec))),
        "detected_layout": report.get("detected_layout"),
        "missing_geographic_values": report.get("records_without_district_geometry"),
        "non_territorial_units": report.get("non_territorial_units", []),
        "missing_population_values": len(pop_missing),
        "districts_missing_population": [{"district_id": d, "name": lookup["name"].get(d, d)} for d in pop_missing],
        "duplicate_records": report.get("duplicate_records"),
        "invalid_year_rows": report.get("invalid_year_rows"),
        "missing_count_values": report.get("missing_count_values"),
        "invalid_count_values": report.get("invalid_count_values"),
        "invalid_coordinates": invalid_coords,
        "unknown_districts": report.get("unknown_districts", []),
        "unknown_states": report.get("unknown_states", []),
        "matches_for_review": report.get("matches_for_review", []),
        "district_match_methods": report.get("district_match_methods", {}),
        "unmapped_columns": report.get("unmapped_columns", []),
        "year_coverage": sorted(rec["year"].unique().astype(int).tolist()),
        "state_year_matrix": safe_records(coverage),
        "crime_categories": sorted(rec["category_id"].unique().tolist()),
        "boundary_districts_without_records": len(districts_without_records),
        "warnings": warnings,
        "errors": report.get("errors", []),
    }
