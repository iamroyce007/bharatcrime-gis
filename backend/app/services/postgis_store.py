"""PostgreSQL + PostGIS data store.

Aggregation happens in SQL (GROUP BY on indexed columns); geometry is simplified server-side
(ST_SimplifyPreserveTopology) and bbox queries use the GIST index via the && operator.
Vector tiles are produced with ST_AsMVT for zoom-dependent rendering.
"""
from __future__ import annotations

import json
import logging
from typing import Iterable

import geopandas as gpd
import pandas as pd
from sqlalchemy import create_engine, text

from app.core.config import Settings
from app.services.store import DataStore, DatasetNotFound

log = logging.getLogger(__name__)


def _in_clause(column: str, name: str, values: Iterable | None, params: dict) -> str:
    if values is None:
        return ""
    values = list(values)
    if not values:
        return ""
    params[name] = values
    return f" AND {column} = ANY(:{name})"


class PostGISStore(DataStore):
    backend = "postgis"

    def __init__(self, database_url: str, settings: Settings):
        self.settings = settings
        self.engine = create_engine(database_url, pool_pre_ping=True, pool_size=5, max_overflow=10)
        with self.engine.connect() as conn:
            version = conn.execute(text("SELECT postgis_full_version()")).scalar()
            has_tables = conn.execute(text("SELECT to_regclass('public.districts') IS NOT NULL")).scalar()
        if not has_tables:
            raise RuntimeError("PostGIS reachable but schema not initialised — run scripts/database/init_db.py")
        log.info("PostGIS: %s", (version or "")[:60])
        self._datasets: list[dict] | None = None
        self._geo: dict[str, gpd.GeoDataFrame] = {}
        self._geojson: dict[tuple, bytes] = {}

    def _df(self, sql: str, params: dict | None = None) -> pd.DataFrame:
        with self.engine.connect() as conn:
            return pd.read_sql(text(sql), conn, params=params or {})

    # ---- datasets ------------------------------------------------------------------------
    def refresh(self) -> None:
        self._datasets = None

    def datasets(self) -> list[dict]:
        if self._datasets is None:
            df = self._df("SELECT manifest FROM datasets ORDER BY dataset_id")
            self._datasets = [m if isinstance(m, dict) else json.loads(m) for m in df["manifest"]]
        return self._datasets

    def quality_report(self, dataset_id: str) -> dict:
        df = self._df("SELECT import_report FROM datasets WHERE dataset_id = :d", {"d": dataset_id})
        if df.empty:
            raise DatasetNotFound(dataset_id)
        r = df.iloc[0, 0]
        return r if isinstance(r, dict) else json.loads(r)

    # ---- geography -----------------------------------------------------------------------------
    def _geo_frame(self, level: str) -> gpd.GeoDataFrame:
        if level not in self._geo:
            if level == "states":
                sql = ("SELECT code AS id, name, type, area_km2, label_lon, label_lat, geography_version, effective_year, geom "
                       "FROM states ORDER BY code")
            else:
                sql = ("SELECT d.id, d.name, d.state_code, s.name AS state_name, d.area_km2, d.label_lon, d.label_lat, "
                       "d.geography_version, d.effective_year, d.geom FROM districts d JOIN states s ON s.code = d.state_code ORDER BY d.id")
            with self.engine.connect() as conn:
                gdf = gpd.read_postgis(text(sql), conn, geom_col="geom").rename_geometry("geometry")
            self._geo[level] = gdf.set_index("id", drop=False)
        return self._geo[level]

    def states_gdf(self) -> gpd.GeoDataFrame:
        return self._geo_frame("states")

    def districts_gdf(self) -> gpd.GeoDataFrame:
        return self._geo_frame("districts")

    def boundaries_geojson(self, level: str, state_code: str | None = None) -> bytes:
        key = (level, state_code)
        if key in self._geojson:
            return self._geojson[key]
        params: dict = {}
        if level == "states":
            sql = """SELECT json_build_object('type','FeatureCollection','features', coalesce(json_agg(json_build_object(
                       'type','Feature','geometry', ST_AsGeoJSON(geom, 3)::json,
                       'properties', json_build_object('id', code, 'name', name, 'type', type, 'area_km2', area_km2,
                                                       'label_lon', label_lon, 'label_lat', label_lat))), '[]'::json))
                     FROM states"""
        else:
            where = ""
            if state_code:
                where = "WHERE d.state_code = :sc"
                params["sc"] = state_code
            sql = f"""SELECT json_build_object('type','FeatureCollection','features', coalesce(json_agg(json_build_object(
                       'type','Feature','geometry', ST_AsGeoJSON(d.geom, 3)::json,
                       'properties', json_build_object('id', d.id, 'name', d.name, 'state_code', d.state_code,
                                                       'state_name', s.name, 'area_km2', d.area_km2,
                                                       'label_lon', d.label_lon, 'label_lat', d.label_lat))), '[]'::json))
                     FROM districts d JOIN states s ON s.code = d.state_code {where}"""
        with self.engine.connect() as conn:
            payload = conn.execute(text(sql), params).scalar()
        self._geojson[key] = json.dumps(payload).encode()
        return self._geojson[key]

    def geography_manifest(self) -> dict:
        path = self.settings.geography_dir / "geography_manifest.json"
        return json.loads(path.read_text()) if path.exists() else {}

    def mvt_tile(self, level: str, z: int, x: int, y: int) -> bytes | None:
        table, id_col = ("states", "code") if level == "states" else ("districts", "id")
        tolerance = max(0.0, 0.02 / (2 ** max(z - 3, 0)))
        sql = f"""
            WITH bounds AS (SELECT ST_TileEnvelope(:z, :x, :y) AS geom),
            mvtgeom AS (
              SELECT t.{id_col} AS id, t.name,
                     ST_AsMVTGeom(ST_Transform(ST_SimplifyPreserveTopology(t.geom, :tol), 3857), bounds.geom) AS geom
              FROM {table} t, bounds
              WHERE t.geom && ST_Transform(bounds.geom, 4326)
            )
            SELECT ST_AsMVT(mvtgeom.*, :layer) FROM mvtgeom"""
        with self.engine.connect() as conn:
            return conn.execute(text(sql), {"z": z, "x": x, "y": y, "tol": tolerance, "layer": level}).scalar()

    # ---- facts --------------------------------------------------------------------------------
    def records(self, dataset_id, *, years=None, state_codes=None, district_ids=None, categories=None) -> pd.DataFrame:
        params = {"ds": dataset_id}
        where = "dataset_id = :ds"
        where += _in_clause("year", "years", years, params)
        where += _in_clause("state_code", "states", state_codes, params)
        where += _in_clause("district_id", "districts", district_ids, params)
        where += _in_clause("category_id", "cats", categories, params)
        return self._df(f"""SELECT state_code, district_id, year, category_id, SUM(count)::bigint AS count
                            FROM crime_records WHERE {where}
                            GROUP BY state_code, district_id, year, category_id""", params)

    def raw_records(self, dataset_id, *, offset, limit, filters) -> tuple[pd.DataFrame, int]:
        params: dict = {"ds": dataset_id, "off": offset, "lim": limit}
        where = "dataset_id = :ds"
        for col in ("year", "state_code", "district_id", "category_id"):
            if filters.get(col) is not None:
                where += f" AND {col} = :{col}"
                params[col] = filters[col]
        if filters.get("q"):
            where += " AND unit_name ILIKE :q"
            params["q"] = f"%{filters['q']}%"
        total = int(self._df(f"SELECT COUNT(*) AS n FROM crime_records WHERE {where}", params)["n"].iloc[0])
        df = self._df(f"""SELECT state_code, district_id, unit_name, year, category_id, count, match_method
                          FROM crime_records WHERE {where} ORDER BY year, state_code, unit_name, category_id
                          OFFSET :off LIMIT :lim""", params)
        return df, total

    def population(self, dataset_id) -> pd.DataFrame:
        return self._df("SELECT district_id, year, population FROM population WHERE dataset_id = :ds", {"ds": dataset_id})

    def context_features(self, dataset_id) -> pd.DataFrame:
        long = self._df("SELECT district_id, feature, value FROM spatial_features WHERE dataset_id = :ds", {"ds": dataset_id})
        if long.empty:
            return long
        return long.pivot_table(index="district_id", columns="feature", values="value").reset_index()

    def justice_outcomes(self, dataset_id) -> pd.DataFrame:
        return self._df("""SELECT state_code, district_id, unit_name, year, category_id, measure, value, match_method
                           FROM justice_outcomes WHERE dataset_id = :ds""", {"ds": dataset_id})

    def has_justice(self, dataset_id: str) -> bool:
        return bool(self._df("SELECT EXISTS(SELECT 1 FROM justice_outcomes WHERE dataset_id = :ds) AS e", {"ds": dataset_id})["e"].iloc[0])

    def monthly(self, dataset_id) -> pd.DataFrame:
        return self._df("SELECT state_code, year, month, category_id, count FROM crime_records_monthly WHERE dataset_id = :ds",
                        {"ds": dataset_id})

    def points(self, dataset_id, *, bbox=None, years=None, categories=None, district_ids=None) -> pd.DataFrame:
        params: dict = {"ds": dataset_id}
        where = "dataset_id = :ds"
        if bbox:
            where += " AND geom && ST_MakeEnvelope(:minx, :miny, :maxx, :maxy, 4326)"
            params.update(dict(zip(["minx", "miny", "maxx", "maxy"], bbox)))
        if years:
            where += " AND EXTRACT(YEAR FROM date)::int = ANY(:years)"
            params["years"] = list(years)
        where += _in_clause("category_id", "cats", categories, params)
        where += _in_clause("district_id", "districts", district_ids, params)
        df = self._df(f"SELECT ST_X(geom) AS lon, ST_Y(geom) AS lat, date, category_id, district_id FROM crime_points WHERE {where}", params)
        if not df.empty:
            df["date"] = pd.to_datetime(df["date"])
        return df

    def has_points(self, dataset_id: str) -> bool:
        return bool(self._df("SELECT EXISTS(SELECT 1 FROM crime_points WHERE dataset_id = :ds) AS e", {"ds": dataset_id})["e"].iloc[0])

    def has_monthly(self, dataset_id: str) -> bool:
        return bool(self._df("SELECT EXISTS(SELECT 1 FROM crime_records_monthly WHERE dataset_id = :ds) AS e", {"ds": dataset_id})["e"].iloc[0])

    # ---- analysis runs ---------------------------------------------------------------------------
    def save_run(self, run: dict) -> None:
        with self.engine.begin() as conn:
            conn.execute(text("""INSERT INTO analysis_runs (run_id, kind, dataset_id, params, status, result)
                                 VALUES (:run_id, :kind, :dataset_id, CAST(:params AS json), :status, CAST(:result AS json))
                                 ON CONFLICT (run_id) DO UPDATE SET status = EXCLUDED.status, result = EXCLUDED.result"""),
                         {"run_id": run["run_id"], "kind": run["kind"], "dataset_id": run.get("dataset_id"),
                          "params": json.dumps(run.get("params", {}), default=str), "status": run.get("status", "complete"),
                          "result": json.dumps(run, default=str)})

    def get_run(self, run_id: str) -> dict | None:
        df = self._df("SELECT result FROM analysis_runs WHERE run_id = :r", {"r": run_id})
        if df.empty:
            return None
        r = df.iloc[0, 0]
        return r if isinstance(r, dict) else json.loads(r)

    def list_runs(self, kind: str | None = None) -> list[dict]:
        params: dict = {}
        where = ""
        if kind:
            where = "WHERE kind = :k"
            params["k"] = kind
        df = self._df(f"SELECT run_id, kind, created_at, dataset_id, params, status FROM analysis_runs {where} ORDER BY created_at DESC LIMIT 100", params)
        return df.to_dict("records")
