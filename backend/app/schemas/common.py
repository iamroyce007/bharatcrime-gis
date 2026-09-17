"""Pydantic request/response schemas."""
from __future__ import annotations

from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")

Metric = Literal["count", "rate", "yoy", "share", "density"]
Level = Literal["state", "district"]


class DatasetRef(BaseModel):
    id: str
    name: str
    kind: Literal["official", "uploaded", "demo"]
    notice: str | None = None


class Envelope(BaseModel, Generic[T]):
    """Every analytical response names the dataset it came from, so demo data can always be labelled."""
    dataset: DatasetRef
    data: T
    warnings: list[str] = Field(default_factory=list)


class Page(BaseModel, Generic[T]):
    total: int
    page: int
    page_size: int
    items: list[T]


class DatasetOut(BaseModel):
    dataset_id: str
    name: str
    kind: Literal["official", "uploaded", "demo"]
    provider: str | None = None
    source_url: str | None = None
    license: str | None = None
    description: str | None = None
    geographic_level: str | None = None
    limitations: list[str] = Field(default_factory=list)
    notice: str | None = None
    imported_at: str | None = None
    coverage: dict[str, Any] = Field(default_factory=dict)
    files: list[str] = Field(default_factory=list)


class StateOut(BaseModel):
    id: str
    name: str
    type: str
    area_km2: float
    label_lon: float
    label_lat: float


class DistrictOut(BaseModel):
    id: str
    name: str
    state_code: str
    state_name: str
    area_km2: float
    label_lon: float
    label_lat: float
    geography_version: str | None = None
    effective_year: int | None = None


class CategoryOut(BaseModel):
    id: str
    label: str
    group: str
    ipc: str | None = None


class CrimeRecordOut(BaseModel):
    state_code: str
    district_id: str | None
    unit_name: str
    year: int
    category_id: str
    count: int
    match_method: str


class SearchHit(BaseModel):
    id: str
    name: str
    level: Level
    state_code: str
    state_name: str | None = None
    bbox: list[float] | None = None


class MLTrainRequest(BaseModel):
    dataset: str | None = None
    category: str | None = Field(None, description="crime category id, or null for all categories")
    models: list[Literal["naive", "poisson", "random_forest", "xgboost"]] = ["naive", "poisson", "random_forest", "xgboost"]
    compute_shap: bool = True


class HealthOut(BaseModel):
    status: str
    store_backend: str
    datasets: int
    version: str
