#!/usr/bin/env python
"""Import NCRB criminal-justice outcome tables (17A police disposal, 18A court disposal, 19A persons arrested)
into one OFFICIAL dataset.

    python scripts/ingestion/import_ncrb_justice.py                          # every CSV under data/raw/ncrb/
    python scripts/ingestion/import_ncrb_justice.py FILE [FILE ...] --dataset-id my_justice_tables
    python scripts/ingestion/import_ncrb_justice.py --dry-run                # validate and report only

The table type is detected from the columns; the year comes from a year column, --year, or the file name.
Rates are never imported as values to aggregate — only counts. Published NCRB rates are checked against the
recomputation and differences are reported.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

import pandas as pd  # noqa: E402

from app.services.importer import DatasetMeta, ImportResult, read_table, write_dataset  # noqa: E402
from app.services.justice import import_justice_table  # noqa: E402

RAW = ROOT / "data" / "raw" / "ncrb"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="*", type=Path)
    ap.add_argument("--dataset-id", default="ncrb_cii_ipc_justice_outcomes")
    ap.add_argument("--name", default="NCRB Crime in India — IPC arrests, charge-sheeting and court disposal (State/UT)")
    ap.add_argument("--kind", choices=["official", "uploaded"], default="official")
    ap.add_argument("--year", type=int, help="year for tables without a year column (otherwise taken from file name)")
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "processed" / "datasets")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    files = args.files or sorted(p for p in RAW.glob("*/*.csv") if not p.name.startswith(("state_ipc_crimes", "district_ipc_crimes")))
    if not files:
        print(f"No tables found. Download them first: python scripts/ingestion/fetch_ncrb_datagovin.py (files go to {RAW.relative_to(ROOT)})")
        return 2
    sources = {}
    if (RAW / "sources.json").exists():
        sources = {Path(e["file"]).name: e for e in json.loads((RAW / "sources.json").read_text())}

    frames, reports = [], []
    for f in files:
        res = import_justice_table(read_table(f), year=args.year, source_name=f.name)
        rep = {**res.report, "provenance": sources.get(f.name)}
        reports.append(rep)
        status = "ERROR" if res.report["errors"] else "ok"
        rv = res.report.get("rate_validation", {})
        print(f"[{status}] {f.name}: stage={res.report.get('stage')} years={res.report.get('years')} "
              f"records={res.report.get('records_accepted', 0)} unmapped={len(res.report.get('unmapped_columns', []))} "
              f"rate-check {rv.get('checked', 0) - rv.get('mismatches', 0)}/{rv.get('checked', 0)} ok")
        for w in res.report["warnings"] + res.report["errors"]:
            print(f"     - {w}")
        if res.report.get("unknown_states"):
            print(f"     - unknown states: {res.report['unknown_states']}")
        if not res.records.empty:
            frames.append(res.records)
    if not frames:
        print("Nothing imported.")
        return 1
    justice = pd.concat(frames, ignore_index=True)
    dup = justice.duplicated(subset=["state_code", "unit_name", "year", "category_id", "measure"], keep="first")
    if dup.any():
        print(f"{int(dup.sum())} values repeated across files (same unit, year, measure): first kept")
        justice = justice[~dup]
    print(f"\nTotal: {len(justice):,} values · years {sorted(justice.year.unique().tolist())} · {justice.state_code.nunique()} States/UTs")
    if args.dry_run:
        return 0

    urls = sorted({s.get("page") for s in sources.values() if s.get("page")})
    meta = DatasetMeta(
        dataset_id=args.dataset_id, name=args.name, kind=args.kind,
        provider="National Crime Records Bureau (NCRB), Ministry of Home Affairs — via Open Government Data Platform India",
        source_url="https://www.data.gov.in/catalog/crime-india-2023" if not urls else urls[0],
        license="Government Open Data License - India (GODL)",
        description="Official NCRB 'Crime in India' State/UT tables: police disposal of IPC cases (17A.2), court disposal of IPC "
                    "cases (18A.2) and disposal of persons arrested under IPC (19A.6). Counts as published; rates recomputed.",
        geographic_level="state",
        limitations=[
            "State/UT level only; figures 'as per data provided by States/UTs' — NCRB advises against comparing States purely on crime figures.",
            "Disposals in a year relate to cases registered in many earlier years (backlog), not only to that year's crime.",
            "Persons are counted per case; one person can appear in several cases.",
            "IPC tables only; from July 2024 new offences are registered under the Bharatiya Nyaya Sanhita (BNS).",
        ],
    )
    empty = ImportResult(pd.DataFrame(columns=["state_code", "district_id", "unit_name", "year", "category_id", "count", "match_method"]), None,
                         {"rows_imported": 0, "warnings": [], "errors": []})
    out = write_dataset(args.out / args.dataset_id, meta, empty, source_files=[str(f) for f in files], justice=justice, justice_reports=reports)
    print(f"wrote {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
