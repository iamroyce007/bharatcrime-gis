#!/usr/bin/env python
"""Generate the DEMO dataset.

    DEMO DATA — NOT OFFICIAL NCRB DATA
    Synthetic values for software demonstration only. Not official NCRB statistics.

Geometry is real (geoBoundaries); every number (counts, population, context variables, points)
is synthetic, produced by a seeded stochastic model with spatial structure so that the spatial
statistics have something to detect. The raw tables are intentionally messy (spelling variants,
commissionerate labels, GRP/Railway units, TOTAL rows, a duplicate row, an unknown district) and are
passed through the real importer, so the data-quality panel shows genuine importer output.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

import geopandas as gpd  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import shapely  # noqa: E402

from app.services.importer import DatasetMeta, import_crime_table, import_population_table, write_dataset  # noqa: E402

SEED = 20240917
YEARS = list(range(2015, 2025))
DATASET_ID = "demo_synthetic_v1"
OUT_DIR = ROOT / "data" / "demo" / DATASET_ID
RAW_DIR = ROOT / "data" / "demo" / "raw"

# category: (base rate per 100k, urban elasticity, latent weight, annual trend, NCRB-style column header)
CATEGORIES = {
    "murder": (2.3, -0.05, 0.35, -0.01, "MURDER"),
    "attempt_to_murder": (3.4, 0.00, 0.40, 0.00, "ATTEMPT TO MURDER"),
    "hurt": (38.0, 0.05, 0.50, 0.00, "HURT/GREVIOUS HURT"),
    "kidnapping_abduction": (7.5, 0.10, 0.45, 0.02, "KIDNAPPING & ABDUCTION"),
    "riots": (4.8, -0.10, 0.70, -0.03, "RIOTS"),
    "robbery": (2.6, 0.45, 0.30, -0.02, "ROBBERY"),
    "burglary": (7.0, 0.35, 0.25, -0.01, "BURGLARY"),
    "theft": (40.0, 0.60, 0.20, 0.01, "THEFT"),
    "auto_theft": (14.0, 0.85, 0.15, 0.03, "AUTO THEFT"),
    "cheating_fraud": (9.5, 0.55, 0.25, 0.05, "CHEATING"),
    "cyber_crime": (2.0, 1.10, 0.10, 0.22, "CYBER CRIMES"),
    "crimes_against_women": (30.0, 0.15, 0.40, 0.03, "CRIMES AGAINST WOMEN"),
    "other_ipc": (95.0, 0.25, 0.30, 0.02, "OTHER IPC CRIMES"),
}
MONTHLY_SEASONALITY = {  # multiplicative, synthetic
    "default": [0.94, 0.90, 0.98, 1.02, 1.08, 1.06, 1.00, 0.98, 0.99, 1.02, 1.01, 1.02],
    "riots": [0.80, 0.85, 1.10, 1.15, 1.05, 0.95, 0.90, 0.95, 1.10, 1.15, 1.05, 0.95],
    "theft": [1.05, 0.95, 0.95, 0.95, 1.00, 0.98, 0.98, 0.99, 1.00, 1.05, 1.08, 1.12],
}
WEEKDAY_WEIGHTS = {"default": [1.00, 0.98, 0.98, 1.00, 1.04, 1.02, 0.98], "theft": [0.95, 0.96, 0.97, 1.0, 1.05, 1.08, 0.99]}
POINT_DISTRICTS = ["DL-new-delhi", "DL-central", "DL-south", "DL-east", "DL-west", "DL-north", "DL-south-west", "DL-north-west",
                   "MH-mumbai", "MH-mumbai-suburban", "MH-pune", "KA-bangalore", "TG-hydrabad", "TG-rangareddy", "TN-chennai",
                   "WB-kolkata", "WB-haora", "UP-lucknow", "GJ-ahmadabad", "RJ-jaipur"]
POINT_CATEGORIES = ["theft", "auto_theft", "robbery", "burglary", "hurt", "cheating_fraud"]

RENAMES = {  # boundary name -> NCRB-style label used in the raw table (exercises alias matching)
    "KA-bangalore": "Bengaluru City", "HR-gurgaon": "Gurugram", "UP-allahabad": "Prayagraj", "TG-hydrabad": "Hyderabad City",
    "WB-haora": "Howrah", "WB-hugli": "Hooghly", "KA-mysore": "Mysuru", "GJ-ahmadabad": "Ahmedabad", "HR-mewat": "Nuh",
    "MH-ahmadnagar": "Ahmednagar", "WB-north-twenty-four-parganas": "24 Parganas North", "KL-thiruvananthapuram": "Trivandrum Commr.",
    "MP-hoshangabad": "Narmadapuram", "AP-sri-potti-sriramulu-nellore": "SPSR Nellore", "TG-rangareddy": "Cyberabad",
}


def latent_field(lon: np.ndarray, lat: np.ndarray, rng: np.random.Generator, n_bumps: int = 16) -> np.ndarray:
    field = np.zeros_like(lon)
    for _ in range(n_bumps):
        cx, cy = rng.uniform(70, 95), rng.uniform(9, 33)
        sigma = rng.uniform(1.2, 3.5)
        amp = rng.normal(0, 1)
        field += amp * np.exp(-((lon - cx) ** 2 + (lat - cy) ** 2) / (2 * sigma ** 2))
    return (field - field.mean()) / (field.std() + 1e-9)


def main() -> None:
    rng = np.random.default_rng(SEED)
    geo = gpd.read_file(ROOT / "data" / "processed" / "geography" / "districts.geojson")
    reg = pd.read_csv(ROOT / "data" / "processed" / "geography" / "districts_registry.csv").set_index("id")
    geo = geo.set_index("id").join(reg[["source_name"]])
    n = len(geo)
    lon, lat = geo["label_lon"].to_numpy(), geo["label_lat"].to_numpy()
    area = geo["area_km2"].to_numpy()

    # ---- synthetic context variables (district-level, static) -------------------------------
    urban_latent = latent_field(lon, lat, rng, 22) * 0.6 + rng.normal(0, 0.8, n)
    urban_latent[np.isin(geo.index, POINT_DISTRICTS)] += 2.5
    urbanization = 1 / (1 + np.exp(-(urban_latent - 1.0)))  # share in (0,1)
    population_2015 = np.exp(rng.normal(14.2, 0.55, n)) * (area / np.median(area)) ** 0.25 * (1 + 2.5 * urbanization)
    population_2015 = np.clip(population_2015, 8_000, 12_000_000)
    road_density = np.clip(0.4 + 3.5 * urbanization + rng.gamma(2, 0.15, n), 0.05, None)  # km per km²
    poi_density = np.clip(np.exp(0.5 + 3.2 * urbanization + rng.normal(0, 0.45, n)), 0.1, None)  # POIs per 10 km²
    transit_access = np.clip(100 * urbanization ** 0.7 + rng.normal(0, 8, n), 0, 100)  # index 0–100
    nightlight = np.clip(60 * urbanization + rng.normal(0, 6, n), 0, 63)  # DN-like 0–63
    context = pd.DataFrame({
        "district_id": geo.index,
        "urbanization": urbanization.round(4),
        "road_density_km_per_km2": road_density.round(3),
        "poi_density_per_10km2": poi_density.round(3),
        "transit_accessibility_index": transit_access.round(2),
        "nightlight_index": nightlight.round(2),
    })

    # ---- synthetic population table (NCRB-ish layout, lakhs) ----------------------------------
    growth = rng.normal(0.012, 0.004, n)
    pop_rows = []
    population = {}
    for yi, year in enumerate(YEARS):
        p = population_2015 * (1 + growth) ** yi
        population[year] = p
        for did, name, st, val in zip(geo.index, geo["source_name"], geo["state_name"], p):
            pop_rows.append({"State/UT": st, "District": RENAMES.get(did, name), "Year": year, "Population (in lakhs)": round(val / 1e5, 4)})
    pop_raw = pd.DataFrame(pop_rows)
    # withhold population for a handful of districts: the quality panel must show it
    withheld = rng.choice(geo.index.to_numpy(), size=6, replace=False)
    pop_raw = pop_raw[~pop_raw["District"].isin([RENAMES.get(d, geo.loc[d, "source_name"]) for d in withheld])]

    # ---- counts ------------------------------------------------------------------------------------
    u_z = (urbanization - urbanization.mean()) / urbanization.std()
    district_effect = rng.normal(0, 0.18, n)
    rows = []
    annual = {}
    for cat, (base, urban_el, latent_w, trend, _) in CATEGORIES.items():
        lat_c = latent_field(lon, lat, rng, 12) * 0.5 + latent_field(lon, lat, np.random.default_rng(SEED + 1), 16) * 0.5
        ar = np.zeros(n)
        for yi, year in enumerate(YEARS):
            ar = 0.6 * ar + rng.normal(0, 0.08, n)
            covid = 0.82 if year == 2020 and cat not in {"cyber_crime", "cheating_fraud"} else 1.0
            log_rate = np.log(base) + urban_el * u_z * 0.5 + latent_w * lat_c + district_effect + ar + trend * yi
            lam = np.exp(log_rate) * population[year] / 1e5 * covid
            counts = rng.poisson(lam)
            annual[(cat, year)] = counts
    headers = {cat: spec[4] for cat, spec in CATEGORIES.items()}
    for yi, year in enumerate(YEARS):
        for i, (did, name, st) in enumerate(zip(geo.index, geo["source_name"], geo["state_name"])):
            row = {"STATE/UT": st.upper(), "DISTRICT": RENAMES.get(did, name).upper(), "YEAR": year}
            for cat in CATEGORIES:
                row[headers[cat]] = int(annual[(cat, year)][i])
            row["TOTAL IPC CRIMES"] = int(sum(row[headers[c]] for c in CATEGORIES)) + int(rng.poisson(20))
            rows.append(row)
    raw = pd.DataFrame(rows)
    # messy rows the importer must handle explicitly
    extras = []
    for st in ["MAHARASHTRA", "WEST BENGAL", "UTTAR PRADESH", "TAMIL NADU"]:
        for year in YEARS:
            grp = {"STATE/UT": st, "DISTRICT": "G.R.P.", "YEAR": year}
            grp.update({headers[c]: int(rng.poisson(CATEGORIES[c][0] * 0.4)) for c in CATEGORIES})
            grp["TOTAL IPC CRIMES"] = sum(grp[headers[c]] for c in CATEGORIES)
            extras.append(grp)
    state_totals = raw.groupby(["STATE/UT", "YEAR"], as_index=False)[[*headers.values(), "TOTAL IPC CRIMES"]].sum()
    state_totals["DISTRICT"] = "TOTAL"
    unknown = raw.iloc[[0]].copy()
    unknown["DISTRICT"] = "EXAMPLE NAGAR (DEMO UNKNOWN DISTRICT)"
    duplicate = raw.iloc[[5]].copy()
    bad_year = raw.iloc[[7]].copy()
    bad_year["YEAR"] = 2099
    raw = pd.concat([raw, pd.DataFrame(extras), state_totals, unknown, duplicate, bad_year], ignore_index=True)

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    raw_path = RAW_DIR / "DEMO_district_ipc_crimes_2015_2024.csv"
    pop_path = RAW_DIR / "DEMO_district_population_2015_2024.csv"
    raw.to_csv(raw_path, index=False)
    pop_raw.to_csv(pop_path, index=False)

    # ---- state-level monthly table ------------------------------------------------------------------
    monthly_rows = []
    state_codes = geo["state_code"].to_numpy()
    for cat in CATEGORIES:
        season = np.array(MONTHLY_SEASONALITY.get(cat, MONTHLY_SEASONALITY["default"]))
        for year in YEARS:
            by_state = pd.Series(annual[(cat, year)]).groupby(state_codes).sum()
            for sc, total in by_state.items():
                split = rng.multinomial(int(total), season / season.sum())
                monthly_rows += [{"state_code": sc, "year": year, "month": m + 1, "category_id": cat, "count": int(v)} for m, v in enumerate(split)]
    monthly = pd.DataFrame(monthly_rows)

    # ---- point-level synthetic incidents (aggregate-safe: location + date + category only) -----------
    point_rows = []
    for did in POINT_DISTRICTS:
        if did not in geo.index:
            continue
        poly = geo.loc[did, "geometry"]
        shapely.prepare(poly)
        minx, miny, maxx, maxy = poly.bounds
        centers = []
        while len(centers) < 4:
            c = shapely.Point(rng.uniform(minx, maxx), rng.uniform(miny, maxy))
            if poly.contains(c):
                centers.append((c.x, c.y))
        i = geo.index.get_loc(did)
        for cat in POINT_CATEGORIES:
            wd = np.array(WEEKDAY_WEIGHTS.get(cat, WEEKDAY_WEIGHTS["default"]))
            for year in YEARS[-3:]:
                k = int(annual[(cat, year)][i] * 0.08)
                cidx = rng.integers(0, len(centers), k)
                spread = 0.012 + 0.03 * rng.random(k)
                xs = np.array([centers[j][0] for j in cidx]) + rng.normal(0, 1, k) * spread
                ys = np.array([centers[j][1] for j in cidx]) + rng.normal(0, 1, k) * spread
                inside = shapely.contains_xy(poly, xs, ys)
                days = pd.to_datetime(f"{year}-01-01") + pd.to_timedelta(rng.integers(0, 365, k), unit="D")
                keep_p = wd[days.dayofweek] / wd.max()
                keep = inside & (rng.random(k) < keep_p)
                point_rows.append(pd.DataFrame({"lon": xs[keep].round(5), "lat": ys[keep].round(5),
                                                "date": days[keep].strftime("%Y-%m-%d"), "category_id": cat, "district_id": did}))
    points = pd.concat(point_rows, ignore_index=True)

    # ---- run the real importer -----------------------------------------------------------------------
    result = import_crime_table(pd.read_csv(raw_path), max_year=2025)
    population_df, pop_report = import_population_table(pd.read_csv(pop_path))
    meta = DatasetMeta(
        dataset_id=DATASET_ID,
        name="DEMO — Synthetic district crime panel 2015–2024",
        kind="demo",
        provider="BharatCrime GIS demo generator (synthetic)",
        source_url=None,
        license="CC0 (synthetic)",
        description="DEMO DATA — NOT OFFICIAL NCRB DATA. Synthetic values for software demonstration only. "
                    "Real geoBoundaries district geometry with synthetic counts, population, context variables, "
                    "state-level monthly series and synthetic point locations for 20 urban districts.",
        limitations=["All numeric values are synthetic and must not be interpreted as Indian crime statistics.",
                     "Context variables (road density, POI density, nightlights, urbanisation) are synthetic.",
                     "Point locations are random draws used only to demonstrate KDE."],
    )
    write_dataset(OUT_DIR, meta, result, source_files=[str(raw_path.relative_to(ROOT)), str(pop_path.relative_to(ROOT))],
                  population=population_df, context_features=context, monthly=monthly, points=points,
                  extra_report={"population_import": pop_report, "generator_seed": SEED})
    (OUT_DIR / "README.md").write_text(
        "# DEMO DATA — NOT OFFICIAL NCRB DATA\n\nSynthetic values for software demonstration only. Not official NCRB statistics.\n\n"
        f"Generated by `scripts/processing/generate_demo_data.py` (seed {SEED}). Geometry: geoBoundaries (real). All numbers: synthetic.\n")
    print(f"records: {len(result.records):,}  points: {len(points):,}  monthly: {len(monthly):,}")
    print({k: v for k, v in result.report.items() if k in {"unknown_districts", "duplicate_records", "invalid_year_rows", "non_territorial_units", "district_match_methods", "warnings"}})


if __name__ == "__main__":
    main()
