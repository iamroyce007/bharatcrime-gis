"""Datasets, uploads, data quality, context layers, ML and exports."""
from __future__ import annotations

import io
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from app.api.deps import envelope, latest_year, resolve_dataset
from app.core.cache import clear_all_caches
from app.core.config import get_settings
from app.ml.models import xgboost_status
from app.ml.pipeline import run_ml
from app.schemas.common import DatasetOut, MLTrainRequest
from app.services import analytics
from app.services.analytics import AnalysisUnavailable
from app.services.importer import DatasetMeta, import_crime_table, read_table, write_dataset
from app.services.store import get_store

router = APIRouter()


# ---- datasets --------------------------------------------------------------------------------
@router.get("/datasets", response_model=list[DatasetOut], tags=["datasets"])
def datasets():
    """Listed in the order the app should prefer them, so the client can take the first one.

    A justice-only dataset carries no crime records and cannot drive the crime maps, so it never
    leads the list even though it is official — otherwise the dashboard opens on an empty panel.
    """
    store = get_store()
    ds = store.datasets()
    order = {"official": 0, "uploaded": 1, "demo": 2}
    return sorted(ds, key=lambda d: (not (d.get("coverage") or {}).get("records_accepted"),
                                     order.get(d["kind"], 3), d["dataset_id"]))


@router.get("/datasets/{dataset_id}", response_model=DatasetOut, tags=["datasets"])
def dataset(dataset_id: str):
    try:
        return get_store().dataset(dataset_id)
    except KeyError:
        raise HTTPException(404, "Unknown dataset")


@router.post("/datasets/upload", tags=["datasets"])
async def upload(file: UploadFile = File(...), name: str = Form(...), provider: str = Form("User upload"),
                 source_url: str | None = Form(None), license: str | None = Form(None)):
    """Upload an aggregate crime table (CSV/XLSX). It is validated with the same importer as the CLI and stored as
    kind='uploaded' — never merged into official or demo datasets."""
    settings = get_settings()
    if get_store().backend != "files":
        raise HTTPException(501, "Uploads through the API are supported by the file backend; use scripts/ingestion/import_ncrb.py --to-postgis.")
    content = await file.read()
    if len(content) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"File larger than {settings.max_upload_mb} MB")
    suffix = Path(file.filename or "upload.csv").suffix.lower()
    if suffix not in {".csv", ".xlsx", ".xls"}:
        raise HTTPException(415, "Only CSV or Excel files are accepted")
    try:
        raw = pd.read_csv(io.BytesIO(content)) if suffix == ".csv" else pd.read_excel(io.BytesIO(content))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(422, f"Could not parse file: {exc}")
    result = await run_in_threadpool(import_crime_table, raw)
    if result.records.empty:
        return {"status": "rejected", "report": result.report}
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40] or "upload"
    dataset_id = f"uploaded_{slug}_{datetime.now(timezone.utc):%Y%m%d%H%M%S}"
    meta = DatasetMeta(dataset_id=dataset_id, name=name, kind="uploaded", provider=provider, source_url=source_url, license=license,
                       description="User-uploaded aggregate table. Provenance as stated by the uploader; not verified.",
                       limitations=["Uploaded data are not verified against official sources."])
    write_dataset(settings.uploads_dir / dataset_id, meta, result, source_files=[file.filename or "upload"])
    get_store().refresh()
    clear_all_caches()
    return {"status": "imported", "dataset_id": dataset_id, "report": result.report}


@router.get("/data-quality", tags=["datasets"])
def data_quality(dataset: str = Depends(resolve_dataset)):
    q = analytics.data_quality(dataset)
    return envelope(dataset, q, q["warnings"])


# ---- context layers ------------------------------------------------------------------------------
OSM_LAYERS = [
    ("roads", "Road network", "line"), ("railway_stations", "Railway stations", "point"), ("metro_stations", "Metro stations", "point"),
    ("bus_terminals", "Bus terminals", "point"), ("hospitals", "Hospitals", "point"), ("schools", "Schools", "point"),
    ("commercial", "Commercial areas", "polygon"),
]
RASTER_LAYERS = [("lulc", "Land-use / land-cover", "raster"), ("nightlights", "Night-time lights (VIIRS)", "raster")]


@router.get("/layers", tags=["context layers"])
def layers(dataset: str = Depends(resolve_dataset)):
    settings = get_settings()
    osm_dir = settings.data_dir / "external" / "osm"
    ctx_vars = analytics.relationship_variables(dataset)
    out = {
        "district_variables": ctx_vars,
        "vector": [{"id": lid, "label": label, "geometry": geom,
                    "available": (osm_dir / f"{lid}.geojson").exists(),
                    "source": "OpenStreetMap contributors (ODbL)",
                    "how_to_import": f"python scripts/ingestion/fetch_osm_context.py --layer {lid} --state <STATE_CODE>"}
                   for lid, label, geom in OSM_LAYERS],
        "raster": [{"id": lid, "label": label, "geometry": geom, "available": False,
                    "how_to_import": "See docs: research extension (Rasterio zonal statistics)."} for lid, label, geom in RASTER_LAYERS],
        "note": "Context layers are descriptive covariates. Their presence near recorded incidents does not show that they cause crime.",
    }
    return envelope(dataset, out)


@router.get("/layers/{layer_id}", tags=["context layers"])
def layer_features(layer_id: str, bbox: str = Query(..., description="minLon,minLat,maxLon,maxLat"), limit: int = Query(5000, le=20000)):
    if layer_id not in {lid for lid, _, _ in OSM_LAYERS}:
        raise HTTPException(404, "Unknown layer")
    path = get_settings().data_dir / "external" / "osm" / f"{layer_id}.geojson"
    if not path.exists():
        raise HTTPException(404, f"Layer '{layer_id}' has not been imported.")
    import geopandas as gpd

    try:
        minx, miny, maxx, maxy = (float(v) for v in bbox.split(","))
    except ValueError:
        raise HTTPException(422, "bbox must be minLon,minLat,maxLon,maxLat")
    gdf = gpd.read_file(path, bbox=(minx, miny, maxx, maxy)).head(limit)
    return json.loads(gdf.to_json())


# ---- ML ---------------------------------------------------------------------------------------------------
@router.get("/ml/status", tags=["machine learning"])
def ml_status(dataset: str = Depends(resolve_dataset)):
    years = analytics.dataset_years(dataset)
    return envelope(dataset, {
        "years_available": years, "xgboost": xgboost_status(),
        "min_years_required": 5,
        "available": len(years) >= 5,
        "message": None if len(years) >= 5 else "ML analysis is unavailable: at least 5 consecutive years are needed (2 for lag features, "
                                                    "≥1 training, 1 validation, 1 test).",
    })


@router.post("/ml/train", tags=["machine learning"])
async def ml_train(req: MLTrainRequest):
    ds = resolve_dataset(req.dataset)
    store = get_store()
    models = [m for m in req.models if m != "xgboost" or xgboost_status()["available"]]
    skipped = [m for m in req.models if m not in models]
    rec = store.records(ds, categories=[req.category] if req.category else None)
    rec = rec[rec["district_id"].notna()]
    area = analytics.district_lookup()["area_km2"]
    run = await run_in_threadpool(
        run_ml, dataset_id=ds, category=req.category, records=rec, population=store.population(ds), area=area,
        context=store.context_features(ds), weights=analytics.district_weights(), model_names=models, compute_shap=req.compute_shap)
    if skipped:
        run.setdefault("warnings", []).append(f"Skipped models: {skipped} ({xgboost_status()['message']})")
    names = analytics.district_lookup()["name"]
    for row in run.get("test_predictions", []):
        row["name"] = names.get(row["district_id"], row["district_id"])
    store.save_run(run)
    return envelope(ds, run, run.get("warnings", []))


@router.get("/ml/results", tags=["machine learning"])
def ml_results(run_id: str | None = None, dataset: str | None = None):
    store = get_store()
    if run_id:
        run = store.get_run(run_id)
        if not run:
            raise HTTPException(404, "Unknown run")
        return envelope(run["dataset_id"], run)
    runs = store.list_runs("ml")
    if dataset:
        runs = [r for r in runs if r.get("dataset_id") == dataset]
    return {"runs": runs}


# ---- exports -----------------------------------------------------------------------------------------------
@router.get("/export/csv", tags=["export"])
def export_csv(dataset: str = Depends(resolve_dataset), year: int | None = None, category: str | None = None,
               level: str = Query("district", pattern="^(state|district)$"), state_code: str | None = None):
    y = latest_year(dataset, year)
    table = analytics.ranking(dataset, y, category, level, state_code, "name", "asc", 1, 100000)
    df = pd.DataFrame(table["rows"])
    meta = get_store().dataset(dataset)
    buf = io.StringIO()
    buf.write(f"# BharatCrime GIS export — dataset: {meta['name']} ({meta['kind']})\n")
    if meta.get("notice"):
        buf.write(f"# {meta['notice']}\n")
    buf.write(f"# year={y} category={category or 'all'} level={level}; rate = cases per 100,000 population; empty = not available\n")
    df.to_csv(buf, index=False)
    fname = f"bharatcrime_{dataset}_{level}_{y}_{category or 'all'}.csv"
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{fname}"'})


@router.get("/export/geojson", tags=["export"])
def export_geojson(dataset: str = Depends(resolve_dataset), year: int | None = None, category: str | None = None,
                   metric: str = "rate", level: str = Query("district", pattern="^(state|district)$")):
    y = latest_year(dataset, year)
    try:
        res = analytics.choropleth(dataset, y, category, metric, level, None, "quantile")
    except AnalysisUnavailable as exc:
        raise HTTPException(422, str(exc))
    gdf = (get_store().districts_gdf() if level == "district" else get_store().states_gdf()).copy()
    vals = pd.DataFrame(res["values"]).set_index("id")
    gdf = gdf.join(vals[["value", "count", "rate", "population"]], how="left")
    meta = get_store().dataset(dataset)
    fc = json.loads(gdf.reset_index(drop=True).to_json(drop_id=True))
    fc["metadata"] = {"dataset": meta["dataset_id"], "kind": meta["kind"], "notice": meta.get("notice"), "year": y,
                      "category": category or "all", "metric": metric, "boundaries": get_store().geography_manifest().get("disclaimer")}
    fname = f"bharatcrime_{dataset}_{level}_{y}_{metric}.geojson"
    return StreamingResponse(iter([json.dumps(fc)]), media_type="application/geo+json", headers={"Content-Disposition": f'attachment; filename="{fname}"'})
