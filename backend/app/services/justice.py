"""Importer and aggregation for NCRB criminal-justice outcome tables (arrests, charge-sheets, court disposal).

Supported layouts
  * NCRB 'Crime in India' tables 17A.x (police disposal), 18A.x (court disposal), 19A.x (disposal of persons
    arrested): one row per State/UT (or district / crime head), one column per measure. Headers may carry column
    references ('Total Cases for Trial (Col.3+Col.4) - (Col. 5)') or be API field names with underscores.
  * Long tables: state, [district], [year], [crime head], measure, value.

Stored form (justice_outcomes.csv.gz): state_code, district_id, unit_name, year, category_id, measure, value, match_method.
Counts only. Rates are recomputed from summed components in `compute_rates`; published NCRB rates are used to validate.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from app.core.config import get_settings
from app.gis.normalization import header_key, normalize_text
from app.services import importer, reference

TOTAL = "__total__"
_SERIAL = {"s no", "sl no", "si no", "sno", "serial no", "sr no"}
_STAGE_PREFIXES = ("chargesheets submitted ", "charge sheets submitted ", "final report ")
_SEX = re.compile(r"\b(male|female|transgender)$")


@lru_cache
def registry(reference_dir: Path | None = None) -> dict:
    ref = reference_dir or get_settings().reference_dir
    return json.loads((ref / "justice_measures.json").read_text())


@lru_cache
def measure_lookup() -> tuple[dict[str, str], dict[str, str]]:
    """alias -> measure id, and measure id -> stage."""
    reg = registry()
    lookup: dict[str, str] = {}
    stages = {m["id"]: m["stage"] for m in reg["measures"]}
    stripped_counts: dict[str, set] = {}
    for m in reg["measures"]:
        for alias in m["aliases"]:
            key = header_key(alias)
            lookup[key] = m["id"]
            for p in _STAGE_PREFIXES:
                if key.startswith(p):
                    stripped_counts.setdefault(key[len(p):], set()).add(m["id"])
    for key, ids in stripped_counts.items():
        if len(ids) == 1:
            lookup.setdefault(key, next(iter(ids)))
    return lookup, stages


def rate_specs() -> dict[str, dict]:
    return {r["id"]: r for r in registry()["rates"]}


def measure_labels() -> dict[str, str]:
    return {m["id"]: m["label"] for m in registry()["measures"]}


@dataclass
class JusticeResult:
    records: pd.DataFrame
    report: dict


def infer_year(text: str | None) -> int | None:
    if not text:
        return None
    years = [int(y) for y in re.findall(r"(?<!\d)(19[5-9]\d|20\d\d)(?!\d)", str(text))]
    return years[-1] if years else None


def _map_columns(columns: list[str]) -> tuple[dict[str, str], list[str], list[str], str | None]:
    lookup, stages = measure_lookup()
    mapped: dict[str, str] = {}
    sex_columns, unmapped = [], []
    ambiguous: list[str] = []
    for col in columns:
        key = header_key(col)
        if key in lookup:
            mapped[col] = lookup[key]
        elif key in registry()["ambiguous_aliases"]:
            ambiguous.append(col)
        elif _SEX.search(key) and _SEX.sub("", key).strip() in lookup:
            sex_columns.append(col)
        else:
            unmapped.append(col)
    stage_votes = pd.Series([stages[m] for m in mapped.values()], dtype=object).value_counts()
    stage = stage_votes.index[0] if len(stage_votes) else None
    for col in ambiguous:
        target = registry()["ambiguous_aliases"][header_key(col)].get(stage or "")
        if target:
            mapped[col] = target
        else:
            unmapped.append(col)
    return mapped, sex_columns, unmapped, stage


def _detect_crime_head(df: pd.DataFrame, candidates: list[str]) -> tuple[str | None, list[str]]:
    """A 'Category'/'Crime Head' column counts as a crime head only if its values map to the crime taxonomy;
    NCRB's State/UT 'Category' column (State, UT, Total) is ignored."""
    lookup = reference.category_lookup()
    totals = {normalize_text(t) for t in reference.category_taxonomy()["total_aliases"]}
    ignored = []
    for col in candidates:
        values = df[col].dropna().astype(str).map(header_key)
        if values.empty:
            continue
        share = values.map(lambda v: v in lookup or v in totals).mean()
        if share >= 0.5:
            return col, ignored
        ignored.append(col)
    return None, ignored


def import_justice_table(raw: pd.DataFrame, *, year: int | None = None, source_name: str | None = None,
                         max_year: int | None = None, fuzzy_threshold: float = 88,
                         rate_tolerance_pp: float = 0.15) -> JusticeResult:
    from datetime import datetime

    max_year = max_year or datetime.now().year
    df = raw.copy()
    df.columns = [str(c).strip() for c in df.columns]
    df = df.loc[:, ~pd.Index(df.columns).duplicated()]
    report: dict = {"source": source_name, "rows_imported": int(len(df)), "warnings": [], "errors": []}

    forbidden = [c for c in df.columns if importer.FORBIDDEN_COLS.search(normalize_text(c))]
    if forbidden:
        report["errors"].append(f"Columns that look like individual-level personal data were rejected: {forbidden}. Only aggregate statistics are accepted.")
        df = df.drop(columns=forbidden)

    keys = {c: header_key(c) for c in df.columns}
    state_col = next((c for c, k in keys.items() if k in importer.STATE_COLS), None)
    district_col = next((c for c, k in keys.items() if k in importer.DISTRICT_COLS), None)
    year_col = next((c for c, k in keys.items() if k in importer.YEAR_COLS), None)
    category_cands = [c for c, k in keys.items() if k in importer.CATEGORY_COLS]
    measure_col = next((c for c, k in keys.items() if k in {"measure", "indicator", "variable"}), None)
    value_col = next((c for c, k in keys.items() if k in {"value", "count", "number"}), None)
    serial = [c for c, k in keys.items() if k in _SERIAL]

    if not state_col:
        report["errors"].append("No State/UT column detected.")
        return JusticeResult(pd.DataFrame(), report)
    crime_col, ignored_cat = _detect_crime_head(df, category_cands)
    if ignored_cat:
        report["ignored_columns"] = ignored_cat
        report["warnings"].append(f"Column(s) {ignored_cat} do not contain crime heads (e.g. State/UT grouping) and were ignored.")

    effective_year = year or infer_year(source_name)
    if not year_col:
        if effective_year is None:
            report["errors"].append("No year column and no year given (pass year= or include the year in the file name).")
            return JusticeResult(pd.DataFrame(), report)
        df["__year__"] = effective_year
        year_col = "__year__"
        report["year_source"] = "argument" if year else "file name"

    id_cols = [state_col, year_col] + ([district_col] if district_col else []) + ([crime_col] if crime_col else [])
    df = df.reset_index(names="source_row")
    if measure_col and value_col:
        report["detected_layout"] = "long"
        lookup, stages = measure_lookup()
        long = df[["source_row"] + id_cols + [measure_col, value_col]].rename(columns={measure_col: "raw_measure", value_col: "raw_value"})
        long["measure"] = long["raw_measure"].map(lambda v: lookup.get(header_key(v)))
        report["unmapped_measures"] = sorted(long.loc[long["measure"].isna(), "raw_measure"].astype(str).unique().tolist())
        long = long[long["measure"].notna()]
        report["stage"] = sorted({stages[m] for m in long["measure"].unique()})
    else:
        value_cols = [c for c in df.columns if c not in set(id_cols) | {"source_row"} | set(serial) | set(category_cands)]
        mapped, sex_cols, unmapped, stage = _map_columns(value_cols)
        report.update({"detected_layout": "wide", "stage": stage, "measure_columns": mapped,
                       "sex_disaggregated_columns_not_imported": sex_cols, "unmapped_columns": unmapped})
        if not mapped:
            report["errors"].append("No NCRB justice-outcome measure columns recognised.")
            return JusticeResult(pd.DataFrame(), report)
        long = df.melt(id_vars=["source_row"] + id_cols, value_vars=list(mapped), var_name="raw_measure", value_name="raw_value")
        long["measure"] = long["raw_measure"].map(mapped)

    if crime_col:
        lookup = reference.category_lookup()
        totals = {normalize_text(t) for t in reference.category_taxonomy()["total_aliases"]}

        def cat(v):
            k = header_key(v)
            return TOTAL if k in totals else lookup.get(k)

        long["category_id"] = long[crime_col].map(cat)
        report["unmapped_crime_heads"] = sorted(long.loc[long["category_id"].isna(), crime_col].astype(str).unique().tolist())
        long = long[long["category_id"].notna()]
    else:
        long["category_id"] = TOTAL
        report["crime_heads"] = "none — table treated as totals for all IPC crimes"

    long = importer._validate_years(long, year_col, max_year, report)
    registry_kinds = {m["id"]: m.get("kind", "count") for m in registry()["measures"]}
    long["value"] = importer._to_count(long["raw_value"])
    is_rate = long["measure"].map(registry_kinds).eq("published_rate")
    missing = long["value"].isna()
    bad_count = ~is_rate & ((long["value"] < 0) | (long["value"] % 1 != 0))
    bad_rate = is_rate & ((long["value"] < 0) | (long["value"] > 100))
    report["missing_values"] = int(missing.sum())
    report["invalid_count_values"] = int((bad_count & ~missing).sum())
    report["invalid_rate_values"] = int((bad_rate & ~missing).sum())
    long = long[~missing & ~bad_count & ~bad_rate]

    long = importer._resolve_geography(long, state_col, district_col, fuzzy_threshold, report)

    key = ["state_code", "unit_name", "year", "category_id", "measure"]
    dup = long.duplicated(subset=key, keep="first")
    report["duplicate_records"] = int(dup.sum())
    if dup.any():
        report["warnings"].append(f"{int(dup.sum())} duplicate measure values: first occurrence kept, none summed.")
    long = long[~dup]

    records = long[["state_code", "district_id", "unit_name", "year", "category_id", "measure", "value", "match_method"]].reset_index(drop=True)
    report["rate_validation"] = validate_published_rates(records, rate_tolerance_pp)
    if report["rate_validation"]["mismatches"]:
        report["warnings"].append(
            f"{report['rate_validation']['mismatches']} recomputed rates differ from NCRB's published rate by more than "
            f"{rate_tolerance_pp} percentage points — see rate_validation.")
    report["records_accepted"] = int(len(records))
    report["years"] = sorted(records["year"].unique().astype(int).tolist()) if len(records) else []
    report["measures"] = sorted(records["measure"].unique().tolist()) if len(records) else []
    report["states_covered"] = int(records["state_code"].nunique()) if len(records) else 0
    return JusticeResult(records, report)


def validate_published_rates(records: pd.DataFrame, tolerance_pp: float) -> dict:
    """Recompute each published NCRB rate from its components for the same reporting row and compare."""
    out = {"checked": 0, "mismatches": 0, "examples": []}
    if records.empty:
        return out
    wide = records.pivot_table(index=["state_code", "unit_name", "year", "category_id"], columns="measure", values="value", aggfunc="first")
    for spec in rate_specs().values():
        pub = spec.get("published")
        num, den = spec["numerator"], spec["denominator"]
        den_cols = den if isinstance(den, list) else [den]
        if not pub or pub not in wide or num not in wide or any(d not in wide for d in den_cols) or any(d.startswith("@") for d in den_cols):
            continue
        d = wide[den_cols].sum(axis=1, min_count=len(den_cols))
        with np.errstate(divide="ignore", invalid="ignore"):
            recomputed = np.where(d > 0, wide[num] / d * 100, np.nan)
        diff = np.abs(recomputed - wide[pub])
        ok = ~np.isnan(diff)
        out["checked"] += int(ok.sum())
        bad = ok & (diff > tolerance_pp)
        out["mismatches"] += int(bad.sum())
        for idx in wide.index[bad][:10]:
            out["examples"].append({"rate": spec["id"], "state_code": idx[0], "unit": idx[1], "year": int(idx[2]),
                                    "published": float(wide.loc[idx, pub]), "recomputed": round(float(recomputed[wide.index.get_loc(idx)]), 2)})
    return out


# ------------------------------------------------------------------------------------------------------
# aggregation
# ------------------------------------------------------------------------------------------------------
def aggregate_measures(records: pd.DataFrame, level: str, category: str | None = None) -> pd.DataFrame:
    """Sum measure counts to (id, year) without double counting.

    * category=None uses NCRB total rows ('__total__') where published and sums crime heads only where no total exists.
    * level='state' uses state-level rows where published and sums district/police-unit rows otherwise.
    * level='national' sums the state aggregates.
    Published rates are dropped: they cannot be aggregated.
    """
    if records.empty:
        return pd.DataFrame()
    kinds = {m["id"]: m.get("kind", "count") for m in registry()["measures"]}
    df = records[records["measure"].map(kinds).ne("published_rate")].copy()
    if category:
        df = df[df["category_id"] == category]
    else:
        unit_key = ["state_code", "unit_name", "year", "measure"]
        totals = df[df["category_id"] == TOTAL]
        heads = df[df["category_id"] != TOTAL]
        if len(totals):
            covered = heads.set_index(unit_key).index.isin(totals.set_index(unit_key).index)
            heads = heads[~covered]
        df = pd.concat([totals, heads], ignore_index=True)
    if df.empty:
        return pd.DataFrame()
    if level == "district":
        df = df[df["district_id"].notna()]
        grouped = df.groupby(["district_id", "year", "measure"])["value"].sum().rename_axis(["id", "year", "measure"])
    else:
        state_rows = df[df["match_method"] == "state_level"]
        other = df[df["match_method"] != "state_level"]
        key = ["state_code", "year", "measure"]
        if len(state_rows):
            other = other[~other.set_index(key).index.isin(state_rows.set_index(key).index)]
        df = pd.concat([state_rows, other], ignore_index=True)
        grouped = df.groupby(key)["value"].sum().rename_axis(["id", "year", "measure"])
        if level == "national":
            grouped = grouped.groupby(level=["year", "measure"]).sum()
            grouped = pd.concat({"IN": grouped}, names=["id"])
    wide = grouped.unstack("measure")
    wide.columns.name = None
    return wide


def compute_rate(wide: pd.DataFrame, rate_id: str, population: pd.Series | None = None) -> pd.DataFrame:
    """Ratio of summed components for each (id, year). Missing components give NaN, never zero."""
    spec = rate_specs()[rate_id]
    num = spec["numerator"]
    dens = spec["denominator"] if isinstance(spec["denominator"], list) else [spec["denominator"]]
    out = pd.DataFrame(index=wide.index)
    out["numerator"] = wide[num] if num in wide else np.nan
    scale = 100.0
    if dens == ["@population"]:
        scale = 1e5
        out["denominator"] = population.reindex(wide.index) if population is not None else np.nan
    elif all(d in wide for d in dens):
        out["denominator"] = wide[dens].sum(axis=1, min_count=len(dens))
    else:
        out["denominator"] = np.nan
    with np.errstate(divide="ignore", invalid="ignore"):
        out["value"] = np.where((out["denominator"] > 0) & out["numerator"].notna(), out["numerator"] / out["denominator"] * scale, np.nan)
    return out


def rate_availability(records: pd.DataFrame, has_population: bool) -> dict[str, dict]:
    present = set(records["measure"].unique()) if len(records) else set()
    out = {}
    for rid, spec in rate_specs().items():
        dens = spec["denominator"] if isinstance(spec["denominator"], list) else [spec["denominator"]]
        missing = [m for m in [spec["numerator"], *dens] if not m.startswith("@") and m not in present]
        reason = None
        if missing:
            reason = f"Required measures not imported: {', '.join(missing)}"
        elif "@population" in dens and not has_population:
            reason = "⚠ Population denominator unavailable for this dataset. Rate calculation disabled."
        out[rid] = {"available": reason is None, "reason": reason}
    return out
