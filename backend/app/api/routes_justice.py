"""Criminal-justice outcome rates from NCRB tables 17A (police disposal), 18A (court disposal), 19A (persons arrested)."""
from __future__ import annotations

import io

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse

from app.api.deps import envelope
from app.services import justice_service
from app.services.analytics import AnalysisUnavailable
from app.services.store import get_store

router = APIRouter(prefix="/justice", tags=["justice outcomes"])


def _ds(dataset: str | None) -> str:
    try:
        return justice_service.resolve_justice_dataset(dataset)
    except AnalysisUnavailable as exc:
        raise HTTPException(404, str(exc))


@router.get("/datasets")
def datasets():
    return [{k: d.get(k) for k in ("dataset_id", "name", "kind", "provider", "notice", "justice_coverage")} for d in justice_service.justice_datasets()]


@router.get("/catalog")
def catalog(dataset: str | None = None):
    ds = _ds(dataset)
    return envelope(ds, justice_service.catalog(ds))


@router.get("/rates")
def rates(rate: str = "conviction_rate", dataset: str | None = None, year: int | None = None, category: str | None = None,
          level: str = Query("state", pattern="^(state|district)$")):
    ds = _ds(dataset)
    try:
        res = justice_service.rates(ds, rate, year, category, level)
    except AnalysisUnavailable as exc:
        raise HTTPException(422, str(exc))
    return envelope(ds, res, res["warnings"])


@router.get("/trends")
def trends(rate: str = "conviction_rate", dataset: str | None = None, ids: str = "", category: str | None = None,
           level: str = Query("state", pattern="^(state|district)$")):
    ds = _ds(dataset)
    id_list = tuple(i for i in ids.split(",") if i)
    if len(id_list) > 8:
        raise HTTPException(422, "At most 8 areas per request.")
    try:
        return envelope(ds, justice_service.trends(ds, rate, id_list, category, level))
    except AnalysisUnavailable as exc:
        raise HTTPException(422, str(exc))


@router.get("/export.csv")
def export(dataset: str | None = None, year: int | None = None, category: str | None = None,
           level: str = Query("state", pattern="^(state|district)$")):
    ds = _ds(dataset)
    meta = get_store().dataset(ds)
    try:
        df = justice_service.export_rows(ds, year, category, level)
    except AnalysisUnavailable as exc:
        raise HTTPException(422, str(exc))
    buf = io.StringIO()
    buf.write(f"# BharatCrime GIS justice outcomes — {meta['name']} ({meta['kind']}); source: {meta.get('provider')}; licence: {meta.get('license')}\n")
    if meta.get("notice"):
        buf.write(f"# {meta['notice']}\n")
    buf.write("# Rates recomputed as ratio of summed components; 'published' = NCRB published rate for comparison.\n")
    df.to_csv(buf, index=False)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="bharatcrime_justice_{ds}_{level}.csv"'})
