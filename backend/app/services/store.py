"""Data-store abstraction.

Two interchangeable implementations serve identical, *already aggregated* frames to the analytics layer:

  * PostGISStore — production path: PostgreSQL + PostGIS, server-side GROUP BY, spatial indexes, MVT tiles.
  * FileStore    — zero-dependency path: GeoPandas over the processed dataset directories.

Analytics never touch raw files or SQL directly, which keeps statistics identical across backends.
Datasets are always addressed explicitly by id: official, uploaded and demo data are never mixed.
"""
from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from typing import Iterable

import geopandas as gpd
import pandas as pd

log = logging.getLogger(__name__)


class DatasetNotFound(KeyError):
    pass


class DataStore(ABC):
    backend: str = "abstract"

    # ---- datasets ----------------------------------------------------------------
    @abstractmethod
    def datasets(self) -> list[dict]: ...

    def dataset(self, dataset_id: str) -> dict:
        for d in self.datasets():
            if d["dataset_id"] == dataset_id:
                return d
        raise DatasetNotFound(dataset_id)

    def default_dataset_id(self, preferred: str | None = None) -> str | None:
        ds = self.datasets()
        if preferred and any(d["dataset_id"] == preferred for d in ds):
            return preferred
        # datasets with crime records first (justice-only datasets cannot drive the crime maps),
        # then official data, uploads, demo last
        order = {"official": 0, "uploaded": 1, "demo": 2}
        ds = sorted(ds, key=lambda d: (not (d.get("coverage") or {}).get("records_accepted"), order.get(d["kind"], 3), d["dataset_id"]))
        return ds[0]["dataset_id"] if ds else None

    @abstractmethod
    def quality_report(self, dataset_id: str) -> dict: ...

    @abstractmethod
    def refresh(self) -> None: ...

    # ---- geography ---------------------------------------------------------------
    @abstractmethod
    def states_gdf(self) -> gpd.GeoDataFrame: ...

    @abstractmethod
    def districts_gdf(self) -> gpd.GeoDataFrame: ...

    @abstractmethod
    def boundaries_geojson(self, level: str, state_code: str | None = None) -> bytes: ...

    def geography_manifest(self) -> dict:
        return {}

    # ---- facts -------------------------------------------------------------------
    @abstractmethod
    def records(self, dataset_id: str, *, years: Iterable[int] | None = None, state_codes: Iterable[str] | None = None,
                district_ids: Iterable[str] | None = None, categories: Iterable[str] | None = None) -> pd.DataFrame:
        """Aggregated [state_code, district_id, year, category_id, count]; district_id is NaN for non-territorial units."""

    @abstractmethod
    def raw_records(self, dataset_id: str, *, offset: int, limit: int, filters: dict) -> tuple[pd.DataFrame, int]: ...

    @abstractmethod
    def population(self, dataset_id: str) -> pd.DataFrame:
        """[district_id, year, population]; year may be NaN (static denominator)."""

    @abstractmethod
    def context_features(self, dataset_id: str) -> pd.DataFrame: ...

    @abstractmethod
    def monthly(self, dataset_id: str) -> pd.DataFrame: ...

    @abstractmethod
    def points(self, dataset_id: str, *, bbox: tuple[float, float, float, float] | None = None,
               years: Iterable[int] | None = None, categories: Iterable[str] | None = None,
               district_ids: Iterable[str] | None = None) -> pd.DataFrame: ...

    @abstractmethod
    def justice_outcomes(self, dataset_id: str) -> pd.DataFrame:
        """[state_code, district_id, unit_name, year, category_id, measure, value, match_method] (counts + published rates)."""

    def has_justice(self, dataset_id: str) -> bool:
        return "justice_outcomes.csv.gz" in self.dataset(dataset_id).get("files", [])

    def has_points(self, dataset_id: str) -> bool:
        return "points.csv.gz" in self.dataset(dataset_id).get("files", [])

    def has_monthly(self, dataset_id: str) -> bool:
        return "monthly_records.csv.gz" in self.dataset(dataset_id).get("files", [])

    # ---- analysis runs -------------------------------------------------------------
    @abstractmethod
    def save_run(self, run: dict) -> None: ...

    @abstractmethod
    def get_run(self, run_id: str) -> dict | None: ...

    @abstractmethod
    def list_runs(self, kind: str | None = None) -> list[dict]: ...

    def mvt_tile(self, level: str, z: int, x: int, y: int) -> bytes | None:
        return None


_store: DataStore | None = None


def build_store() -> DataStore:
    from app.core.config import get_settings
    from app.services.file_store import FileStore

    settings = get_settings()
    if settings.store_backend in {"auto", "postgis"} and settings.database_url:
        try:
            from app.services.postgis_store import PostGISStore

            store = PostGISStore(settings.database_url, settings)
            log.info("Using PostGIS store")
            return store
        except Exception as exc:  # noqa: BLE001
            if settings.store_backend == "postgis":
                raise
            log.warning("PostGIS unavailable (%s) — falling back to file store", exc)
    log.info("Using file store at %s", settings.data_dir)
    return FileStore(settings)


def get_store() -> DataStore:
    global _store
    if _store is None:
        _store = build_store()
    return _store


def set_store(store: DataStore | None) -> None:
    global _store
    _store = store
