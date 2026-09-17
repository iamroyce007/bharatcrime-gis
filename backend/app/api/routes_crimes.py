"""Crime statistics: records, choropleth values, trends, distribution, rankings, district profiles."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from app.analytics.metrics import safe_records
from app.api.deps import envelope, latest_year, resolve_dataset
from app.schemas.common import CategoryOut, CrimeRecordOut, Level, Metric, Page
from app.services import analytics, reference
from app.services.analytics import AnalysisUnavailable
from app.services.store import get_store

router = APIRouter(tags=["crimes"])


def _unavailable(exc: AnalysisUnavailable):
    raise HTTPException(422, str(exc))


@router.get("/categories", response_model=list[CategoryOut])
def categories():
    return reference.categories_frame().to_dict("records")


@router.get("/summary")
def summary(dataset: str = Depends(resolve_dataset)):
    return envelope(dataset, analytics.summary(dataset))


@router.get("/crimes", response_model=Page[CrimeRecordOut])
def crimes(dataset: str = Depends(resolve_dataset), year: int | None = None, state_code: str | None = None,
           district_id: str | None = None, category: str | None = None, q: str | None = None,
           page: int = Query(1, ge=1), page_size: int = Query(100, ge=1, le=1000)):
    """Paginated imported records (one row per reporting unit × year × category)."""
    df, total = get_store().raw_records(dataset, offset=(page - 1) * page_size, limit=page_size,
                                        filters={"year": year, "state_code": state_code, "district_id": district_id, "category_id": category, "q": q})
    return {"total": total, "page": page, "page_size": page_size, "items": safe_records(df)}


@router.get("/crimes/choropleth")
def choropleth(dataset: str = Depends(resolve_dataset), year: int | None = None, category: str | None = None,
               metric: Metric = "rate", level: Level = "district", state_code: str | None = None,
               breaks: str = Query("quantile", pattern="^(quantile|equal)$")):
    y = latest_year(dataset, year)
    try:
        res = analytics.choropleth(dataset, y, category, metric, level, state_code, breaks)
    except AnalysisUnavailable as exc:
        _unavailable(exc)
    return envelope(dataset, res, res["warnings"])


@router.get("/crimes/trends")
def trends(dataset: str = Depends(resolve_dataset), level: Level = "state", ids: str = "", categories: str = "",
           year_from: int | None = None, year_to: int | None = None, metric: Metric = "count"):
    if metric not in {"count", "rate", "density"}:
        raise HTTPException(422, "Trend metric must be count, rate or density.")
    id_list = tuple(i for i in ids.split(",") if i)
    cat_list = tuple(c for c in categories.split(",") if c)
    if len(id_list) * max(len(cat_list), 1) > 12:
        raise HTTPException(422, "At most 12 series per request.")
    try:
        return envelope(dataset, analytics.trends(dataset, level, id_list, cat_list, year_from, year_to, metric))
    except AnalysisUnavailable as exc:
        _unavailable(exc)


@router.get("/crimes/distribution")
def distribution(dataset: str = Depends(resolve_dataset), year_from: int | None = None, year_to: int | None = None,
                 level: Level | None = None, id: str | None = None):
    years = analytics.dataset_years(dataset)
    yf, yt = year_from or years[-1], year_to or year_from or years[-1]
    try:
        return envelope(dataset, analytics.distribution(dataset, yf, yt, level, id))
    except AnalysisUnavailable as exc:
        _unavailable(exc)


@router.get("/crimes/ranking")
def ranking(dataset: str = Depends(resolve_dataset), year: int | None = None, category: str | None = None,
            level: Level = "district", state_code: str | None = None, sort: str = "rate", order: str = Query("desc", pattern="^(asc|desc)$"),
            page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=500), q: str | None = None):
    y = latest_year(dataset, year)
    if sort == "rate" and not analytics.population_available(dataset):
        sort = "count"
    return envelope(dataset, analytics.ranking(dataset, y, category, level, state_code, sort, order, page, page_size, q))


@router.get("/district/{district_id}")
def district(district_id: str, dataset: str = Depends(resolve_dataset), year: int | None = None):
    try:
        y = latest_year(dataset, year)
        prof = analytics.district_profile(dataset, district_id, y)
    except KeyError:
        raise HTTPException(404, f"Unknown district '{district_id}'")
    return envelope(dataset, prof, [prof.get("population_note")])


@router.get("/districts/compare")
def compare(a: str, b: str, dataset: str = Depends(resolve_dataset), year: int | None = None):
    try:
        return envelope(dataset, analytics.compare_districts(dataset, a, b, latest_year(dataset, year)))
    except KeyError as exc:
        raise HTTPException(404, f"Unknown district {exc}")
