"""Application settings, loaded from environment variables (see .env.example)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", env_prefix="BCG_", extra="ignore")

    app_name: str = "BharatCrime GIS"
    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"

    # "auto" uses PostGIS when DATABASE_URL is reachable and has the postgis extension,
    # otherwise the file-backed GeoPandas store.
    store_backend: Literal["auto", "postgis", "files"] = "auto"
    database_url: str | None = None

    data_dir: Path = PROJECT_ROOT / "data"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    cache_ttl_seconds: int = 600
    default_dataset: str | None = None
    max_upload_mb: int = 50

    @property
    def reference_dir(self) -> Path:
        return self.data_dir / "external" / "reference"

    @property
    def geography_dir(self) -> Path:
        return self.data_dir / "processed" / "geography"

    @property
    def dataset_dirs(self) -> list[Path]:
        return [self.data_dir / "processed" / "datasets", self.data_dir / "demo"]

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "processed" / "datasets"

    @property
    def runs_dir(self) -> Path:
        return self.data_dir / "processed" / "analysis_runs"


@lru_cache
def get_settings() -> Settings:
    return Settings()
