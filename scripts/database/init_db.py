#!/usr/bin/env python
"""Create the PostGIS extension, all tables and GIST indexes, and seed reference tables.

    BCG_DATABASE_URL=postgresql+psycopg://bharatcrime:bharatcrime@localhost:5432/bharatcrime \
        python scripts/database/init_db.py
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import create_engine, text  # noqa: E402

from app.models.db import Base  # noqa: E402


def wait_for_db(url: str, timeout: int = 90):
    engine = create_engine(url, pool_pre_ping=True)
    deadline = time.time() + timeout
    while True:
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return engine
        except Exception as exc:  # noqa: BLE001
            if time.time() > deadline:
                raise SystemExit(f"database not reachable: {exc}")
            print("waiting for database …")
            time.sleep(2)


def main() -> None:
    url = os.environ.get("BCG_DATABASE_URL")
    if not url:
        raise SystemExit("BCG_DATABASE_URL is not set")
    engine = wait_for_db(url)
    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS postgis"))
    Base.metadata.create_all(engine)
    print("schema ready:", ", ".join(sorted(Base.metadata.tables)))


if __name__ == "__main__":
    main()
