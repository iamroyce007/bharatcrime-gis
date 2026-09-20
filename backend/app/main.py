"""BharatCrime GIS — FastAPI application."""
from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse

from app.api import routes_crimes, routes_data, routes_geo, routes_justice, routes_population, routes_spatial
from app.core.config import get_settings
from app.schemas.common import HealthOut
from app.services.store import DatasetNotFound, get_store

VERSION = "1.0.0"
settings = get_settings()
logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")
log = logging.getLogger("bharatcrime")

DISCLAIMER = ("This system analyzes reported and recorded crime data at aggregate geographic and temporal levels. It does not "
              "determine whether an individual is likely to commit a crime, does not profile individuals or communities, and "
              "should not be used as the sole basis for policing or resource-allocation decisions. Reported crime data may reflect "
              "reporting, recording, and data-collection practices in addition to underlying crime incidence.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    store = get_store()
    log.info("store=%s datasets=%s", store.backend, [d["dataset_id"] for d in store.datasets()])
    yield


app = FastAPI(
    title="BharatCrime GIS API",
    version=VERSION,
    description="Geospatial analysis of **aggregate reported crime statistics** for India.\n\n" + DISCLAIMER,
    lifespan=lifespan,
)
app.add_middleware(GZipMiddleware, minimum_size=1024)
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
                   allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def timing(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    ms = (time.perf_counter() - start) * 1000
    response.headers["Server-Timing"] = f"app;dur={ms:.1f}"
    if ms > 1500:
        log.warning("slow request %s %s %.0f ms", request.method, request.url.path, ms)
    return response


@app.exception_handler(DatasetNotFound)
async def dataset_not_found(_: Request, exc: DatasetNotFound):
    return JSONResponse(status_code=404, content={"detail": f"Unknown dataset {exc}"})


@app.get("/api/health", response_model=HealthOut, tags=["meta"])
def health():
    store = get_store()
    return {"status": "ok", "store_backend": store.backend, "datasets": len(store.datasets()), "version": VERSION}


@app.get("/api/about", tags=["meta"])
def about():
    return {"name": settings.app_name, "version": VERSION, "disclaimer": DISCLAIMER, "store_backend": get_store().backend,
            "geography": get_store().geography_manifest()}


for r in (routes_geo.router, routes_crimes.router, routes_spatial.router, routes_justice.router,
          routes_population.router, routes_data.router):
    app.include_router(r, prefix="/api")
