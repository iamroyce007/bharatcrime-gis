#!/usr/bin/env python
"""Validate aggregate-safe point records and assign them to districts (point-in-polygon).

    python scripts/geocoding/assign_points_to_districts.py incidents.csv --out data/processed/points.csv.gz

Input columns: lon, lat, date, category (any NCRB-style label). Only location, date and category are kept —
any other column (names, addresses, identifiers) is dropped and reported. Invalid coordinates (missing, outside
India's bounding box, or outside every district polygon) are reported and excluded, never snapped.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

import geopandas as gpd  # noqa: E402
import pandas as pd  # noqa: E402

from app.gis.normalization import normalize_text  # noqa: E402
from app.services import reference  # noqa: E402

INDIA_BBOX = (68.0, 6.0, 98.0, 37.5)
KEEP = {"lon", "lat", "date", "category"}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("file", type=Path)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()

    df = pd.read_csv(args.file)
    df.columns = [normalize_text(c).replace(" ", "_") for c in df.columns]
    df = df.rename(columns={"longitude": "lon", "lng": "lon", "latitude": "lat", "crime_head": "category", "crime_type": "category"})
    missing = KEEP - set(df.columns)
    if missing:
        print(f"missing required columns: {sorted(missing)}")
        return 2
    dropped = sorted(set(df.columns) - KEEP)
    report = {"rows": int(len(df)), "dropped_columns": dropped}
    df = df[list(KEEP)]
    df["lon"] = pd.to_numeric(df["lon"], errors="coerce")
    df["lat"] = pd.to_numeric(df["lat"], errors="coerce")
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    bad = df[["lon", "lat"]].isna().any(axis=1) | ~df["lon"].between(INDIA_BBOX[0], INDIA_BBOX[2]) | ~df["lat"].between(INDIA_BBOX[1], INDIA_BBOX[3])
    report["invalid_coordinates"] = int(bad.sum())
    report["invalid_dates"] = int(df["date"].isna().sum())
    df = df[~bad & df["date"].notna()]
    lookup = reference.category_lookup()
    df["category_id"] = df["category"].map(lambda c: lookup.get(normalize_text(c)))
    report["unmapped_categories"] = sorted(df.loc[df["category_id"].isna(), "category"].astype(str).unique().tolist())
    df = df[df["category_id"].notna()]

    districts = gpd.read_file(ROOT / "data" / "processed" / "geography" / "districts.geojson")[["id", "geometry"]]
    pts = gpd.GeoDataFrame(df, geometry=gpd.points_from_xy(df.lon, df.lat), crs=4326)
    joined = gpd.sjoin(pts, districts, how="left", predicate="within")
    joined = joined[~joined.index.duplicated()]
    report["outside_all_districts"] = int(joined["id"].isna().sum())
    joined = joined[joined["id"].notna()]
    out = pd.DataFrame({"lon": joined.lon.round(5), "lat": joined.lat.round(5), "date": joined.date.dt.strftime("%Y-%m-%d"),
                        "category_id": joined.category_id, "district_id": joined.id})
    args.out.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(args.out, index=False)
    report["accepted"] = int(len(out))
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
