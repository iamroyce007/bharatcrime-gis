#!/usr/bin/env python
"""Import NCRB's district-wise crime release into an OFFICIAL dataset.

    python scripts/ingestion/import_ncrb_district.py                    # the 2023 IPC release
    python scripts/ingestion/import_ncrb_district.py --year 2023 --dry-run
    python scripts/ingestion/import_ncrb_district.py FILE --dataset-id my_district_crimes

Download it first with `fetch_ncrb_tables.py --set district` (no API key needed).

NCRB prints roughly 120 IPC crime heads nested four levels deep, with a sub-total at every level.
Which columns become which category is declared in data/external/reference/crime_categories.json
under `ncrb_district_columns`, by published column number plus a header fragment that must still
match. 'Other IPC crimes' is then the published total minus everything mapped, so the categories are
exhaustive and mutually exclusive and 'All categories' reproduces NCRB's own total exactly.

Population: NCRB district tables carry no denominator. The official reference layer supplies one —
Census 2011 district counts scaled by each State/UT's projected growth — which is an estimate and is
recorded as such in the dataset's limitations.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

import pandas as pd  # noqa: E402

from app.services import reference  # noqa: E402
from app.services.importer import DatasetMeta, import_crime_table, read_table, write_dataset  # noqa: E402
from app.services.ncrb_excel import read_ncrb_excel, select_district_categories  # noqa: E402

RAW = ROOT / "data" / "raw" / "ncrb"
SPEC_KEY = "districtwise_ipc"


def population_for(year: int, district_ids: set[str]) -> tuple[pd.DataFrame | None, str]:
    from app.services import population

    if not population.available():
        return None, "population layer not built — crime rates will be unavailable"
    series = population.denominator("district")
    rows = series[series.index.get_level_values("year") == year]
    df = pd.DataFrame({"district_id": rows.index.get_level_values("id"), "year": year,
                       "population": rows.to_numpy().round().astype(int)})
    df = df[df.district_id.isin(district_ids)]
    return df, f"{len(df)} of {len(district_ids)} districts have a {year} population estimate"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", nargs="?", type=Path)
    ap.add_argument("--year", type=int, default=2023)
    ap.add_argument("--dataset-id", default=None)
    ap.add_argument("--name", default=None)
    ap.add_argument("--fuzzy-threshold", type=float, default=88)
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "processed" / "datasets")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    path = args.file
    if path is None:
        matches = sorted((RAW / str(args.year)).glob("*DistrictwiseIPCCrimes*.xlsx"))
        if not matches:
            print(f"No district IPC table for {args.year}. Download it first:\n"
                  f"  python scripts/ingestion/fetch_ncrb_tables.py --set district --year {args.year}")
            return 2
        path = matches[0]

    spec = reference.category_taxonomy()["ncrb_district_columns"][SPEC_KEY]
    flat = read_ncrb_excel(path) if path.suffix.lower() in {".xlsx", ".xlsm"} else read_table(path)
    long, select_report = select_district_categories(flat, spec, args.year)
    for e in select_report["errors"]:
        print(f"ERROR: {e}")
    if long.empty:
        return 2
    print(f"{path.name}: {select_report['districts']} district rows · {select_report['categories_emitted']} categories · "
          f"published total {select_report['published_total']:,} · "
          f"'other IPC' residual {select_report['residual_share_pct']}%")

    result = import_crime_table(long, fuzzy_threshold=args.fuzzy_threshold, default_year=args.year)
    rep = result.report
    print(f"  records accepted {rep.get('records_accepted', 0):,} · districts matched {rep.get('districts_covered', 0)} · "
          f"states {rep.get('states_covered', 0)}")
    for key in ("unknown_states", "aggregate_rows_skipped", "records_without_district_geometry"):
        if rep.get(key):
            print(f"  {key}: {rep[key] if not isinstance(rep[key], list) else len(rep[key])}")
    if rep.get("unknown_districts"):
        print(f"  UNMATCHED districts ({len(rep['unknown_districts'])}), kept in State totals only:")
        for d in rep["unknown_districts"][:25]:
            print(f"     {d['state_code']}: {d['district']}")
    for w in rep.get("warnings", []):
        print(f"  WARNING: {w}")
    if args.dry_run:
        return 0

    ids = set(result.records["district_id"].dropna().unique())
    population, pop_note = population_for(args.year, ids)
    print(f"  population: {pop_note}")

    dataset_id = args.dataset_id or f"ncrb_district_ipc_{args.year}"
    sources = {}
    if (RAW / "sources.json").exists():
        sources = {Path(e["file"]).name: e for e in json.loads((RAW / "sources.json").read_text())}
    prov = sources.get(path.name, {})
    meta = DatasetMeta(
        dataset_id=dataset_id,
        name=args.name or f"NCRB Crime in India {args.year} — district-wise IPC crimes",
        kind="official",
        provider="National Crime Records Bureau (NCRB), Ministry of Home Affairs",
        source_url=prov.get("page", "https://www.ncrb.gov.in/crime-in-india-additional-table.html"),
        license="Government of India publication",
        description=f"Cognizable IPC crimes registered during {args.year}, by district, as published by NCRB. "
                    f"{select_report['categories_emitted']} categories that sum exactly to NCRB's published total.",
        geographic_level="district",
        limitations=[
            "Reported/recorded crime only; subject to under-reporting and differing registration practices.",
            "NCRB counts follow the 'principal offence rule': one FIR is counted under its most heinous offence.",
            f"A single year ({args.year}): trend, seasonality and machine-learning modules need several years.",
            "'Other IPC crimes' is the published total minus the mapped heads, so it carries every crime head "
            "this taxonomy does not name individually.",
            "Population denominator is the Census 2011 district count scaled by State/UT projected growth — an "
            "estimate, not an enumeration; districts created after 2011 have no denominator and show no rate.",
            spec["excluded_note"],
        ],
    )
    out = write_dataset(args.out / dataset_id, meta, result, source_files=[str(path)], population=population,
                        extra_report={"column_selection": select_report, "population_note": pop_note,
                                      "provenance": prov or None})
    print(f"wrote {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
