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


@pytest.fixture(scope="session", autouse=True)
def _only_bundled_datasets():
    """Pin the store to the datasets that ship with the repo.

    Whatever a developer has imported into data/processed/datasets must not change what the suite
    sees — otherwise importing real NCRB data silently flips the default dataset and a dozen
    assertions about the demo panel start failing. Tests that need their own dataset add a directory
    of their own on top of this.
    """
    from app.core.config import get_settings

    settings = get_settings()
    original = type(settings).dataset_dirs
    demo_only = property(lambda self: [self.data_dir / "demo"])
    type(settings).dataset_dirs = demo_only
    yield
    type(settings).dataset_dirs = original


@pytest.fixture(scope="session")
def client(_only_bundled_datasets):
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
