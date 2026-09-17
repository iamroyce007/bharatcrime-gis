#!/usr/bin/env python
"""Load geography, reference tables and dataset directories into PostGIS.

    python scripts/database/load_postgis.py                      # geography + every dataset found
    python scripts/database/load_postgis.py --if-empty           # only when the database has no datasets (docker entrypoint)
    python scripts/database/load_postgis.py --dataset data/processed/datasets/ncrb_2001_2012
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

import geopandas as gpd  # noqa: E402
import pandas as pd  # noqa: E402
from shapely.geometry import MultiPolygon, Polygon  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.gis.normalization import load_district_aliases  # noqa: E402
from app.services import reference  # noqa: E402


def to_multi(g):
    return MultiPolygon([g]) if isinstance(g, Polygon) else g


def load_geography(engine, settings) -> None:
    geo_dir = settings.geography_dir
    manifest = json.loads((geo_dir / "geography_manifest.json").read_text())
    states = gpd.read_file(geo_dir / "states.geojson")
    districts = gpd.read_file(geo_dir / "districts.geojson")
    registry = pd.read_csv(geo_dir / "districts_registry.csv")[["id", "source_name"]]
    districts = districts.merge(registry, on="id", how="left")
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE states, districts, name_aliases, crime_categories RESTART IDENTITY CASCADE"))
    states = states.rename(columns={"id": "code"}).assign(source=manifest["states"]["source"])
    states["geometry"] = states.geometry.map(to_multi)
    states.rename_geometry("geom").to_postgis("states", engine, if_exists="append", index=False)
    districts = districts.drop(columns=["state_name"]).assign(source=manifest["districts"]["source"])
    districts["geometry"] = districts.geometry.map(to_multi)
    districts.rename_geometry("geom").to_postgis("districts", engine, if_exists="append", index=False)

    reference.categories_frame().to_sql("crime_categories", engine, if_exists="append", index=False)
    aliases = [{"level": "district", "state_code": a["state_code"], "alias": a["alias"], "target_id": a["district_id"], "note": a.get("note")}
               for a in load_district_aliases(settings.reference_dir / "district_aliases.csv")]
    for s in reference.state_normalizer().states:
        aliases += [{"level": "state", "state_code": None, "alias": a, "target_id": s.code, "note": None} for a in s.aliases]
    pd.DataFrame(aliases).to_sql("name_aliases", engine, if_exists="append", index=False)
    with engine.begin() as conn:
        conn.execute(text("ANALYZE states; ANALYZE districts;"))
    print(f"geography: {len(states)} states, {len(districts)} districts, {len(aliases)} aliases")


def load_dataset(engine, dataset_dir: Path) -> None:
    manifest = json.loads((dataset_dir / "manifest.json").read_text())
    report_path = dataset_dir / "import_report.json"
    report = json.loads(report_path.read_text()) if report_path.exists() else {}
    ds = manifest["dataset_id"]
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM datasets WHERE dataset_id = :d"), {"d": ds})
        conn.execute(text("""INSERT INTO datasets (dataset_id, name, kind, provider, source_url, license, description, notice, manifest, import_report)
                             VALUES (:dataset_id, :name, :kind, :provider, :source_url, :license, :description, :notice,
                                     CAST(:manifest AS json), CAST(:report AS json))"""),
                     {**{k: manifest.get(k) for k in ["dataset_id", "name", "kind", "provider", "source_url", "license", "description", "notice"]},
                      "manifest": json.dumps(manifest), "report": json.dumps(report)})

    def read(name):
        p = dataset_dir / name
        return pd.read_csv(p) if p.exists() else None

    rec = read("crime_records.csv.gz")
    if rec is not None and len(rec):
        rec.assign(dataset_id=ds).to_sql("crime_records", engine, if_exists="append", index=False, chunksize=20000, method="multi")
    pop = read("population.csv.gz")
    if pop is not None:
        pop.assign(dataset_id=ds, source=manifest.get("provider")).to_sql("population", engine, if_exists="append", index=False, chunksize=20000, method="multi")
    ctx = read("context_features.csv.gz")
    if ctx is not None:
        long = ctx.melt(id_vars=["district_id"], var_name="feature", value_name="value").dropna()
        long.assign(dataset_id=ds, source=manifest.get("provider")).to_sql("spatial_features", engine, if_exists="append", index=False, chunksize=20000, method="multi")
    jus = read("justice_outcomes.csv.gz")
    if jus is not None:
        jus.assign(dataset_id=ds).to_sql("justice_outcomes", engine, if_exists="append", index=False, chunksize=20000, method="multi")
    mon = read("monthly_records.csv.gz")
    if mon is not None:
        mon.assign(dataset_id=ds).to_sql("crime_records_monthly", engine, if_exists="append", index=False, chunksize=20000, method="multi")
    pts = read("points.csv.gz")
    if pts is not None:
        g = gpd.GeoDataFrame(pts.drop(columns=["lon", "lat"]).assign(dataset_id=ds),
                             geometry=gpd.points_from_xy(pts.lon, pts.lat), crs=4326).rename_geometry("geom")
        g["date"] = pd.to_datetime(g["date"]).dt.date
        g.to_postgis("crime_points", engine, if_exists="append", index=False, chunksize=20000)
    with engine.begin() as conn:
        conn.execute(text("ANALYZE crime_records; ANALYZE crime_points;"))
    print(f"dataset {ds} ({manifest['kind']}): {0 if rec is None else len(rec):,} crime records, {0 if jus is None else len(jus):,} justice values")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, action="append", help="dataset directory (repeatable)")
    parser.add_argument("--if-empty", action="store_true")
    parser.add_argument("--skip-geography", action="store_true")
    args = parser.parse_args()
    settings = get_settings()
    url = os.environ.get("BCG_DATABASE_URL") or settings.database_url
    engine = create_engine(url)
    if args.if_empty:
        with engine.connect() as conn:
            if conn.execute(text("SELECT COUNT(*) FROM datasets")).scalar():
                print("database already populated — skipping load")
                return
    if not args.skip_geography:
        load_geography(engine, settings)
    dirs = args.dataset or [m.parent for base in settings.dataset_dirs if base.exists() for m in sorted(base.glob("*/manifest.json"))]
    for d in dirs:
        load_dataset(engine, Path(d))


if __name__ == "__main__":
    main()
