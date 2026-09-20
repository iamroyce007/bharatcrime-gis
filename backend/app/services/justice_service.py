"""API-facing analytics for criminal-justice outcome rates (arrest, charge-sheeting, conviction, pendency)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from app.analytics.metrics import class_breaks, safe_records
from app.core.cache import ttl_cached
from app.services import analytics, justice, population, reference
from app.services.analytics import AnalysisUnavailable
from app.services.store import get_store

ETHICS_NOTE = ("Arrest, charge-sheeting and conviction figures describe the workload and outcomes of police and courts for "
               "aggregate units. They say nothing about the guilt of any individual or community, and differences between "
               "States/UTs reflect legal procedure, investigative capacity, court pendency and recording practice.")


def justice_datasets() -> list[dict]:
    store = get_store()
    return [d for d in store.datasets() if store.has_justice(d["dataset_id"])]


def resolve_justice_dataset(dataset: str | None) -> str:
    ds = justice_datasets()
    if dataset:
        if not any(d["dataset_id"] == dataset for d in ds):
            raise AnalysisUnavailable(f"Dataset '{dataset}' has no criminal-justice outcome tables.")
        return dataset
    if not ds:
        raise AnalysisUnavailable("No criminal-justice outcome tables have been imported yet. "
                                  "Run scripts/ingestion/fetch_ncrb_datagovin.py and scripts/ingestion/import_ncrb_justice.py.")
    order = {"official": 0, "uploaded": 1, "demo": 2}
    return sorted(ds, key=lambda d: (order.get(d["kind"], 3), d["dataset_id"]))[0]["dataset_id"]


def _records(dataset_id: str) -> pd.DataFrame:
    return get_store().justice_outcomes(dataset_id)


def _population_source(dataset_id: str) -> str:
    """Where the rate denominator comes from: the dataset's own table, or the official reference layer."""
    pop = get_store().population(dataset_id)
    if pop is not None and not pop.empty:
        return "dataset"
    return "reference" if population.available() else "none"


def _population(dataset_id: str, level: str) -> pd.Series | None:
    """Population by (id, year); states need every mapped district when it comes from the dataset."""
    store = get_store()
    pop = store.population(dataset_id)
    if pop is None or pop.empty:
        # NCRB's own State/UT tables carry no population, so fall back to the official projections
        # NCRB itself uses as a denominator. Never silently mixed: the response says which was used.
        return population.denominator(level) if population.available() else None
    if level == "district":
        return pop.dropna(subset=["year"]).astype({"year": int}).set_index(["district_id", "year"])["population"].rename_axis(["id", "year"])
    panel = analytics.district_year_panel(dataset_id)
    by_state = panel.groupby(["state_code", "year"])["population"].agg(lambda s: s.sum() if s.notna().all() else np.nan)
    if level == "national":
        nat = by_state.groupby(level="year").agg(lambda s: s.sum() if s.notna().all() else np.nan)
        return pd.concat({"IN": nat}, names=["id"])
    return by_state.rename_axis(["id", "year"])


def _names(level: str) -> dict[str, str]:
    if level == "district":
        return analytics.district_lookup()["name"].to_dict()
    return {**analytics.state_lookup()["name"].to_dict(), "IN": "India (States/UTs reported)"}


@ttl_cached(maxsize=32)
def catalog(dataset_id: str) -> dict:
    recs = _records(dataset_id)
    meta = get_store().dataset(dataset_id)
    pop_source = _population_source(dataset_id)
    labels = justice.measure_labels()
    cat_labels = {c["id"]: c["label"] for c in reference.category_taxonomy()["categories"]}
    categories = sorted(recs["category_id"].unique().tolist()) if len(recs) else []
    report = get_store().quality_report(dataset_id).get("justice_import", [])
    return {
        "dataset": analytics.dataset_envelope(dataset_id),
        "years": sorted(recs["year"].unique().astype(int).tolist()) if len(recs) else [],
        "levels": ["state"] + (["district"] if recs["district_id"].notna().any() else []),
        "categories": [{"id": c, "label": "All IPC crimes" if c == justice.TOTAL else cat_labels.get(c, c)} for c in categories],
        "measures": [{"id": m, "label": labels.get(m, m)} for m in sorted(recs["measure"].unique())] if len(recs) else [],
        "rates": [{**{k: spec[k] for k in ("id", "label", "unit", "stage", "definition", "caveat")},
                   **justice.rate_availability(recs, pop_source != "none")[spec["id"]]} for spec in justice.rate_specs().values()],
        "sources": [{k: r.get(k) for k in ("source", "stage", "years", "records_accepted", "rate_validation", "warnings")} for r in report],
        "provenance": {k: meta.get(k) for k in ("provider", "source_url", "license", "imported_at", "kind", "notice")},
        "population_source": pop_source,
        "population_note": None if pop_source != "reference" else population.DENOMINATOR_NOTE["state"],
        "ethics_note": ETHICS_NOTE,
    }


def _check_rate(dataset_id: str, rate: str) -> dict:
    if rate not in justice.rate_specs():
        raise AnalysisUnavailable(f"Unknown rate '{rate}'.")
    avail = next(r for r in catalog(dataset_id)["rates"] if r["id"] == rate)
    if not avail["available"]:
        raise AnalysisUnavailable(avail["reason"])
    return justice.rate_specs()[rate]


def _published(recs: pd.DataFrame, spec: dict, category: str | None, level: str) -> pd.Series | None:
    pub = spec.get("published")
    if not pub or level == "district":
        return None
    rows = recs[(recs["measure"] == pub) & (recs["category_id"] == (category or justice.TOTAL)) & (recs["match_method"] == "state_level")]
    if rows.empty:
        return None
    return rows.groupby(["state_code", "year"])["value"].first().rename_axis(["id", "year"])


@ttl_cached(maxsize=256)
def rates(dataset_id: str, rate: str, year: int | None, category: str | None, level: str = "state") -> dict:
    spec = _check_rate(dataset_id, rate)
    recs = _records(dataset_id)
    wide = justice.aggregate_measures(recs, level, category)
    if wide.empty:
        raise AnalysisUnavailable("No records for this crime head at this level.")
    full = justice.compute_rate(wide, rate, _population(dataset_id, level))
    years = sorted({int(y) for y in full.index.get_level_values("year")[full["value"].notna()]})
    if not years:
        raise AnalysisUnavailable("No year has all components of this rate.")
    year = year or years[-1]
    if year not in years:
        raise AnalysisUnavailable(f"{spec['label']} is not available for {year} (available: {', '.join(map(str, years))}).")
    result = full[full.index.get_level_values("year") == year]
    national = justice.compute_rate(justice.aggregate_measures(recs, "national", category), rate, _population(dataset_id, "national"))
    national = national[national.index.get_level_values("year") == year]
    published = _published(recs, spec, category, level)
    names = _names(level)
    rows = []
    for (uid, yr), r in result.iterrows():
        if pd.isna(r["numerator"]) and pd.isna(r["denominator"]):
            continue  # this unit did not report this stage in this year
        pub = published.get((uid, yr)) if published is not None else None
        rows.append({"id": uid, "name": names.get(uid, uid), "value": None if pd.isna(r["value"]) else round(float(r["value"]), 3),
                     "numerator": None if pd.isna(r["numerator"]) else float(r["numerator"]),
                     "denominator": None if pd.isna(r["denominator"]) else float(r["denominator"]),
                     "published": None if pub is None or pd.isna(pub) else float(pub)})
    rows.sort(key=lambda x: (x["value"] is None, -(x["value"] or 0)))
    missing = sum(1 for r in rows if r["value"] is None)
    warnings = [f"{missing} {level}s lack a component of this rate and are shown as 'no data'."] if missing else []
    pop_source = _population_source(dataset_id)
    if "@population" in str(spec.get("denominator")) and pop_source == "reference":
        warnings.append("Denominator: " + population.DENOMINATOR_NOTE[level])
    nat = national.iloc[0] if len(national) else None
    return {
        "rate": {k: spec[k] for k in ("id", "label", "unit", "definition", "caveat")},
        "year": year, "level": level, "category": category or justice.TOTAL,
        "years_available": years, "values": rows, "breaks": class_breaks([r["value"] for r in rows if r["value"] is not None], 5),
        "national": None if nat is None or pd.isna(nat["value"]) else {"value": round(float(nat["value"]), 3), "numerator": float(nat["numerator"]), "denominator": float(nat["denominator"])},
        "warnings": warnings, "ethics_note": ETHICS_NOTE,
        "aggregation": "Ratio of summed components (Σ numerator ÷ Σ denominator); published NCRB rates shown for comparison only.",
    }


@ttl_cached(maxsize=256)
def trends(dataset_id: str, rate: str, ids: tuple, category: str | None, level: str = "state") -> dict:
    spec = _check_rate(dataset_id, rate)
    recs = _records(dataset_id)
    names = _names(level)
    series = []
    nat = justice.compute_rate(justice.aggregate_measures(recs, "national", category), rate, _population(dataset_id, "national"))
    wide = justice.aggregate_measures(recs, level, category) if ids else pd.DataFrame()
    per_unit = justice.compute_rate(wide, rate, _population(dataset_id, level)) if len(wide) else pd.DataFrame()
    for uid, frame in [("IN", nat)] + [(i, per_unit[per_unit.index.get_level_values("id") == i] if len(per_unit) else pd.DataFrame()) for i in ids]:
        pts = [{"year": int(yr), "value": None if pd.isna(r["value"]) else round(float(r["value"]), 3),
                "numerator": None if pd.isna(r["numerator"]) else float(r["numerator"]),
                "denominator": None if pd.isna(r["denominator"]) else float(r["denominator"])}
               for (_, yr), r in frame.sort_index().iterrows() if not (pd.isna(r["numerator"]) and pd.isna(r["denominator"]))]
        series.append({"id": uid, "name": names.get(uid, uid), "points": pts})
    return {"rate": {k: spec[k] for k in ("id", "label", "unit", "definition", "caveat")}, "category": category or justice.TOTAL,
            "level": level, "series": series}


def export_rows(dataset_id: str, year: int | None, category: str | None, level: str) -> pd.DataFrame:
    out = []
    for rid, avail in {r["id"]: r for r in catalog(dataset_id)["rates"]}.items():
        if not avail["available"]:
            continue
        try:
            res = rates(dataset_id, rid, year, category, level)
        except AnalysisUnavailable:
            continue  # this rate has no data for the requested year
        out += [{"rate": rid, "year": res["year"], **v} for v in res["values"]]
    if not out:
        raise AnalysisUnavailable("No justice-outcome rate has data for this selection.")
    return pd.DataFrame(safe_records(pd.DataFrame(out)))
