#!/usr/bin/env python
"""Build the official population reference layer used by the map, the rate denominators and the
per-lakh indicators.

    python scripts/processing/build_population.py

Inputs (run the two extractors first)
  data/external/population/ncp_projections_state_2011_2036.csv   official State/UT projections
  data/external/population/census2011_state_pca.csv              Census 2011 State/UT detail
  data/external/population/census2011_district_pca.csv           Census 2011 district detail
  data/processed/geography/{states,districts}_registry.csv       areas from the boundaries actually drawn

Outputs under data/processed/population/
  state_population.csv       one row per State/UT per year 2011-2036 (official projection)
  district_population.csv    one row per district: Census 2011 counts + a clearly-labelled
                             state-scaled estimate for the current year
  manifest.json              provenance, method and caveats, served with every population response

The State/UT figures are the official projection and are never adjusted. District figures are Census
2011 counts; the only derived number is `persons_estimated`, which scales a district's 2011 count by
its own State/UT's projected growth. That assumes growth was uniform inside the State/UT and ignores
district boundary changes after 2011, so it is labelled an estimate everywhere it is shown.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

import pandas as pd  # noqa: E402

EXT = ROOT / "data" / "external" / "population"
GEO = ROOT / "data" / "processed" / "geography"

PROJECTION_SOURCE = {
    "id": "ncp_projections_2019",
    "title": "Population Projections for India and States 2011-2036",
    "publisher": "Report of the Technical Group on Population Projections, National Commission on "
                 "Population, Ministry of Health & Family Welfare, Government of India (July 2020)",
    "url": "https://main.mohfw.gov.in/sites/default/files/Population%20Projection%20Report%202011-2036%20-%20upload_compressed_0.pdf",
    "reference_date": "1 March of each year",
    "tables": ["Table 8 — projected total population by sex, 2011–2036",
               "Table 9 — projected urban population by sex, 2011–2036",
               "Table 21 — quinquennial totals (used to verify the extraction)"],
    "note": "These are the projections the Registrar General and NCRB themselves use as rate denominators "
            "between censuses. Census 2011 is the last completed enumeration; the next census had not been "
            "conducted when this layer was built.",
}
CENSUS_SOURCE = {
    "id": "census_2011_pca",
    "title": "Census of India 2011 — Primary Census Abstract (DDW_PCA0000_2011_Indiastatedist)",
    "publisher": "Office of the Registrar General & Census Commissioner, India",
    "url": "https://censusindia.gov.in/census.website/data/census-tables",
    "reference_date": "1 March 2011",
    "note": "Enumerated counts, not estimates. Scheduled Caste / Scheduled Tribe columns of the PCA are "
            "deliberately not imported.",
}
CAVEATS = [
    "State/UT figures for years after 2011 are official projections, not an enumeration.",
    "District figures are Census 2011 counts. Districts created after 2011 have no Census counterpart and "
    "are shown as no data rather than estimated.",
    "`persons_estimated` scales a district's 2011 count by its State/UT's projected growth: it assumes "
    "uniform growth inside the State/UT and ignores district boundary changes since 2011.",
    "Density uses the area of the boundary actually drawn on the map, which can differ slightly from "
    "officially published areas.",
    "Population describes how many people live somewhere. It is a denominator for rates — it is not a "
    "measure of crime and says nothing about how safe an area is.",
]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out-dir", type=Path, default=ROOT / "data" / "processed" / "population")
    ap.add_argument("--current-year", type=int, default=datetime.now(timezone.utc).year)
    args = ap.parse_args()

    proj = pd.read_csv(EXT / "ncp_projections_state_2011_2036.csv")
    cen_d = pd.read_csv(EXT / "census2011_district_pca.csv")
    states = pd.read_csv(GEO / "states_registry.csv").rename(columns={"id": "state_code"})
    districts = pd.read_csv(GEO / "districts_registry.csv")

    year = min(max(args.current_year, int(proj.year.min())), int(proj.year.max()))
    if year != args.current_year:
        print(f"note: {args.current_year} is outside the projection range, using {year}")

    # ---- State/UT --------------------------------------------------------------------------------
    state = proj.merge(states[["state_code", "name", "area_km2"]], on="state_code", how="left")
    missing = state[state.area_km2.isna()].state_code.unique()
    if len(missing):
        raise SystemExit(f"no boundary area for {sorted(missing)} — rebuild the geography first")
    state["density_per_km2"] = (state.persons / state.area_km2).round(1)
    state["share_of_india_pct"] = state.groupby("year").persons.transform(lambda s: s / s.sum() * 100).round(3)
    base = state[state.year == 2011].set_index("state_code").persons
    state["growth_since_2011_pct"] = (state.persons / state.state_code.map(base) * 100 - 100).round(2)
    prev = state.set_index(["state_code", "year"]).persons
    state["annual_growth_pct"] = [
        round((p / prev[(c, y - 1)] - 1) * 100, 3) if (c, y - 1) in prev.index else None
        for c, y, p in zip(state.state_code, state.year, state.persons)]
    state["persons_lakh"] = (state.persons / 1e5).round(2)
    state["persons_crore"] = (state.persons / 1e7).round(3)
    state["source"] = PROJECTION_SOURCE["id"]
    state["is_projection"] = state.year != 2011

    # ---- District --------------------------------------------------------------------------------
    d = cen_d[cen_d.district_id.notna()].copy()
    dist = districts[["id", "state_code", "name", "area_km2"]].rename(columns={"id": "district_id"})
    # Census districts later split share one current boundary: their counts are summed back together.
    agg = {c: "sum" for c in ["households", "persons", "males", "females", "child_0_6", "literates",
                              "female_literates", "workers", "female_workers", "urban_persons", "rural_persons"]}
    merged_rows = d.district_id.duplicated(keep=False)
    d = (d.groupby("district_id", as_index=False)
           .agg({**agg, "census_district_name": lambda s: " + ".join(sorted(s)),
                 "match_method": "first"}))
    out = dist.merge(d, on="district_id", how="left")
    out["has_census_2011"] = out.persons.notna()

    out["density_per_km2"] = (out.persons / out.area_km2).round(1)
    out["share_of_india_pct"] = (out.persons / out.persons.sum() * 100).round(4)
    out["urban_share_pct"] = (out.urban_persons / out.persons * 100).round(2)
    out["sex_ratio"] = (out.females / out.males * 1000).round(1)
    out["literacy_rate_pct"] = (out.literates / (out.persons - out.child_0_6) * 100).round(2)
    out["work_participation_pct"] = (out.workers / out.persons * 100).round(2)
    out["avg_household_size"] = (out.persons / out.households).round(2)
    out["child_share_pct"] = (out.child_0_6 / out.persons * 100).round(2)

    # state-scaled estimate for the current year, from the districts that have a 2011 count
    covered = out.groupby("state_code").persons.sum()
    target = state[state.year == year].set_index("state_code").persons
    factor = (target / covered).dropna()
    out["estimate_year"] = year
    out["state_growth_factor"] = out.state_code.map(factor).round(4)
    out["persons_estimated"] = (out.persons * out.state_code.map(factor)).round().astype("Int64")
    out["density_estimated_per_km2"] = (out.persons_estimated / out.area_km2).round(1)
    out["persons_lakh"] = (out.persons / 1e5).round(2)

    incomplete = sorted(out[out.persons.isna()].state_code.value_counts().items())
    args.out_dir.mkdir(parents=True, exist_ok=True)
    state.to_csv(args.out_dir / "state_population.csv", index=False)
    out.to_csv(args.out_dir / "district_population.csv", index=False)
    manifest = {
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "kind": "official",
        "license": "Government Open Data License - India (GODL) / Census of India terms of use",
        "current_year": year,
        "state_years": [int(state.year.min()), int(state.year.max())],
        "states": int(state.state_code.nunique()),
        "districts": int(len(out)),
        "districts_with_census_2011": int(out.has_census_2011.sum()),
        "districts_without_census_2011": {k: int(v) for k, v in incomplete},
        "census_districts_merged_into_one_boundary": int(merged_rows.sum()),
        "sources": [PROJECTION_SOURCE, CENSUS_SOURCE],
        "caveats": CAVEATS,
    }
    (args.out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))

    nat = int(state[state.year == year].persons.sum())
    print(f"States/UTs : {state.state_code.nunique()} × {state.year.nunique()} years  "
          f"({int(state.year.min())}-{int(state.year.max())})")
    print(f"{year} India: {nat:,} = {nat / 1e7:.2f} crore ({nat / 1e5:,.0f} lakh)")
    print(f"Districts  : {len(out)} · {int(out.has_census_2011.sum())} with a Census 2011 count · "
          f"{int((~out.has_census_2011).sum())} without")
    print(f"wrote {args.out_dir.relative_to(ROOT)}/{{state_population.csv, district_population.csv, manifest.json}}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
