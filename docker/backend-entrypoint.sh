#!/bin/sh
set -e
cd /app
if [ -n "$BCG_DATABASE_URL" ] && [ "$BCG_STORE_BACKEND" != "files" ]; then
  echo "[bharatcrime] initialising PostGIS schema"
  python scripts/database/init_db.py
  echo "[bharatcrime] loading geography + datasets (skipped if already loaded)"
  python scripts/database/load_postgis.py --if-empty
fi
exec uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000 ${UVICORN_RELOAD:+--reload --reload-dir backend}
