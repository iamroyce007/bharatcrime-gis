"""Cached access to reference registries (states, districts, categories, aliases)."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import pandas as pd

from app.core.config import get_settings
from app.gis.normalization import DistrictNormalizer, StateNormalizer, load_district_aliases, normalize_text


@lru_cache
def state_normalizer(reference_dir: Path | None = None) -> StateNormalizer:
    ref = reference_dir or get_settings().reference_dir
    return StateNormalizer.from_file(ref / "states.json")


@lru_cache
def district_registry(geography_dir: Path | None = None) -> pd.DataFrame:
    geo = geography_dir or get_settings().geography_dir
    return pd.read_csv(geo / "districts_registry.csv")


@lru_cache
def district_normalizer(reference_dir: Path | None = None, geography_dir: Path | None = None) -> DistrictNormalizer:
    ref = reference_dir or get_settings().reference_dir
    reg = district_registry(geography_dir)
    rows = reg[["id", "name", "state_code"]].to_dict("records")
    # the raw source spelling is also a valid lookup key
    rows += [{"id": r.id, "name": r.source_name, "state_code": r.state_code} for r in reg.itertuples() if r.source_name != r.name]
    return DistrictNormalizer(rows, load_district_aliases(ref / "district_aliases.csv"), state_normalizer(reference_dir))


@lru_cache
def category_taxonomy(reference_dir: Path | None = None) -> dict:
    ref = reference_dir or get_settings().reference_dir
    return json.loads((ref / "crime_categories.json").read_text())


def category_lookup(reference_dir: Path | None = None) -> dict[str, str]:
    tax = category_taxonomy(reference_dir)
    lookup: dict[str, str] = {}
    for c in tax["categories"]:
        lookup[normalize_text(c["id"].replace("_", " "))] = c["id"]
        lookup[normalize_text(c["label"])] = c["id"]
        for a in c["ncrb_aliases"]:
            lookup[normalize_text(a)] = c["id"]
    return lookup


def categories_frame(reference_dir: Path | None = None) -> pd.DataFrame:
    return pd.DataFrame(category_taxonomy(reference_dir)["categories"])[["id", "label", "group", "ipc"]]
