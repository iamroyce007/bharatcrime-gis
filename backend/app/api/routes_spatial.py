"""Spatial statistics, clustering, temporal analysis and relationships."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import envelope, latest_year, resolve_dataset
from app.services import analytics
from app.services.analytics import AnalysisUnavailable

router = APIRouter(tags=["spatial analysis"])


def _bbox(bbox: str | None):
    if not bbox:
        return None
    try:
        parts = tuple(float(v) for v in bbox.split(","))
        assert len(parts) == 4 and parts[0] < parts[2] and parts[1] < parts[3]
        return parts
    except Exception:  # noqa: BLE001
        raise HTTPException(422, "bbox must be minLon,minLat,maxLon,maxLat")


def _years(years: str | None):
    return tuple(int(y) for y in years.split(",") if y) if years else None


@router.get("/hotspots")
def hotspots(dataset: str = Depends(resolve_dataset), year: int | None = None, category: str | None = None,
             metric: str = Query("rate", pattern="^(rate|count|density)$"), method: str = Query("gistar", pattern="^(gistar|lisa)$"),
             fdr: bool = True):
    y = latest_year(dataset, year)
    try:
        if method == "lisa":
            return envelope(dataset, analytics.local_moran(dataset, y, category, metric))
        res = analytics.hotspots_gistar(dataset, y, category, metric, fdr)
        return envelope(dataset, res, res["notes"])
    except AnalysisUnavailable as exc:
        raise HTTPException(422, str(exc))


@router.get("/hotspots/kde")
def kde(dataset: str = Depends(resolve_dataset), years: str | None = None, category: str | None = None,
        bbox: str | None = None, bandwidth_m: float | None = Query(None, gt=50, lt=50000), district_id: str | None = None):
    res = analytics.kde_surface(dataset, _years(years), category, _bbox(bbox), bandwidth_m, district_id)
    return envelope(dataset, res, [res.get("message")])


@router.get("/points/coverage")
def points_coverage(dataset: str = Depends(resolve_dataset)):
    return envelope(dataset, analytics.point_coverage(dataset))


@router.get("/spatial/morans-i")
def morans(dataset: str = Depends(resolve_dataset), category: str | None = None, metric: str = Query("rate", pattern="^(rate|count|density)$")):
    try:
        return envelope(dataset, analytics.morans_i_series(dataset, category, metric))
    except AnalysisUnavailable as exc:
        raise HTTPException(422, str(exc))


@router.get("/clusters")
def clusters(dataset: str = Depends(resolve_dataset), year: int | None = None, method: str = Query("kmeans", pattern="^(kmeans|dbscan|hdbscan)$"),
             k: int | None = Query(None, ge=2, le=12), eps: float | None = Query(None, gt=0), min_samples: int = Query(8, ge=2),
             min_cluster_size: int = Query(15, ge=3), include_context: bool = True, category: str | None = None):
    y = latest_year(dataset, year)
    try:
        return envelope(dataset, analytics.district_clusters(dataset, y, method, k, eps, min_samples, min_cluster_size, include_context, category))
    except AnalysisUnavailable as exc:
        raise HTTPException(422, str(exc))


@router.get("/clusters/points")
def cluster_points(dataset: str = Depends(resolve_dataset), years: str | None = None, category: str | None = None,
                   district_id: str | None = None, eps_m: float = Query(600, ge=50, le=10000), min_samples: int = Query(20, ge=3)):
    return envelope(dataset, analytics.point_clusters(dataset, _years(years), category, district_id, eps_m, min_samples))


@router.get("/temporal/monthly")
def monthly(dataset: str = Depends(resolve_dataset), state_code: str | None = None, category: str | None = None):
    return envelope(dataset, analytics.monthly_analysis(dataset, state_code, category))


@router.get("/temporal/weekday")
def weekday(dataset: str = Depends(resolve_dataset), category: str | None = None, district_id: str | None = None, years: str | None = None):
    return envelope(dataset, analytics.weekday_analysis(dataset, category, district_id, _years(years)))


@router.get("/spatial-analysis/variables")
def variables(dataset: str = Depends(resolve_dataset)):
    return envelope(dataset, analytics.relationship_variables(dataset))


@router.get("/spatial-analysis")
def spatial_analysis(dataset: str = Depends(resolve_dataset), variable: str = "population_density", year: int | None = None,
                     category: str | None = None, response: str = Query("rate", pattern="^(rate|count|density)$")):
    y = latest_year(dataset, year)
    try:
        return envelope(dataset, analytics.relationship(dataset, y, category, variable, response))
    except AnalysisUnavailable as exc:
        raise HTTPException(422, str(exc))
