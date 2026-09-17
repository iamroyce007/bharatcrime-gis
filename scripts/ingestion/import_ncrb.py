#!/usr/bin/env python
"""Import an NCRB / data.gov.in crime table into BharatCrime GIS.

    python scripts/ingestion/import_ncrb.py data/raw/district_wise_crimes_committed_ipc_2001_2012.csv \
        --dataset-id ncrb_district_ipc_2001_2012 \
        --name "NCRB District-wise IPC crimes 2001–2012" \
        --kind official --provider "National Crime Records Bureau (via data.gov.in)" \
        --source-url "https://data.gov.in/..." --license "GODL-India" \
        [--population data/external/census2011_district_population.csv] [--to-postgis]

Steps: detect columns → normalise names → validate values → normalise states → normalise districts →
map crime categories → validate years → join population → join boundaries → report unmatched → write
dataset directory (+ optional PostGIS load). A JSON + console import report is always produced.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

import pandas as pd  # noqa: E402

from app.gis.normalization import slugify  # noqa: E402
from app.services.importer import DatasetMeta, import_crime_table, import_population_table, read_table, write_dataset  # noqa: E402


def print_report(report: dict) -> None:
    print("\n=== IMPORT REPORT ===")
    for key in ["rows_imported", "detected_layout", "records_accepted", "years", "states_covered", "districts_covered",
                "invalid_year_rows", "missing_count_values", "invalid_count_values", "duplicate_records",
                "aggregate_rows_skipped", "records_without_district_geometry"]:
        if key in report:
            print(f"  {key:36s} {report[key]}")
    print(f"  {'category columns':36s} {report.get('category_columns')}")
    if report.get("unmapped_columns"):
        print(f"  {'UNMAPPED columns (not imported)':36s} {report['unmapped_columns']}")
    if report.get("unknown_states"):
        print(f"  {'UNKNOWN states':36s} {report['unknown_states']}")
    if report.get("unknown_districts"):
        print(f"  UNKNOWN districts ({len(report['unknown_districts'])}):")
        for d in report["unknown_districts"][:40]:
            print(f"     {d['state_code']}: {d['district']}  years={d['years'][:6]}")
    if report.get("matches_for_review"):
        print(f"  matches for review ({len(report['matches_for_review'])}): e.g. {report['matches_for_review'][:3]}")
    for w in report.get("warnings", []):
        print(f"  WARNING: {w}")
    for e in report.get("errors", []):
        print(f"  ERROR:   {e}")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("file", type=Path)
    p.add_argument("--dataset-id")
    p.add_argument("--name")
    p.add_argument("--kind", choices=["official", "uploaded", "demo"], default="official")
    p.add_argument("--provider", default="National Crime Records Bureau (NCRB)")
    p.add_argument("--source-url")
    p.add_argument("--license")
    p.add_argument("--population", type=Path, help="district population table (state, district, [year], population)")
    p.add_argument("--features", type=Path, help="district context features (district_id + numeric columns)")
    p.add_argument("--max-year", type=int)
    p.add_argument("--fuzzy-threshold", type=float, default=88)
    p.add_argument("--out", type=Path, default=ROOT / "data" / "processed" / "datasets")
    p.add_argument("--to-postgis", action="store_true")
    p.add_argument("--dry-run", action="store_true", help="validate and report only")
    p.add_argument("--year", type=int, help="year for single-year NCRB tables without a year column")
    p.add_argument("--justice", type=Path, nargs="+", default=[],
                   help="NCRB justice-outcome tables (17A/18A/19A) to attach to this dataset")
    args = p.parse_args()

    from app.services.justice import import_justice_table, infer_year

    raw = read_table(args.file)
    result = import_crime_table(raw, max_year=args.max_year, fuzzy_threshold=args.fuzzy_threshold,
                                default_year=args.year or infer_year(args.file.name))
    print_report(result.report)
    if result.report.get("errors") and result.records.empty:
        return 2
    if args.dry_run:
        return 0

    population, extra = None, {}
    if args.population:
        population, pop_report = import_population_table(read_table(args.population))
        extra["population_import"] = pop_report
        print(f"  population rows accepted: {len(population)}  ({pop_report})")
    justice_frames, justice_reports = [], []
    for jf in args.justice:
        jr = import_justice_table(read_table(jf), year=args.year, source_name=jf.name)
        justice_reports.append(jr.report)
        print(f"  justice table {jf.name}: stage={jr.report.get('stage')} records={jr.report.get('records_accepted', 0)} "
              f"warnings={jr.report['warnings'] + jr.report['errors']}")
        if not jr.records.empty:
            justice_frames.append(jr.records)
    justice = pd.concat(justice_frames, ignore_index=True) if justice_frames else None
    features = None
    if args.features:
        features = pd.read_csv(args.features)

    dataset_id = args.dataset_id or slugify(args.file.stem).replace("-", "_")
    meta = DatasetMeta(dataset_id=dataset_id, name=args.name or args.file.stem, kind=args.kind, provider=args.provider,
                       source_url=args.source_url, license=args.license,
                       limitations=["Reported/recorded crime only; subject to under-reporting and recording practices.",
                                    "NCRB counts follow the 'principal offence rule': one FIR is counted under its most heinous offence."])
    out = write_dataset(args.out / dataset_id, meta, result, source_files=[str(args.file)], population=population,
                        context_features=features, justice=justice, justice_reports=justice_reports, extra_report=extra)
    print(f"\nwrote {out}")


    if args.to_postgis:
        import importlib.util
        import os

        from sqlalchemy import create_engine

        spec = importlib.util.spec_from_file_location("load_postgis", ROOT / "scripts" / "database" / "load_postgis.py")
        loader = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(loader)
        url = os.environ.get("BCG_DATABASE_URL")
        if not url:
            print("BCG_DATABASE_URL not set — skipping PostGIS load")
            return 1
        loader.load_dataset(create_engine(url), out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
