#!/usr/bin/env python
"""Build the geography registry (states + districts) from geoBoundaries India releases.

    python scripts/ingestion/fetch_boundaries.py      # downloads raw GeoJSON (once)
    python scripts/processing/build_boundaries.py     # writes data/processed/geography/

Steps
  1. Read ADM1 (states/UTs) and ADM2 (districts) GeoJSON.
  2. Normalise state names to the canonical registry (ISO 3166-2:IN codes).
  3. Assign each district to a state by spatial join of its representative point
     (ADM2 has no parent attribute; several district names repeat across states).
  4. Compute area in an equal-area projection (EPSG:7755 India NSF LCC is conformal,
     so area uses the Albers-style ESRI:102028 South Asia equal-area projection).
  5. Topology-preserving *coverage* simplification so neighbouring polygons keep shared edges.
  6. Write web GeoJSON + a CSV registry with geography_version / effective_year / source.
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
import shapely  # noqa: E402

from app.gis.normalization import StateNormalizer, ascii_name, slugify  # noqa: E402

RAW = ROOT / "data" / "raw" / "boundaries"
OUT = ROOT / "data" / "processed" / "geography"
REF = ROOT / "data" / "external" / "reference"
EQUAL_AREA = "ESRI:102028"  # Asia South Albers Equal Area Conic

SOURCES = {
    "states": {
        "source": "geoBoundaries gbOpen IND ADM1 (DataMeet India community, Election Commission of India)",
        "license": "CC BY 2.5 IN",
        "url": "https://www.geoboundaries.org/api/current/gbOpen/IND/ADM1/",
        "geography_version": "geoBoundaries-IND-ADM1@9469f09",
        "effective_year": 2020,
    },
    "districts": {
        "source": "geoBoundaries gbOpen IND ADM2 (Pathways Data Pvt. Ltd., lgdirectory.gov.in)",
        "license": "ODbL 1.0",
        "url": "https://www.geoboundaries.org/api/current/gbOpen/IND/ADM2/",
        "geography_version": "geoBoundaries-IND-ADM2@9469f09",
        "effective_year": 2021,
    },
}


def coverage_simplify(gdf: gpd.GeoDataFrame, tolerance: float) -> gpd.GeoDataFrame:
    out = gdf.copy()
    simplified = shapely.coverage_simplify(shapely.make_valid(gdf.geometry.values), tolerance)
    out["geometry"] = shapely.make_valid(simplified)
    return out


def round_coords(geom, ndigits: int = 3):
    return shapely.set_precision(geom, 10 ** -ndigits)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--tolerance", type=float, default=0.01, help="coverage simplification tolerance (degrees)")
    args = parser.parse_args()

    states_raw = gpd.read_file(RAW / "geoBoundaries-IND-ADM1_simplified.geojson").to_crs(4326)
    districts_raw = gpd.read_file(RAW / "geoBoundaries-IND-ADM2_simplified.geojson").to_crs(4326)
    normalizer = StateNormalizer.from_file(REF / "states.json")

    # --- states --------------------------------------------------------------
    rows = []
    for _, r in states_raw.iterrows():
        m = normalizer.match(r["shapeName"])
        if not m.matched:
            raise SystemExit(f"Unmatched state in boundary file: {r['shapeName']!r}")
        rows.append({"id": m.id, "name": m.name, "source_name": r["shapeName"], "geometry": r.geometry})
    states = gpd.GeoDataFrame(rows, crs=4326).dissolve(by="id", as_index=False, aggfunc="first")
    states["type"] = states["id"].map(lambda c: normalizer.by_code[c].type)

    # --- districts: spatial join representative point -> state ----------------
    districts = districts_raw.rename(columns={"shapeName": "source_name", "shapeID": "source_id"})[["source_name", "source_id", "geometry"]]
    pts = districts.copy()
    pts["geometry"] = districts.geometry.representative_point()
    joined = gpd.sjoin(pts, states[["id", "name", "geometry"]], how="left", predicate="within")
    joined = joined[~joined.index.duplicated(keep="first")]
    missing = joined["id"].isna()
    if missing.any():  # coastal slivers: fall back to nearest state polygon
        near = gpd.sjoin_nearest(pts[missing].to_crs(EQUAL_AREA), states[["id", "name", "geometry"]].to_crs(EQUAL_AREA), how="left")
        near = near[~near.index.duplicated(keep="first")]
        joined.loc[missing, "id"] = near["id"]
        joined.loc[missing, "name"] = near["name"]
    districts["state_code"] = joined["id"].values
    overrides = pd.read_csv(REF / "district_state_overrides.csv")
    for _, o in overrides.iterrows():  # enclaves the simplified ADM1 polygons do not contain
        districts.loc[districts["source_name"] == o["source_name"], "state_code"] = o["state_code"]
    districts["state_name"] = districts["state_code"].map(lambda c: normalizer.by_code[c].name)
    districts["name"] = districts["source_name"].map(ascii_name)
    districts["id"] = districts["state_code"] + "-" + districts["name"].map(slugify)
    dup = districts["id"].duplicated(keep=False)
    if dup.any():
        districts.loc[dup, "id"] = districts.loc[dup, "id"] + "-" + districts.loc[dup, "source_id"].str[-4:]

    # --- metrics in equal-area projection --------------------------------------
    for gdf in (states, districts):
        gdf["area_km2"] = (gdf.to_crs(EQUAL_AREA).geometry.area / 1e6).round(2)
        rp = gdf.geometry.representative_point()
        gdf["label_lon"] = rp.x.round(4)
        gdf["label_lat"] = rp.y.round(4)

    # --- web simplification (shared edges preserved) ------------------------------
    districts_web = coverage_simplify(districts, args.tolerance)
    states_web = coverage_simplify(states, args.tolerance)
    for gdf in (districts_web, states_web):
        gdf["geometry"] = gdf.geometry.map(round_coords)

    OUT.mkdir(parents=True, exist_ok=True)
    s_meta, d_meta = SOURCES["states"], SOURCES["districts"]
    states_web = states_web.assign(geography_version=s_meta["geography_version"], effective_year=s_meta["effective_year"])
    districts_web = districts_web.assign(geography_version=d_meta["geography_version"], effective_year=d_meta["effective_year"])

    states_web[["id", "name", "type", "area_km2", "label_lon", "label_lat", "geography_version", "effective_year", "geometry"]] \
        .to_file(OUT / "states.geojson", driver="GeoJSON", COORDINATE_PRECISION=3)
    districts_web[["id", "name", "state_code", "state_name", "area_km2", "label_lon", "label_lat", "geography_version", "effective_year", "geometry"]] \
        .to_file(OUT / "districts.geojson", driver="GeoJSON", COORDINATE_PRECISION=3)
    pd.DataFrame(districts.drop(columns="geometry")).sort_values(["state_code", "name"]).to_csv(OUT / "districts_registry.csv", index=False)
    pd.DataFrame(states.drop(columns="geometry")).sort_values("id").to_csv(OUT / "states_registry.csv", index=False)
    (OUT / "geography_manifest.json").write_text(json.dumps({
        "states": {**s_meta, "count": int(len(states))},
        "districts": {**d_meta, "count": int(len(districts))},
        "simplification": {"method": "shapely.coverage_simplify", "tolerance_deg": args.tolerance},
        "disclaimer": "Boundaries are from geoBoundaries (open, community/government-derived) and are used for statistical "
                      "aggregation only. They are not an authoritative depiction of India's external or internal boundaries; "
                      "refer to Survey of India for official maps.",
    }, indent=2))
    print(f"states: {len(states)}  districts: {len(districts)}")
    print(districts.groupby("state_code").size().to_string())
    for f in OUT.iterdir():
        print(f"{f.name:32s} {f.stat().st_size/1e6:6.2f} MB")


if __name__ == "__main__":
    main()
