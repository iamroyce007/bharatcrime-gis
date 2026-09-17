#!/usr/bin/env python
"""Fetch OpenStreetMap context layers for a State/UT via the Overpass API.

    python scripts/ingestion/fetch_osm_context.py --layer hospitals --state DL
    python scripts/ingestion/fetch_osm_context.py --layer all --state KA --district-stats

Writes data/external/osm/<layer>.geojson (features are appended per state) and, with --district-stats,
data/external/osm/district_context_<STATE>.csv with per-district densities (POIs per 10 km², road km per km²)
that can be passed to import_ncrb.py --features.

OSM data © OpenStreetMap contributors, ODbL 1.0. Completeness varies between urban and rural areas, so these
are descriptive covariates only. Please respect the Overpass API usage policy (one state at a time).
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

import geopandas as gpd  # noqa: E402
import httpx  # noqa: E402
import pandas as pd  # noqa: E402
from shapely.geometry import LineString, Point  # noqa: E402

OVERPASS = "https://overpass-api.de/api/interpreter"
OUT = ROOT / "data" / "external" / "osm"
EQUAL_AREA = "ESRI:102028"

LAYERS = {
    "railway_stations": ('node["railway"="station"]', "point"),
    "metro_stations": ('node["station"="subway"];node["railway"="station"]["subway"="yes"]', "point"),
    "bus_terminals": ('node["amenity"="bus_station"];way["amenity"="bus_station"]', "point"),
    "hospitals": ('node["amenity"="hospital"];way["amenity"="hospital"]', "point"),
    "schools": ('node["amenity"="school"];way["amenity"="school"]', "point"),
    "commercial": ('way["landuse"~"commercial|retail"]', "point"),
    "roads": ('way["highway"~"motorway|trunk|primary|secondary|tertiary"]', "line"),
}


def query(bbox: tuple[float, float, float, float], selector: str, geom: str) -> gpd.GeoDataFrame:
    s, w, n, e = bbox[1], bbox[0], bbox[3], bbox[2]
    parts = "".join(f"{p}({s},{w},{n},{e});" for p in selector.split(";") if p)
    out = "out geom;" if geom == "line" else "out center;"
    q = f"[out:json][timeout:300];({parts});{out}"
    r = httpx.post(OVERPASS, data={"data": q}, timeout=360, headers={"User-Agent": "BharatCrimeGIS/1.0 (research)"})
    r.raise_for_status()
    rows = []
    for el in r.json().get("elements", []):
        tags = el.get("tags", {})
        if geom == "line" and "geometry" in el:
            g = LineString([(p["lon"], p["lat"]) for p in el["geometry"]])
        elif "lat" in el:
            g = Point(el["lon"], el["lat"])
        elif "center" in el:
            g = Point(el["center"]["lon"], el["center"]["lat"])
        else:
            continue
        rows.append({"osm_id": el["id"], "name": tags.get("name"), "kind": tags.get("highway") or tags.get("amenity") or tags.get("railway") or tags.get("landuse"), "geometry": g})
    return gpd.GeoDataFrame(rows, geometry="geometry", crs=4326)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--layer", required=True, choices=[*LAYERS, "all"])
    p.add_argument("--state", required=True, help="ISO state code, e.g. DL, KA")
    p.add_argument("--district-stats", action="store_true")
    args = p.parse_args()

    geo = ROOT / "data" / "processed" / "geography"
    districts = gpd.read_file(geo / "districts.geojson")
    districts = districts[districts["state_code"] == args.state.upper()]
    if districts.empty:
        print(f"unknown state {args.state}")
        return 1
    bbox = tuple(districts.total_bounds)
    OUT.mkdir(parents=True, exist_ok=True)
    layers = list(LAYERS) if args.layer == "all" else [args.layer]
    stats = districts[["id", "area_km2", "geometry"]].copy()
    for layer in layers:
        selector, geom = LAYERS[layer]
        print(f"overpass: {layer} in {args.state} …")
        gdf = query(bbox, selector, geom)
        gdf = gpd.clip(gdf, districts.union_all()) if len(gdf) else gdf
        path = OUT / f"{layer}.geojson"
        if path.exists() and len(gdf):
            prev = gpd.read_file(path)
            gdf = pd.concat([prev, gdf]).drop_duplicates("osm_id")
            gdf = gpd.GeoDataFrame(gdf, geometry="geometry", crs=4326)
        if len(gdf):
            gdf.to_file(path, driver="GeoJSON")
        print(f"  {len(gdf)} features → {path.relative_to(ROOT)}")
        if args.district_stats and len(gdf):
            joined = gpd.overlay(gdf.to_crs(EQUAL_AREA), districts[["id", "geometry"]].to_crs(EQUAL_AREA), how="intersection") if geom == "line" \
                else gpd.sjoin(gdf.to_crs(EQUAL_AREA), districts[["id", "geometry"]].to_crs(EQUAL_AREA), predicate="within")
            if geom == "line":
                km = joined.assign(km=joined.length / 1000).groupby("id")["km"].sum()
                stats[f"{layer}_km_per_km2"] = stats["id"].map(km).fillna(0) / stats["area_km2"]
            else:
                n = joined.groupby("id").size()
                stats[f"{layer}_per_10km2"] = stats["id"].map(n).fillna(0) / stats["area_km2"] * 10
        time.sleep(5)  # be polite to the public Overpass instance
    if args.district_stats:
        out = OUT / f"district_context_{args.state.upper()}.csv"
        stats.drop(columns=["geometry", "area_km2"]).rename(columns={"id": "district_id"}).round(5).to_csv(out, index=False)
        print(f"district context → {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
