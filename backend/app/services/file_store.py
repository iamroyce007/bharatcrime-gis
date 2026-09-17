"""GeoPandas-backed data store over data/processed and data/demo dataset directories."""
from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Iterable

import geopandas as gpd
import pandas as pd

from app.core.config import Settings
from app.services.store import DataStore, DatasetNotFound

log = logging.getLogger(__name__)


def _filter(df: pd.DataFrame, col: str, values: Iterable | None) -> pd.DataFrame:
    if values is None:
        return df
    values = list(values)
    return df[df[col].isin(values)] if values else df


class FileStore(DataStore):
    backend = "files"

    def __init__(self, settings: Settings):
        self.settings = settings
        self._lock = threading.Lock()
        self._manifests: dict[str, tuple[Path, dict]] = {}
        self._frames: dict[tuple[str, str], pd.DataFrame] = {}
        self._geo: dict[str, gpd.GeoDataFrame] = {}
        self._geojson: dict[tuple, bytes] = {}
        self.refresh()

    # ---- datasets ------------------------------------------------------------------
    def refresh(self) -> None:
        with self._lock:
            self._manifests.clear()
            self._frames.clear()
            for base in self.settings.dataset_dirs:
                if not base.exists():
                    continue
                for manifest in sorted(base.glob("*/manifest.json")):
                    meta = json.loads(manifest.read_text())
                    self._manifests[meta["dataset_id"]] = (manifest.parent, meta)
            log.info("FileStore datasets: %s", list(self._manifests))

    def datasets(self) -> list[dict]:
        return [meta for _, meta in self._manifests.values()]

    def _dir(self, dataset_id: str) -> Path:
        if dataset_id not in self._manifests:
            raise DatasetNotFound(dataset_id)
        return self._manifests[dataset_id][0]

    def _frame(self, dataset_id: str, name: str, **read_kw) -> pd.DataFrame:
        key = (dataset_id, name)
        if key not in self._frames:
            path = self._dir(dataset_id) / name
            self._frames[key] = pd.read_csv(path, **read_kw) if path.exists() else pd.DataFrame()
        return self._frames[key]

    def quality_report(self, dataset_id: str) -> dict:
        path = self._dir(dataset_id) / "import_report.json"
        return json.loads(path.read_text()) if path.exists() else {}

    # ---- geography --------------------------------------------------------------------
    def _geo_frame(self, level: str) -> gpd.GeoDataFrame:
        if level not in self._geo:
            path = self.settings.geography_dir / f"{level}.geojson"
            self._geo[level] = gpd.read_file(path).set_index("id", drop=False)
        return self._geo[level]

    def states_gdf(self) -> gpd.GeoDataFrame:
        return self._geo_frame("states")

    def districts_gdf(self) -> gpd.GeoDataFrame:
        return self._geo_frame("districts")

    def boundaries_geojson(self, level: str, state_code: str | None = None) -> bytes:
        key = (level, state_code)
        if key not in self._geojson:
            gdf = self._geo_frame(level)
            if state_code and level == "districts":
                gdf = gdf[gdf["state_code"] == state_code]
            self._geojson[key] = gdf.reset_index(drop=True).to_json(drop_id=True).encode()
        return self._geojson[key]

    def geography_manifest(self) -> dict:
        path = self.settings.geography_dir / "geography_manifest.json"
        return json.loads(path.read_text()) if path.exists() else {}

    # ---- facts --------------------------------------------------------------------------
    def _records(self, dataset_id: str) -> pd.DataFrame:
        return self._frame(dataset_id, "crime_records.csv.gz", dtype={"district_id": "string", "state_code": "string"})

    def records(self, dataset_id, *, years=None, state_codes=None, district_ids=None, categories=None) -> pd.DataFrame:
        df = self._records(dataset_id)
        if df.empty:
            return pd.DataFrame(columns=["state_code", "district_id", "year", "category_id", "count"])
        df = _filter(df, "year", years)
        df = _filter(df, "state_code", state_codes)
        df = _filter(df, "district_id", district_ids)
        df = _filter(df, "category_id", categories)
        return (df.groupby(["state_code", "district_id", "year", "category_id"], dropna=False, as_index=False)["count"].sum())

    def raw_records(self, dataset_id, *, offset, limit, filters) -> tuple[pd.DataFrame, int]:
        df = self._records(dataset_id)
        for col in ("year", "state_code", "district_id", "category_id"):
            if filters.get(col) is not None:
                df = df[df[col] == filters[col]]
        if filters.get("q"):
            df = df[df["unit_name"].str.contains(filters["q"], case=False, na=False)]
        return df.iloc[offset: offset + limit], int(len(df))

    def population(self, dataset_id) -> pd.DataFrame:
        return self._frame(dataset_id, "population.csv.gz")

    def context_features(self, dataset_id) -> pd.DataFrame:
        return self._frame(dataset_id, "context_features.csv.gz")

    def justice_outcomes(self, dataset_id) -> pd.DataFrame:
        return self._frame(dataset_id, "justice_outcomes.csv.gz", dtype={"district_id": "string", "state_code": "string"})

    def monthly(self, dataset_id) -> pd.DataFrame:
        return self._frame(dataset_id, "monthly_records.csv.gz")

    def points(self, dataset_id, *, bbox=None, years=None, categories=None, district_ids=None) -> pd.DataFrame:
        df = self._frame(dataset_id, "points.csv.gz", parse_dates=["date"])
        if df.empty:
            return df
        if bbox:
            minx, miny, maxx, maxy = bbox
            df = df[(df.lon >= minx) & (df.lon <= maxx) & (df.lat >= miny) & (df.lat <= maxy)]
        if years:
            df = df[df["date"].dt.year.isin(list(years))]
        df = _filter(df, "category_id", categories)
        df = _filter(df, "district_id", district_ids)
        return df

    # ---- analysis runs ----------------------------------------------------------------------
    def save_run(self, run: dict) -> None:
        self.settings.runs_dir.mkdir(parents=True, exist_ok=True)
        (self.settings.runs_dir / f"{run['run_id']}.json").write_text(json.dumps(run, default=str))

    def get_run(self, run_id: str) -> dict | None:
        path = self.settings.runs_dir / f"{Path(run_id).name}.json"
        return json.loads(path.read_text()) if path.exists() else None

    def list_runs(self, kind: str | None = None) -> list[dict]:
        if not self.settings.runs_dir.exists():
            return []
        runs = []
        for p in sorted(self.settings.runs_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
            r = json.loads(p.read_text())
            if kind is None or r.get("kind") == kind:
                runs.append({k: r.get(k) for k in ("run_id", "kind", "created_at", "dataset_id", "params", "status")})
        return runs
