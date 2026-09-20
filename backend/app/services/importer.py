"""NCRB / data.gov.in crime-table importer.

Accepts either
  * WIDE tables (NCRB "district-wise IPC crimes" layout): STATE/UT, DISTRICT, YEAR, MURDER, THEFT, ..., TOTAL IPC CRIMES
  * LONG tables: state, district, year, category, count

and writes a self-describing dataset directory:

  <dataset_dir>/manifest.json          provenance: kind (official|uploaded|demo), provider, licence, notice
  <dataset_dir>/crime_records.csv.gz   state_code, district_id, unit_name, year, category_id, count, match_method
  <dataset_dir>/population.csv.gz      district_id, year, population            (optional)
  <dataset_dir>/context_features.csv.gz district_id, <feature columns>         (optional)
  <dataset_dir>/monthly_records.csv.gz state_code, year, month, category_id, count (optional)
  <dataset_dir>/points.csv.gz          lon, lat, date, category_id, district_id (optional, aggregate-safe: no personal fields)
  <dataset_dir>/import_report.json     every decision the importer took

Nothing is imputed. Rows that cannot be validated are excluded and reported.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd

from app.gis.normalization import header_key, normalize_text
from app.services import reference

log = logging.getLogger(__name__)

DatasetKind = Literal["official", "uploaded", "demo"]
DEMO_NOTICE = "DEMO DATA — NOT OFFICIAL NCRB DATA. Synthetic values for software demonstration only."

STATE_COLS = {"state", "state ut", "states uts", "state uts", "state name", "state ut name", "states"}
DISTRICT_COLS = {"district", "district name", "districts", "unit", "police district"}
YEAR_COLS = {"year", "yr", "reporting year"}
CATEGORY_COLS = {"category", "crime head", "crime category", "crime type", "head", "crime"}
COUNT_COLS = {"count", "cases", "incidents", "value", "cases reported", "number of cases", "reported cases"}
POP_COLS = {"population", "pop", "population lakhs", "population in lakhs", "mid year population"}
FORBIDDEN_COLS = re.compile(r"\b(name of accused|accused|victim name|aadhaar|phone|address|caste|religion)\b")

MIN_YEAR = 1950


@dataclass
class DatasetMeta:
    dataset_id: str
    name: str
    kind: DatasetKind
    provider: str = "Unknown"
    source_url: str | None = None
    license: str | None = None
    description: str = ""
    geographic_level: str = "district"
    limitations: list[str] = field(default_factory=list)


@dataclass
class ImportResult:
    records: pd.DataFrame
    population: pd.DataFrame | None
    report: dict


def _col(cols: dict[str, str], candidates: set[str]) -> str | None:
    for norm, orig in cols.items():
        if norm in candidates:
            return orig
    return None


def read_table(path: Path) -> pd.DataFrame:
    path = Path(path)
    suffixes = "".join(path.suffixes).lower()
    if suffixes.endswith((".xlsx", ".xls")):
        # NCRB's own workbooks are laid out for print (side-by-side panels, nested merged headers),
        # so they are flattened first; anything else is read as an ordinary sheet.
        from app.services.ncrb_excel import read_ncrb_excel

        try:
            return read_ncrb_excel(path)
        except (ValueError, StopIteration):
            return pd.read_excel(path)
    if suffixes.endswith(".json"):
        return pd.read_json(path)
    return pd.read_csv(path, compression="infer", encoding_errors="replace")


def normalise_columns(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, str]]:
    mapping = {c: normalize_text(c) for c in df.columns}
    out = df.rename(columns=mapping)
    out = out.loc[:, ~out.columns.duplicated()]
    return out, {v: k for k, v in mapping.items()}


def detect_layout(columns: list[str]) -> dict:
    cols = {c: c for c in columns}
    lookup = reference.category_lookup()
    totals = {normalize_text(t) for t in reference.category_taxonomy()["total_aliases"]}
    excluded = {normalize_text(t) for t in reference.category_taxonomy()["excluded_columns"]}
    info = {
        "state": _col(cols, STATE_COLS),
        "district": _col(cols, DISTRICT_COLS),
        "year": _col(cols, YEAR_COLS),
        "category": _col(cols, CATEGORY_COLS),
        "count": _col(cols, COUNT_COLS),
        "population": _col(cols, POP_COLS),
    }
    used = {v for v in info.values() if v}
    info["category_columns"] = {c: lookup.get(c) or lookup[header_key(c)] for c in columns
                                if (c in lookup or header_key(c) in lookup) and c not in used}
    info["total_columns"] = [c for c in columns if c in totals or header_key(c) in totals]
    info["unmapped_columns"] = [c for c in columns if c not in used and c not in info["category_columns"]
                                and c not in info["total_columns"] and c not in excluded]
    if info["category"] and info["count"]:
        info["layout"] = "long"
    elif info["category_columns"]:
        info["layout"] = "wide"
    else:
        info["layout"] = "unknown"
    info["forbidden_columns"] = [c for c in columns if FORBIDDEN_COLS.search(c)]
    return info


def _to_count(series: pd.Series) -> pd.Series:
    cleaned = series.astype(str).str.replace(",", "", regex=False).str.strip().replace({"": np.nan, "-": np.nan, "nan": np.nan, "NA": np.nan})
    return pd.to_numeric(cleaned, errors="coerce")


AGGREGATE_UNIT_NAMES = {"total", "total district s", "zz total", "state total", "total districts"}


def is_aggregate_state_label(value) -> bool:
    """NCRB national/UT roll-up rows such as 'TOTAL (STATES)', 'TOTAL (ALL INDIA)'."""
    key = normalize_text(value)
    return key.startswith("total") or key in {"all india", "india", "grand total"}


def _validate_years(long: pd.DataFrame, year_col: str, max_year: int, report: dict) -> pd.DataFrame:
    long = long.copy()
    long["year"] = pd.to_numeric(long[year_col], errors="coerce")
    bad_year = long["year"].isna() | (long["year"] < MIN_YEAR) | (long["year"] > max_year) | (long["year"] % 1 != 0)
    report["invalid_year_rows"] = int(long.loc[bad_year, "source_row"].nunique())
    long = long[~bad_year].copy()
    long["year"] = long["year"].astype(int)
    return long


def _resolve_geography(long: pd.DataFrame, state_col: str, district_col: str | None, fuzzy_threshold: float,
                       report: dict) -> pd.DataFrame:
    """state normalisation -> district normalisation -> boundary match. Adds state_code, district_id, unit_name,
    match_method; drops unmatched and aggregate rows and records every decision in `report`."""
    long = long.copy()
    sn = reference.state_normalizer()
    state_raw = long[state_col].astype(str)
    aggregate_state = state_raw.map(is_aggregate_state_label)
    report["aggregate_state_rows_skipped"] = int(long.loc[aggregate_state, "source_row"].nunique())
    long, state_raw = long[~aggregate_state], state_raw[~aggregate_state]
    state_matches = {s: sn.match(s) for s in state_raw.unique()}
    long["state_code"] = state_raw.map(lambda s: state_matches[s].id)
    report["unknown_states"] = sorted([s for s, m in state_matches.items() if not m.matched])
    report["state_match_methods"] = pd.Series([m.method for m in state_matches.values()], dtype=object).value_counts().to_dict()
    long["state_label"] = state_raw
    long = long[long["state_code"].notna()]

    dn = reference.district_normalizer()
    unmatched: dict[tuple, dict] = {}
    method_counts: dict[str, int] = {}
    review: list[dict] = []
    if district_col:
        keys = long[[district_col, "state_code", "year"]].drop_duplicates()
        resolved = {(d, sc, yr): dn.match(d, sc, int(yr), fuzzy_threshold) for d, sc, yr in keys.itertuples(index=False)}
        matches = [resolved[k] for k in zip(long[district_col], long["state_code"], long["year"])]
        long["district_id"] = [m.id for m in matches]
        long["match_method"] = [m.method for m in matches]
        long["unit_name"] = long[district_col].astype(str)
        is_aggregate = long["unit_name"].map(lambda u: normalize_text(u) in AGGREGATE_UNIT_NAMES)
        report["aggregate_rows_skipped"] = int(long.loc[is_aggregate, "source_row"].nunique())
        long = long[~is_aggregate]
        for (d_raw, sc, yr), m in resolved.items():
            if normalize_text(d_raw) in AGGREGATE_UNIT_NAMES:
                continue
            method_counts[m.method] = method_counts.get(m.method, 0) + 1
            if m.method == "unmatched":
                unmatched.setdefault((str(d_raw), sc), {"district": str(d_raw), "state_code": sc, "years": []})["years"].append(int(yr))
            elif m.method in {"fuzzy", "commissionerate", "reorganised"}:
                review.append({"input": str(d_raw), "state_code": sc, "year": int(yr), "matched_id": m.id,
                               "method": m.method, "score": round(m.score, 1), "notes": m.notes})
    else:
        long["district_id"] = None
        long["match_method"] = "state_level"
        long["unit_name"] = long["state_label"]
    report["district_match_methods"] = method_counts
    report["unknown_districts"] = sorted(unmatched.values(), key=lambda r: (r["state_code"] or "", r["district"]))
    review_df = pd.DataFrame(review)
    if len(review_df):
        review_df = review_df.drop_duplicates(subset=["input", "state_code", "matched_id", "method"])
    report["matches_for_review"] = review_df.to_dict("records") if len(review_df) else []
    report["non_territorial_units"] = sorted(long.loc[long["match_method"] == "non_territorial", "unit_name"].unique().tolist())
    if report["non_territorial_units"]:
        report["warnings"].append(
            f"{len(report['non_territorial_units'])} police units without district boundaries (e.g. GRP/Railways) "
            "are kept in state totals but excluded from district maps.")
    return long[long["match_method"] != "unmatched"]


def import_crime_table(raw: pd.DataFrame, *, max_year: int | None = None, fuzzy_threshold: float = 88,
                       default_year: int | None = None) -> ImportResult:
    """`default_year` is used when the table has no year column (NCRB single-year tables such as district tables)."""
    max_year = max_year or datetime.now().year
    df, original_names = normalise_columns(raw)
    if default_year is not None and _col({c: c for c in df.columns}, YEAR_COLS) is None:
        df["year"] = default_year
    layout = detect_layout(list(df.columns))
    report: dict = {
        "rows_imported": int(len(raw)),
        "detected_layout": layout["layout"],
        "detected_columns": {k: (original_names.get(v, v) if isinstance(v, str) else v)
                             for k, v in layout.items() if k in {"state", "district", "year", "category", "count", "population"}},
        "category_columns": {original_names.get(k, k): v for k, v in layout["category_columns"].items()},
        "total_columns": [original_names.get(c, c) for c in layout["total_columns"]],
        "unmapped_columns": [original_names.get(c, c) for c in layout["unmapped_columns"]],
        "warnings": [],
        "errors": [],
    }
    if layout["forbidden_columns"]:
        report["errors"].append(
            f"Columns that look like individual-level personal data were rejected: {layout['forbidden_columns']}. "
            "BharatCrime GIS only accepts aggregate statistics.")
        df = df.drop(columns=layout["forbidden_columns"])
    if layout["layout"] == "unknown" or not layout["state"] or not layout["year"]:
        report["errors"].append("Could not detect required columns (state, year and either category columns or category+count).")
        return ImportResult(pd.DataFrame(), None, report)
    if not layout["district"]:
        report["warnings"].append("No district column: records are state-level and cannot be shown on district maps.")

    id_cols = [layout["state"], layout["year"]] + ([layout["district"]] if layout["district"] else [])
    if layout["population"]:
        id_cols.append(layout["population"])
    df = df.reset_index(names="source_row")
    if layout["layout"] == "wide":
        value_cols = list(layout["category_columns"].keys())
        total_col = layout["total_columns"][0] if layout["total_columns"] else None
        long = df.melt(id_vars=["source_row"] + id_cols + ([total_col] if total_col else []), value_vars=value_cols,
                       var_name="raw_category", value_name="raw_count")
        long["category_id"] = long["raw_category"].map(layout["category_columns"])
    else:
        long = df[["source_row"] + id_cols + [layout["category"], layout["count"]]].rename(
            columns={layout["category"]: "raw_category", layout["count"]: "raw_count"})
        lookup = reference.category_lookup()
        long["category_id"] = long["raw_category"].map(lambda v: lookup.get(normalize_text(v)) or lookup.get(header_key(v)))
        unknown_cats = sorted(long.loc[long["category_id"].isna(), "raw_category"].dropna().astype(str).unique().tolist())
        is_total = long["raw_category"].map(lambda v: normalize_text(v) in {normalize_text(t) for t in reference.category_taxonomy()["total_aliases"]})
        report["total_rows_skipped"] = int(is_total.sum())
        long = long[~is_total]
        unknown_cats = [c for c in unknown_cats if normalize_text(c) not in {normalize_text(t) for t in reference.category_taxonomy()["total_aliases"]}]
        if unknown_cats:
            report["warnings"].append(f"Unmapped crime categories excluded: {unknown_cats[:20]}")
        report["unmapped_categories"] = unknown_cats
        long = long[long["category_id"].notna()]

    long = _validate_years(long, layout["year"], max_year, report)

    # --- counts -------------------------------------------------------------------------
    long["count"] = _to_count(long["raw_count"])
    missing_count = long["count"].isna()
    invalid_count = (long["count"] < 0) | (long["count"] % 1 != 0)
    report["missing_count_values"] = int(missing_count.sum())
    report["invalid_count_values"] = int((invalid_count & ~missing_count).sum())
    long = long[~missing_count & ~invalid_count].copy()
    long["count"] = long["count"].astype(int)

    long = _resolve_geography(long, layout["state"], layout["district"], fuzzy_threshold, report)

    # --- duplicates -------------------------------------------------------------------------
    key = ["state_code", "unit_name", "year", "category_id"]
    dup = long.duplicated(subset=key, keep="first")
    report["duplicate_records"] = int(dup.sum())
    if dup.any():
        report["warnings"].append(f"{int(dup.sum())} duplicate (state, unit, year, category) records: first occurrence kept, none summed.")
    long = long[~dup]
    district_dup = long[long["district_id"].notna()].duplicated(subset=["district_id", "year", "category_id"], keep=False)
    if district_dup.any():
        n = int(district_dup.sum())
        report["warnings"].append(f"{n} records map several reporting units onto the same district-year-category "
                                  "(e.g. commissionerate + rural police district); they are summed at district level.")

    # --- totals consistency (wide only) ---------------------------------------------------------
    if layout["layout"] == "wide" and layout["total_columns"]:
        total_col = layout["total_columns"][0]
        per_row = long.groupby("source_row").agg(mapped=("count", "sum"), total=(total_col, "first"))
        per_row["total"] = _to_count(per_row["total"])
        over = per_row[per_row["mapped"] > per_row["total"]]
        report["rows_where_categories_exceed_total"] = int(len(over))
        if len(over):
            report["warnings"].append(f"{len(over)} rows where mapped categories sum above the reported total — check column mapping.")

    # --- population (optional, from the same table) ---------------------------------------------
    population = None
    if layout["population"] and layout["district"]:
        pop = long[["district_id", "year", layout["population"]]].dropna().drop_duplicates(subset=["district_id", "year"])
        pop["population"] = _to_count(pop[layout["population"]])
        if normalize_text(layout["population"]).endswith("lakhs"):
            pop["population"] = pop["population"] * 1e5
        population = pop[pop["population"] > 0][["district_id", "year", "population"]]

    records = long[["state_code", "district_id", "unit_name", "year", "category_id", "count", "match_method"]].reset_index(drop=True)
    report.update(_coverage(records))
    return ImportResult(records, population, report)


def _coverage(records: pd.DataFrame) -> dict:
    if records.empty:
        return {"records_accepted": 0}
    return {
        "records_accepted": int(len(records)),
        "years": sorted(records["year"].unique().astype(int).tolist()),
        "states_covered": int(records["state_code"].nunique()),
        "districts_covered": int(records["district_id"].dropna().nunique()),
        "categories": sorted(records["category_id"].unique().tolist()),
        "records_without_district_geometry": int(records["district_id"].isna().sum()),
    }


def _justice_coverage(justice: pd.DataFrame | None) -> dict | None:
    if justice is None or justice.empty:
        return None
    return {"records": int(len(justice)), "years": sorted(justice["year"].unique().astype(int).tolist()),
            "states_covered": int(justice["state_code"].nunique()),
            "districts_covered": int(justice["district_id"].dropna().nunique()),
            "measures": sorted(justice["measure"].unique().tolist())}


def import_population_table(raw: pd.DataFrame, max_year: int | None = None) -> tuple[pd.DataFrame, dict]:
    df, _ = normalise_columns(raw)
    layout = detect_layout(list(df.columns))
    report: dict = {"rows": int(len(df)), "warnings": []}
    if not (layout["state"] and layout["district"] and layout["population"]):
        report["warnings"].append("Population table needs state, district and population columns.")
        return pd.DataFrame(columns=["district_id", "year", "population"]), report
    sn, dn = reference.state_normalizer(), reference.district_normalizer()
    df["state_code"] = df[layout["state"]].map(lambda s: sn.match(s).id)
    year_col = layout["year"]
    df["year"] = pd.to_numeric(df[year_col], errors="coerce") if year_col else np.nan
    df["district_id"] = [dn.match(d, s, None if pd.isna(y) else int(y)).id for d, s, y in zip(df[layout["district"]], df["state_code"], df["year"])]
    df["population"] = _to_count(df[layout["population"]])
    if normalize_text(layout["population"]).endswith("lakhs"):
        df["population"] = df["population"] * 1e5
    bad = df["district_id"].isna() | df["population"].isna() | (df["population"] <= 0)
    report["unmatched_or_invalid"] = int(bad.sum())
    if not year_col:
        report["warnings"].append("Population table has no year: treated as a static denominator for all years.")
    out = df[~bad][["district_id", "year", "population"]]
    return out, report


def write_dataset(dataset_dir: Path, meta: DatasetMeta, result: ImportResult, *, source_files: list[str],
                  population: pd.DataFrame | None = None, context_features: pd.DataFrame | None = None,
                  monthly: pd.DataFrame | None = None, points: pd.DataFrame | None = None,
                  justice: pd.DataFrame | None = None, justice_reports: list[dict] | None = None,
                  extra_report: dict | None = None) -> Path:
    dataset_dir = Path(dataset_dir)
    dataset_dir.mkdir(parents=True, exist_ok=True)
    result.records.to_csv(dataset_dir / "crime_records.csv.gz", index=False)
    pop = population if population is not None else result.population
    files = ["crime_records.csv.gz"]
    for frame, name in [(pop, "population.csv.gz"), (context_features, "context_features.csv.gz"),
                        (monthly, "monthly_records.csv.gz"), (points, "points.csv.gz"), (justice, "justice_outcomes.csv.gz")]:
        if frame is not None and len(frame):
            frame.to_csv(dataset_dir / name, index=False)
            files.append(name)
    report = {**result.report, **(extra_report or {})}
    report.setdefault("warnings", [])
    if justice_reports:
        report["justice_import"] = justice_reports
    report["population_available"] = pop is not None and len(pop) > 0
    if not report["population_available"]:
        if not result.records.empty:
            report["warnings"].append("⚠ Population denominator unavailable. Rate calculation disabled.")
    else:
        covered = set(pop["district_id"].unique())
        districts = set(result.records["district_id"].dropna().unique())
        missing = sorted(districts - covered)
        report["districts_missing_population"] = missing
        if missing:
            report["warnings"].append(f"⚠ Population denominator missing for {len(missing)} districts — rates not shown for them.")
    (dataset_dir / "import_report.json").write_text(json.dumps(report, indent=2, default=_json_default))
    manifest = {
        "dataset_id": meta.dataset_id,
        "name": meta.name,
        "kind": meta.kind,
        "provider": meta.provider,
        "source_url": meta.source_url,
        "license": meta.license,
        "description": meta.description,
        "geographic_level": meta.geographic_level,
        "limitations": meta.limitations,
        "notice": DEMO_NOTICE if meta.kind == "demo" else None,
        "imported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source_files": source_files,
        "files": files,
        "coverage": _coverage(result.records),
        "justice_coverage": _justice_coverage(justice),
    }
    (dataset_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, default=_json_default))
    log.info("dataset %s written to %s (%d records)", meta.dataset_id, dataset_dir, len(result.records))
    return dataset_dir


def _json_default(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, (set, tuple)):
        return list(o)
    return str(o)
