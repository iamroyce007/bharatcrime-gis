"""SQLAlchemy + GeoAlchemy2 models for the PostGIS schema.

Geometry is stored in EPSG:4326 (`geometry`) with GIST indexes; area/distance calculations cast to
`geography` or transform to an equal-area projection in SQL. Every fact row carries `dataset_id`
so official, uploaded and demo data can never be silently mixed.
"""
from __future__ import annotations

from datetime import datetime

from geoalchemy2 import Geometry
from sqlalchemy import (JSON, BigInteger, Date, DateTime, Float, ForeignKey, Index, Integer, SmallInteger, String, Text,
                        UniqueConstraint, func)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Dataset(Base):
    __tablename__ = "datasets"
    dataset_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    kind: Mapped[str] = mapped_column(String(16), index=True)  # official | uploaded | demo
    provider: Mapped[str | None] = mapped_column(String(255))
    source_url: Mapped[str | None] = mapped_column(Text)
    license: Mapped[str | None] = mapped_column(String(128))
    description: Mapped[str | None] = mapped_column(Text)
    notice: Mapped[str | None] = mapped_column(Text)
    manifest: Mapped[dict] = mapped_column(JSON)
    import_report: Mapped[dict] = mapped_column(JSON)
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class State(Base):
    __tablename__ = "states"
    code: Mapped[str] = mapped_column(String(4), primary_key=True)
    name: Mapped[str] = mapped_column(String(128), unique=True)
    type: Mapped[str] = mapped_column(String(8))
    area_km2: Mapped[float] = mapped_column(Float)
    label_lon: Mapped[float] = mapped_column(Float)
    label_lat: Mapped[float] = mapped_column(Float)
    geography_version: Mapped[str] = mapped_column(String(64))
    effective_year: Mapped[int] = mapped_column(SmallInteger)
    source: Mapped[str | None] = mapped_column(Text)
    geom = mapped_column(Geometry("MULTIPOLYGON", srid=4326, spatial_index=True))


class District(Base):
    __tablename__ = "districts"
    id: Mapped[str] = mapped_column(String(96), primary_key=True)
    name: Mapped[str] = mapped_column(String(128), index=True)
    source_name: Mapped[str] = mapped_column(String(128))
    state_code: Mapped[str] = mapped_column(ForeignKey("states.code"), index=True)
    area_km2: Mapped[float] = mapped_column(Float)
    label_lon: Mapped[float] = mapped_column(Float)
    label_lat: Mapped[float] = mapped_column(Float)
    geography_version: Mapped[str] = mapped_column(String(64))
    effective_year: Mapped[int] = mapped_column(SmallInteger)
    source: Mapped[str | None] = mapped_column(Text)
    geom = mapped_column(Geometry("MULTIPOLYGON", srid=4326, spatial_index=True))


class NameAlias(Base):
    __tablename__ = "name_aliases"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    level: Mapped[str] = mapped_column(String(16))  # state | district
    state_code: Mapped[str | None] = mapped_column(String(4))
    alias: Mapped[str] = mapped_column(String(128), index=True)
    target_id: Mapped[str] = mapped_column(String(96))
    note: Mapped[str | None] = mapped_column(Text)


class CrimeCategory(Base):
    __tablename__ = "crime_categories"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    label: Mapped[str] = mapped_column(String(128))
    group: Mapped[str] = mapped_column(String(64))
    ipc: Mapped[str | None] = mapped_column(String(64))


class CrimeRecord(Base):
    __tablename__ = "crime_records"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.dataset_id", ondelete="CASCADE"))
    state_code: Mapped[str] = mapped_column(ForeignKey("states.code"))
    district_id: Mapped[str | None] = mapped_column(ForeignKey("districts.id"))
    unit_name: Mapped[str] = mapped_column(String(128))
    year: Mapped[int] = mapped_column(SmallInteger)
    category_id: Mapped[str] = mapped_column(ForeignKey("crime_categories.id"))
    count: Mapped[int] = mapped_column(Integer)
    match_method: Mapped[str] = mapped_column(String(24))
    __table_args__ = (
        UniqueConstraint("dataset_id", "state_code", "unit_name", "year", "category_id", name="uq_record_unit"),
        Index("ix_records_ds_year_cat", "dataset_id", "year", "category_id"),
        Index("ix_records_ds_district", "dataset_id", "district_id"),
    )


class JusticeOutcome(Base):
    """NCRB criminal-justice outcome counts (tables 17A/18A/19A) and published rates used for validation.
    `category_id` is '__total__' for all-IPC totals. Aggregate units only."""
    __tablename__ = "justice_outcomes"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.dataset_id", ondelete="CASCADE"))
    state_code: Mapped[str] = mapped_column(ForeignKey("states.code"))
    district_id: Mapped[str | None] = mapped_column(ForeignKey("districts.id"))
    unit_name: Mapped[str] = mapped_column(String(128))
    year: Mapped[int] = mapped_column(SmallInteger)
    category_id: Mapped[str] = mapped_column(String(64))
    measure: Mapped[str] = mapped_column(String(64))
    value: Mapped[float] = mapped_column(Float)
    match_method: Mapped[str] = mapped_column(String(24))
    __table_args__ = (
        UniqueConstraint("dataset_id", "state_code", "unit_name", "year", "category_id", "measure", name="uq_justice_unit"),
        Index("ix_justice_ds_measure_year", "dataset_id", "measure", "year"),
    )


class MonthlyRecord(Base):
    __tablename__ = "crime_records_monthly"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.dataset_id", ondelete="CASCADE"), index=True)
    state_code: Mapped[str] = mapped_column(ForeignKey("states.code"))
    year: Mapped[int] = mapped_column(SmallInteger)
    month: Mapped[int] = mapped_column(SmallInteger)
    category_id: Mapped[str] = mapped_column(ForeignKey("crime_categories.id"))
    count: Mapped[int] = mapped_column(Integer)


class CrimePoint(Base):
    """Aggregate-safe point records: location, date and category only — no personal attributes."""
    __tablename__ = "crime_points"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.dataset_id", ondelete="CASCADE"))
    district_id: Mapped[str | None] = mapped_column(ForeignKey("districts.id"))
    category_id: Mapped[str] = mapped_column(ForeignKey("crime_categories.id"))
    date: Mapped[datetime] = mapped_column(Date)
    geom = mapped_column(Geometry("POINT", srid=4326, spatial_index=True))
    __table_args__ = (Index("ix_points_ds_cat_date", "dataset_id", "category_id", "date"),)


class Population(Base):
    __tablename__ = "population"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.dataset_id", ondelete="CASCADE"), index=True)
    district_id: Mapped[str] = mapped_column(ForeignKey("districts.id"))
    year: Mapped[int | None] = mapped_column(SmallInteger)
    population: Mapped[float] = mapped_column(Float)
    source: Mapped[str | None] = mapped_column(Text)


class SpatialFeature(Base):
    """District-level contextual variables in long form (feature name/value) with provenance."""
    __tablename__ = "spatial_features"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.dataset_id", ondelete="CASCADE"), index=True)
    district_id: Mapped[str] = mapped_column(ForeignKey("districts.id"))
    feature: Mapped[str] = mapped_column(String(64))
    value: Mapped[float] = mapped_column(Float)
    year: Mapped[int | None] = mapped_column(SmallInteger)
    source: Mapped[str | None] = mapped_column(Text)


class Road(Base):
    __tablename__ = "roads"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    osm_id: Mapped[int | None] = mapped_column(BigInteger)
    highway: Mapped[str | None] = mapped_column(String(32), index=True)
    name: Mapped[str | None] = mapped_column(String(255))
    source: Mapped[str] = mapped_column(String(64), default="OpenStreetMap")
    geom = mapped_column(Geometry("LINESTRING", srid=4326, spatial_index=True))


class Poi(Base):
    __tablename__ = "poi"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    osm_id: Mapped[int | None] = mapped_column(BigInteger)
    layer: Mapped[str] = mapped_column(String(32), index=True)  # railway_station | metro_station | bus_terminal | hospital | school | commercial
    name: Mapped[str | None] = mapped_column(String(255))
    source: Mapped[str] = mapped_column(String(64), default="OpenStreetMap")
    geom = mapped_column(Geometry("POINT", srid=4326, spatial_index=True))


class Hotspot(Base):
    __tablename__ = "hotspots"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("analysis_runs.run_id", ondelete="CASCADE"), index=True)
    district_id: Mapped[str] = mapped_column(ForeignKey("districts.id"))
    z_score: Mapped[float | None] = mapped_column(Float)
    p_value: Mapped[float | None] = mapped_column(Float)
    classification: Mapped[str] = mapped_column(String(32))


class Cluster(Base):
    __tablename__ = "clusters"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("analysis_runs.run_id", ondelete="CASCADE"), index=True)
    district_id: Mapped[str] = mapped_column(ForeignKey("districts.id"))
    label: Mapped[str] = mapped_column(String(16))


class AnalysisRun(Base):
    __tablename__ = "analysis_runs"
    run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    kind: Mapped[str] = mapped_column(String(32), index=True)  # ml | hotspot | cluster
    dataset_id: Mapped[str | None] = mapped_column(ForeignKey("datasets.dataset_id", ondelete="SET NULL"))
    params: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16))
    result: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
