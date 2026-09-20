"""Official population reference layer: State/UT projections 2011-2036 and Census 2011 district detail.

Population is context and a rate denominator, not a crime measure. Every response carries the source,
the basis (enumeration, projection or derived estimate) and the caveats that go with it.
"""
from __future__ import annotations

import io

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse

from app.services import population
from app.services.analytics import AnalysisUnavailable

router = APIRouter(prefix="/population", tags=["population"])
Level = Query("state", pattern="^(state|district)$")


def _guard():
    try:
        return population.catalog()
    except AnalysisUnavailable as exc:
        raise HTTPException(404, str(exc))


@router.get("/catalog")
def catalog():
    """Indicators, years, sources and caveats for the population layer."""
    return _guard()


@router.get("/indicator")
def indicator(indicator: str = "persons", level: str = Level, year: int | None = None):
    """One indicator for every State/UT or district, ready to join to the map."""
    _guard()
    try:
        return population.indicator(indicator, level, year)
    except AnalysisUnavailable as exc:
        raise HTTPException(422, str(exc))


@router.get("/profile/{area_id}")
def profile(area_id: str, year: int | None = None):
    """Every indicator for one State/UT or district, with its rank among peers."""
    _guard()
    try:
        return population.profile(area_id, year)
    except AnalysisUnavailable as exc:
        raise HTTPException(404, str(exc))


@router.get("/export.csv")
def export(level: str = Level, year: int | None = None):
    cat = _guard()
    df = population.export_rows(level, year)
    buf = io.StringIO()
    buf.write("# BharatCrime GIS — official population reference layer\n")
    for src in cat["sources"]:
        buf.write(f"# source: {src['title']} — {src['publisher']} ({src['reference_date']})\n")
    buf.write(f"# licence: {cat['license']}\n")
    for caveat in cat["caveats"]:
        buf.write(f"# caveat: {caveat}\n")
    df.to_csv(buf, index=False)
    suffix = f"_{year}" if level == "state" else "_census2011"
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="bharatcrime_population_{level}{suffix}.csv"'})
