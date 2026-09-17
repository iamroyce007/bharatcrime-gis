from __future__ import annotations

from fastapi import HTTPException, Query

from app.core.config import get_settings
from app.services import analytics
from app.services.store import DatasetNotFound, get_store


def resolve_dataset(dataset: str | None = Query(None, description="dataset id; defaults to official > uploaded > demo")) -> str:
    store = get_store()
    ds = dataset or store.default_dataset_id(get_settings().default_dataset)
    if ds is None:
        raise HTTPException(404, "No datasets are available. Run scripts/processing/generate_demo_data.py or import NCRB data.")
    try:
        store.dataset(ds)
    except DatasetNotFound:
        raise HTTPException(404, f"Unknown dataset '{ds}'")
    return ds


def envelope(dataset_id: str, data, warnings: list[str] | None = None) -> dict:
    return {"dataset": analytics.dataset_envelope(dataset_id), "data": data, "warnings": [w for w in (warnings or []) if w]}


def latest_year(dataset_id: str, year: int | None) -> int:
    years = analytics.dataset_years(dataset_id)
    if not years:
        raise HTTPException(404, "Dataset has no district-level records.")
    if year is None:
        return years[-1]
    if year not in years:
        raise HTTPException(422, f"Year {year} not in dataset (available {years[0]}–{years[-1]}).")
    return year
