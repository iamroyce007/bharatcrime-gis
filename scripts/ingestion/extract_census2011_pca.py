#!/usr/bin/env python
"""Extract district and State/UT detail from the Census of India 2011 Primary Census Abstract
(DDW_PCA0000_2011_Indiastatedist.xlsx, Office of the Registrar General & Census Commissioner).

    python scripts/ingestion/extract_census2011_pca.py

Writes data/external/population/census2011_district_pca.csv and census2011_state_pca.csv with
households, population by sex, child (0-6) population, literates and workers, plus the rural/urban
split. Only aggregate counts are taken: the SC/ST columns of the PCA are deliberately NOT imported.

Census 2011 districts are matched to the current boundary registry by name within the State/UT.
Districts created after 2011 have no Census counterpart and are reported, never estimated -- the
2011 figures are a structural baseline, not a current population (see the projections importer).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

import pandas as pd  # noqa: E402

from app.services.reference import district_normalizer, district_registry, state_normalizer  # noqa: E402

# PCA column -> output column. SC/ST columns are intentionally excluded.
COUNTS = {"No_HH": "households", "TOT_P": "persons", "TOT_M": "males", "TOT_F": "females",
          "P_06": "child_0_6", "P_LIT": "literates", "F_LIT": "female_literates",
          "TOT_WORK_P": "workers", "TOT_WORK_F": "female_workers"}


def _pivot(df: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    """One row per unit with Total counts plus rural/urban population."""
    total = df[df.TRU == "Total"].set_index(keys)[list(COUNTS)].rename(columns=COUNTS)
    urban = df[df.TRU == "Urban"].set_index(keys)["TOT_P"].rename("urban_persons")
    rural = df[df.TRU == "Rural"].set_index(keys)["TOT_P"].rename("rural_persons")
    return total.join(urban).join(rural).reset_index()


def derive(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["urban_share_pct"] = (df.urban_persons / df.persons * 100).round(2)
    df["sex_ratio"] = (df.females / df.males * 1000).round(1)          # females per 1,000 males
    df["literacy_rate_pct"] = (df.literates / (df.persons - df.child_0_6) * 100).round(2)
    df["female_literacy_rate_pct"] = (df.female_literates / (df.females - df.child_0_6 / 2) * 100).round(2)
    df["work_participation_pct"] = (df.workers / df.persons * 100).round(2)
    df["avg_household_size"] = (df.persons / df.households).round(2)
    return df


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("xlsx", nargs="?", type=Path,
                    default=ROOT / "data/raw/census/DDW_PCA0000_2011_Indiastatedist.xlsx")
    ap.add_argument("--out-dir", type=Path, default=ROOT / "data/external/population")
    args = ap.parse_args()

    raw = pd.read_excel(args.xlsx, sheet_name=0)
    raw["Name"] = raw["Name"].astype(str).str.strip()
    print(f"{len(raw):,} PCA rows · levels {sorted(raw.Level.unique())}")

    states_norm = state_normalizer()
    state_rows = _pivot(raw[raw.Level == "STATE"], ["State", "Name"])
    codes = state_rows["Name"].map(lambda n: states_norm.match(n))
    unknown = state_rows.loc[[not m.matched for m in codes], "Name"].tolist()
    if unknown:
        raise SystemExit(f"unrecognised Census State/UT names: {unknown}")
    state_rows["state_code"] = [m.id for m in codes]
    state_rows["census_state_name"] = state_rows.pop("Name")
    census_state_code = dict(zip(state_rows.State, state_rows.state_code))

    districts = raw[raw.Level == "DISTRICT"].copy()
    districts["state_code"] = districts.State.map(census_state_code)
    dist_rows = _pivot(districts, ["state_code", "State", "District", "Name"])

    norm = district_normalizer()
    matches = [norm.match(r.Name, r.state_code, year=2011) for r in dist_rows.itertuples()]
    dist_rows["district_id"] = [m.id for m in matches]
    dist_rows["match_method"] = [m.method for m in matches]
    dist_rows["census_district_name"] = dist_rows.pop("Name")
    unmatched = dist_rows[dist_rows.district_id.isna()]
    for_review = dist_rows[dist_rows.match_method == "fuzzy"]

    registry = district_registry()
    dup = dist_rows[dist_rows.district_id.notna()].district_id.duplicated(keep=False)
    print(f"\n{len(dist_rows)} Census 2011 districts · matched {int(dist_rows.district_id.notna().sum())} "
          f"({(dist_rows.match_method == 'exact').sum()} exact, {len(for_review)} fuzzy)")
    if len(for_review):
        print("  fuzzy matches to review:")
        for r in for_review.itertuples():
            print(f"    {r.state_code} {r.census_district_name!r} -> {r.district_id}")
    if unmatched.shape[0]:
        print(f"  UNMATCHED Census districts ({len(unmatched)}) — no current boundary of that name:")
        for r in unmatched.itertuples():
            print(f"    {r.state_code} {r.census_district_name!r} ({int(r.persons):,})")
    if dup.any():
        print(f"  several Census districts map to one current district: "
              f"{sorted(dist_rows[dup].district_id.unique().tolist())}")
    missing = sorted(set(registry.id) - set(dist_rows.district_id.dropna()))
    print(f"  current districts with no Census 2011 counterpart: {len(missing)} of {len(registry)} "
          f"(created or renamed after 2011)")

    args.out_dir.mkdir(parents=True, exist_ok=True)
    state_out = derive(state_rows).drop(columns=["State"])
    dist_out = derive(dist_rows).drop(columns=["State", "District"])
    state_out.to_csv(args.out_dir / "census2011_state_pca.csv", index=False)
    dist_out.to_csv(args.out_dir / "census2011_district_pca.csv", index=False)
    print(f"\nIndia check: states sum {int(state_out.persons.sum()):,} · PCA India row "
          f"{int(raw[(raw.Level == 'India') & (raw.TRU == 'Total')].TOT_P.iloc[0]):,}")
    print(f"wrote {(args.out_dir / 'census2011_state_pca.csv').relative_to(ROOT)} and census2011_district_pca.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
