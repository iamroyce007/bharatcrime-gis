import os
import sys
import warnings
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("BCG_STORE_BACKEND", "files")
os.environ.setdefault("BCG_ENVIRONMENT", "test")
warnings.filterwarnings("ignore", category=DeprecationWarning)


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def districts_gdf():
    import geopandas as gpd

    return gpd.read_file(ROOT / "data" / "processed" / "geography" / "districts.geojson")


@pytest.fixture(scope="session")
def weights(districts_gdf):
    from app.gis.weights import queen_weights

    return queen_weights(districts_gdf)
