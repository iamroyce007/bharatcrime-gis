# BharatCrime GIS 🇮🇳

**Geospatial intelligence for aggregate reported-crime statistics in India** — GIS, spatial statistics, temporal analytics and explainable machine learning on district- and state-level data.

> **Ethics statement.** This system analyzes reported and recorded crime data at aggregate geographic and temporal levels. It does not determine whether an individual is likely to commit a crime, does not profile individuals or communities, and should not be used as the sole basis for policing or resource-allocation decisions. Reported crime data may reflect reporting, recording, and data-collection practices in addition to underlying crime incidence.

> **Data notice.** The app opens on **official NCRB data**: district-wise IPC crimes for 2023 and the
> State/UT arrest, charge-sheeting and court-disposal tables, fetched straight from ncrb.gov.in (no API
> key), alongside the official population projections and Census 2011 detail. A clearly labelled
> **DEMO DATA — NOT OFFICIAL NCRB DATA** panel of synthetic values ships too, so every module including
> the multi-year temporal and ML pages works after cloning. Official, uploaded and demo data live in
> separate dataset directories, each with its own manifest, and are never mixed or silently swapped.

---

## Contents
1. [Project overview](#1-project-overview)
2. [Screenshots](#2-screenshots)
3. [Architecture](#3-architecture)
4. [Tech stack](#4-tech-stack)
5. [Installation](#5-installation)
6. [PostgreSQL / PostGIS setup](#6-postgresql--postgis-setup)
7. [Data acquisition](#7-data-acquisition)
8. [Data import](#8-data-import)
9. [Running the application](#9-running-the-application)
10. [GIS methodology](#10-gis-methodology)
11. [ML methodology](#11-ml-methodology)
12. [API documentation](#12-api-documentation)
13. [Dataset sources](#13-dataset-sources)
14. [Limitations](#14-limitations)
15. [Ethics](#15-ethics)
16. [Future research directions](#16-future-research-directions)
17. [Testing](#17-testing)

---

## 1. Project overview

| Module | What it does |
|---|---|
| **Dashboard** | National summary cards, interactive choropleth (state/district, year, category, rate/count toggle), national series, category composition |
| **India Map** | Full-screen GIS view: year slider, State/District/Category/Metric filters, layer control (basemap, opacity, boundaries, context variables, OSM layer catalogue), info panel, search, CSV/GeoJSON/PNG/PDF export |
| **Crime Explorer** | Trend line with Theil–Sen/Kendall test, yearly bars, category breakdown, per-category rates, geographic distribution, sortable descriptive district table |
| **Hotspots** | Getis–Ord Gi* (with Benjamini–Hochberg FDR), Local Moran's I (LISA), global Moran's I by year, KDE on point data + haversine DBSCAN overlay |
| **Temporal Analysis** | State vs State, District vs District, Crime A vs Crime B; monthly STL decomposition + Kruskal–Wallis month test; day-of-week χ² |
| **District Comparison** | District crime fingerprint, radar vs state/national composition, neighbours, cosine/Jensen–Shannon similarity, A-vs-B comparison |
| **Spatial Clusters** | K-Means (silhouette-selected k), DBSCAN, HDBSCAN on standardised district feature vectors; neutral "Cluster A/B/C" profiles; PCA view |
| **Spatial Relationships** | Pearson (Fisher CI), Spearman, OLS with HC3 SEs, Moran's I on residuals, explicit association ≠ causation notes |
| **Population & Density** | Official State/UT projections 2011–2036 and Census 2011 district detail: population, people per km², share of India, urban share, sex ratio, literacy, household size, growth — in lakh and crore, with per-lakh rates |
| **Arrests & Convictions** | Official NCRB State/UT charge-sheeting, investigation pendency, conviction, trial pendency and persons-level rates, recomputed from counts — all 144 rates NCRB published for 2023 reproduce exactly |
| **ML Analysis** | Persistence baseline, Poisson GLM, Random Forest, XGBoost on district-year panels; strict temporal split + rolling-origin CV; feature importance and SHAP |
| **Data Explorer** | Data-quality panel (unknown districts/states, duplicates, missing denominators, invalid coordinates, coverage matrix, matches for review), record browser, validated upload |
| **Data Sources / Methodology / About** | Provenance of every dataset, source registry, research-style methodology with formulas, ethics & limitations |

Terminology throughout: *reported crime*, *recorded incidents*, *statistical hotspot*, *crime-pattern analysis*. Areas are never labelled "dangerous", and nothing is predicted about individuals.

## 2. Screenshots

| | |
|---|---|
| `docs/screenshots/dashboard.png` — national dashboard (dark) | `docs/screenshots/map.png` — India Map GIS view |
| `docs/screenshots/hotspots.png` — Gi* hotspot classification | `docs/screenshots/district.png` — district crime fingerprint |

*(Placeholders — capture with the app running. Every screen shows the DEMO banner while the demo dataset is active.)*

## 3. Architecture

```text
bharatcrime-gis/
├── frontend/                 React + TypeScript + Vite + Tailwind + MapLibre + Recharts
│   └── src/{components,pages,maps,charts,hooks,services,types,utils,store,test}
├── backend/app/
│   ├── api/                  FastAPI routers (geo, crimes, spatial, data/ML/export)
│   ├── models/db.py          SQLAlchemy + GeoAlchemy2 PostGIS schema
│   ├── schemas/              Pydantic request/response models
│   ├── services/             store abstraction (PostGIS | files), importer, analytics orchestration
│   ├── gis/                  name normalisation, spatial weights
│   ├── analytics/            metrics, Moran/LISA/Gi*, KDE, temporal, clustering, similarity, relationships
│   ├── ml/                   leakage-safe features, temporal split, models, pipeline + SHAP
│   └── main.py
├── data/{raw,processed,external,demo}
├── scripts/{ingestion,geocoding,processing,database}
├── notebooks/  tests/{backend,ml}  docker/
└── docker-compose.yml
```

```text
NCRB / data.gov.in tables ──► import_ncrb.py ──► dataset dir (manifest + records + report) ──► load_postgis.py ──► PostGIS
                                   │                                                              │
            state → district normalisation → boundary match → validation                          │
                                                                                                  ▼
geoBoundaries ─► build_boundaries.py ─► data/processed/geography ─────────────────────► DataStore (PostGISStore | FileStore)
                                                                                                  │  aggregated frames only
                                                                          analytics / ml ◄────────┘
                                                                                 │ JSON (values keyed by id)
                                                        React ◄── GeoJSON boundaries (once, cached, ETag) + feature-state join
```

**Design decisions**

* **Two interchangeable stores.** `PostGISStore` aggregates in SQL (`GROUP BY`, GIST-indexed `&&` bbox filters, `ST_AsMVT` vector tiles). `FileStore` reads the same processed dataset directories with GeoPandas, so the app runs with zero infrastructure. With `BCG_STORE_BACKEND=auto` PostGIS is used whenever it is reachable and initialised.
* **The browser never receives the crime dataset.** Boundaries are served once as simplified GeoJSON (coverage simplification preserves shared edges; ~450 KB gzipped for 735 districts). Metric values arrive as `{id → value}` and are joined on the GPU via MapLibre `feature-state`. Point overlays are bbox/district filtered and down-sampled server-side.
* **Datasets are never mixed.** Every fact row carries `dataset_id`; every analytical response states `dataset.kind` (`official | uploaded | demo`), and the UI shows a persistent banner for demo/uploaded data.
* **No silent substitution.** Missing denominators produce `null` rates (hatched on maps), unknown districts are reported, duplicates are never summed.

## 4. Tech stack

| Layer | Technologies |
|---|---|
| Frontend | React 19, TypeScript, Vite, Tailwind CSS 4, Radix primitives (shadcn-style), MapLibre GL JS 6, Recharts, TanStack Query, Zustand, jsPDF |
| Backend | Python, FastAPI, Pydantic v2, SQLAlchemy 2, GeoAlchemy2 |
| Database | PostgreSQL 16 + PostGIS 3.4 |
| GIS / stats | GeoPandas, Shapely 2, PyProj, pyogrio, libpysal, esda, SciPy, statsmodels, NetworkX |
| ML | scikit-learn (PoissonRegressor, RandomForest, DBSCAN, HDBSCAN, K-Means, PCA), XGBoost, SHAP |

## 5. Installation

### Option A — Docker (one command)

```bash
git clone <repo>
cd bharatcrime-gis
docker compose up
```

* UI → http://localhost:5173 · API docs → http://localhost:8000/docs · PostGIS → `localhost:5432` (user/db/password `bharatcrime`)
* On first start the backend creates the schema and loads geography + every dataset directory into PostGIS (`--if-empty`).
* Copy `.env.example` to `.env` to change credentials or ports.

### Option B — local, no Docker (file backend)

Requirements: Python 3.11+ (tested on 3.12 in Docker and 3.14 locally), Node 20+.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
uvicorn app.main:app --app-dir backend --reload --port 8000
```

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. The Vite dev server proxies `/api` to `http://127.0.0.1:8000` (override with `VITE_API_PROXY`).

**macOS + XGBoost:** XGBoost needs the OpenMP runtime (`brew install libomp`). Without it the ML page disables XGBoost and says why; all other models run.

## 6. PostgreSQL / PostGIS setup

Without Docker:

```bash
# e.g. Homebrew: brew install postgresql@16 postgis   |  Ubuntu: apt install postgresql-16-postgis-3
createuser -P bharatcrime
createdb -O bharatcrime bharatcrime
export BCG_DATABASE_URL=postgresql+psycopg://bharatcrime:<password>@localhost:5432/bharatcrime
python scripts/database/init_db.py        # CREATE EXTENSION postgis + tables + GIST indexes
python scripts/database/load_postgis.py   # geography, aliases, categories, all dataset directories
```

Schema (`backend/app/models/db.py`): `datasets`, `states`, `districts` (MULTIPOLYGON 4326, GIST), `name_aliases`, `crime_categories`, `crime_records`, `crime_records_monthly`, `crime_points` (POINT, GIST), `population`, `spatial_features`, `roads` (LINESTRING, GIST), `poi` (POINT, GIST), `hotspots`, `clusters`, `analysis_runs`. Boundaries carry `geography_version`, `effective_year` and `source`.

## 7. Data acquisition

| Data | How |
|---|---|
| Boundaries | `python scripts/ingestion/fetch_boundaries.py` then `python scripts/processing/build_boundaries.py` (processed output is already committed) |
| NCRB crime tables | Download CSV/XLSX from [NCRB Crime in India](https://www.ncrb.gov.in/crime-in-india.html) or [data.gov.in](https://www.data.gov.in/) into `data/raw/` |
| Population (reference layer) | Two official documents; see §8. Projections PDF from [MoHFW](https://main.mohfw.gov.in/) and the Census 2011 PCA from [censusindia.gov.in](https://censusindia.gov.in/census.website/data/census-tables) into `data/raw/` |
| Population (per dataset) | Optional district table for `import_ncrb.py --population`, columns `state, district, [year], population` |
| OSM context | `python scripts/ingestion/fetch_osm_context.py --layer all --state DL --district-stats` |
| Point records | `python scripts/geocoding/assign_points_to_districts.py <csv> --out <dataset>/points.csv.gz` (location, date, category only) |
| Demo data | `python scripts/processing/generate_demo_data.py` (seeded, reproducible, labelled) |

## 8. Data import

```bash
python scripts/ingestion/import_ncrb.py data/raw/district_wise_crimes_committed_ipc_2001_2012.csv \
  --dataset-id ncrb_district_ipc_2001_2012 --name "NCRB district-wise IPC crimes 2001–2012" \
  --kind official --provider "National Crime Records Bureau via data.gov.in" \
  --source-url "<resource url>" --license "GODL-India" \
  --population data/external/census2011_district_population.csv \
  [--dry-run] [--to-postgis]
```

The importer:
1. detects wide (NCRB) or long layouts and normalises column names;
2. rejects columns that look like personal data;
3. validates years and counts (thousands separators, `NA`, negatives, fractions);
4. normalises states (ISO 3166-2:IN codes + aliases such as Orissa→Odisha);
5. normalises districts: exact → alias (Bangalore↔Bengaluru, Bombay↔Mumbai, Calcutta↔Kolkata, Gurgaon↔Gurugram…) → police commissionerate → fuzzy within state → reorganised states (e.g. pre-2014 AP→Telangana);
6. keeps non-territorial units (GRP, railways, CID) in state totals only; skips TOTAL rows and total columns;
7. maps crime heads to `data/external/reference/crime_categories.json`;
8. joins population, joins boundaries, reports unmatched records and matches for review;
9. writes `data/processed/datasets/<id>/` with `manifest.json` + `import_report.json`, and optionally loads PostGIS.

Uploads through the UI (Data Explorer → Upload) use the same importer and are stored as `kind=uploaded`.

### Official NCRB tables — no API key needed

NCRB publishes every *Crime in India* table as `.xlsx` on its own site, so nothing here depends on a
registered data.gov.in key. `fetch_ncrb_tables.py` scrapes the two index pages and downloads by set:

```bash
python scripts/ingestion/fetch_ncrb_tables.py --list                  # 288 report + 95 additional tables (2023)
python scripts/ingestion/fetch_ncrb_tables.py --set justice district  # ~3.5 MB
```

Every file is recorded in `data/raw/ncrb/sources.json` with its published title, page, URL, byte size
and SHA-256.

**Arrests, charge-sheeting and convictions** — tables 17A.2, 18A.2 and 19A.6:

```bash
python scripts/ingestion/import_ncrb_justice.py
```

Only counts are stored; every rate is recomputed and checked against NCRB's published value. For the
2023 edition all 144 published rates reproduce exactly.

**District-wise crime** — the district IPC release:

```bash
python scripts/ingestion/import_ncrb_district.py
```

NCRB nests ~120 IPC crime heads four levels deep with a sub-total at every level, so which column
feeds which category is declared in `crime_categories.json` under `ncrb_district_columns`, by
published column number plus a header fragment that must still match. "Other IPC crimes" is the
published total minus everything mapped, which makes the categories exhaustive and mutually exclusive
— "All categories" reproduces NCRB's own total exactly, and any double count shows up as a negative
residual that stops the import.

NCRB reports by **police** district, not revenue district, so the importer folds commissionerates and
`X Rural` / `X City` / `X East` units into their revenue district and sums them, flips names the source
writes back-to-front (`Kameng East` → `East Kameng`), and excludes units with no boundary at all
(railway police, cyber ranges, task forces). For 2023 that matches 725 of 735 districts and 96.6% of
recorded cases; the rest are districts created after the 2021 boundary vintage (Andhra Pradesh's 2022
and Rajasthan's 2023 reorganisations), which are reported and left unmatched rather than guessed.

### Official population reference layer### Official population reference layer

Used for per-lakh rates and the Population & Density page. Both sources are free public downloads; neither is committed (they are large), so fetch them once:

| File | Source | Size |
|---|---|---|
| `data/raw/population_projections/Report_Population_Projection_2019.pdf` | [Population Projections for India and States 2011–2036](https://main.mohfw.gov.in/sites/default/files/Population%20Projection%20Report%202011-2036%20-%20upload_compressed_0.pdf) — Technical Group on Population Projections, National Commission on Population, MoHFW (July 2020) | ~11 MB |
| `data/raw/census/DDW_PCA0000_2011_Indiastatedist.xlsx` | [Census 2011 Primary Census Abstract](https://censusindia.gov.in/census.website/data/census-tables) — Office of the Registrar General & Census Commissioner | ~1.4 MB |

```bash
python scripts/ingestion/extract_population_projections.py   # State/UT x year, 2011-2036
python scripts/ingestion/extract_census2011_pca.py           # 640 districts -> current boundaries
python scripts/processing/build_population.py                # joins to boundaries, writes the layer
```

The projection tables print three States/UTs side by side under wrapped headers whose text order does not follow the column order, so each column block is identified by matching its 2011/2016/2021/2026/2031/2036 values against the separately-labelled quinquennial table — a block that does not match exactly one State/UT stops the import. 638 of the 640 Census districts match a current boundary; Jaintia Hills and Karbi Anglong were split after 2011 and are left unassigned, and the 97 districts created since 2011 carry no Census figure rather than an invented one.

State/UT projections then serve as the rate denominator for any dataset that has no population table of its own — NCRB's State/UT tables have none — which is the same series NCRB itself uses. Responses always state which denominator was used.

## 9. Running the application

| Command | Purpose |
|---|---|
| `docker compose up` | full stack with PostGIS |
| `uvicorn app.main:app --app-dir backend --reload` | API (file store unless `BCG_DATABASE_URL` is set) |
| `npm --prefix frontend run dev` | UI dev server |
| `npm --prefix frontend run build` | production bundle in `frontend/dist` |
| `python -m pytest` | backend + ML tests |
| `npm --prefix frontend test` | frontend tests |

Shortcuts: `⌘K` / `/` focuses search; the theme toggle switches dark/light.

## 10. GIS methodology

Full formulas are on the in-app **Methodology** page. In brief:

* **Population normalisation.** `rate = cases / population × 100,000`, only where the denominator exists; state rates only when all mapped districts have one.
* **Spatial weights.** Queen contiguity on coverage-simplified polygons; island districts (Andaman & Nicobar, Lakshadweep) linked to their 2 nearest districts (reported).
* **Global Moran's I.** Normal approximation plus 999 permutations. Matches `esda.Moran` to 1e-10 in tests.
* **Local Moran's I (LISA).** Conditional permutation inference; HH/LL clusters, HL/LH outliers. Matches `esda.Moran_Local`.
* **Getis–Ord Gi\*.** Analytical z-scores (matches `esda.G_Local(star=True)`), Benjamini–Hochberg FDR by default, 99/95/90% classes, "insufficient data" for missing values.
* **KDE.** Gaussian kernel in an equal-area projection (ESRI:102028), Scott's-rule or user bandwidth in metres, reported as recorded incidents/km². Point data only.
* **Clustering.** log1p + z-standardisation; K-Means with silhouette-selected k, DBSCAN with k-distance ε, HDBSCAN; geographic DBSCAN with the haversine metric.
* **Similarity.** Cosine similarity of category-share vectors, Jensen–Shannon distance as a check.
* **Relationships.** Pearson (log scale, Fisher CI), Spearman, OLS + HC3, Moran's I on residuals.

## 11. ML methodology

* **Unit:** district × year. **Target:** recorded count for the chosen category.
* **Features** (t−1 information only): lagged counts (t−1, t−2), lagged rate, 3-year rolling rate, lagged growth, neighbours' lagged rate (spatial lag), log population, population density, static context variables, year index.
* **Models:** persistence baseline, Poisson GLM, Random Forest, XGBoost (`count:poisson`).
* **Validation:** train on older years → validation year (model selection) → newest held-out test year; expanding-window rolling-origin CV inside the training period. Fewer than 5 years ⇒ "ML unavailable".
* **Metrics:** MAE, RMSE, R², WAPE, Poisson deviance, and skill vs the baseline.
* **Explainability:** impurity importance + TreeSHAP (global mean |SHAP|, per district-year contributions).
* Predictions describe aggregate recorded counts. They establish no causality and are not suitable for operational deployment.

## 12. API documentation

Interactive OpenAPI docs at `/docs`. Every analytical response is wrapped as `{dataset: {id, name, kind, notice}, data, warnings}`.

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/health`, `/api/about` | status, store backend, disclaimer |
| GET | `/api/datasets`, `/api/datasets/{id}` | dataset manifests (kind, provider, licence, coverage) |
| POST | `/api/datasets/upload` | validated aggregate-table upload (file backend) |
| GET | `/api/states` | states/UTs |
| GET | `/api/districts?state_code&q&page&page_size` | paginated districts |
| GET | `/api/search?q=` | state/district search incl. aliases, with bbox |
| GET | `/api/geo/{states\|districts}.geojson` | simplified boundaries (ETag, 24 h cache) |
| GET | `/api/tiles/{level}/{z}/{x}/{y}.pbf` | MVT tiles (PostGIS backend) |
| GET | `/api/categories` | crime taxonomy |
| GET | `/api/summary` | dashboard summary |
| GET | `/api/crimes?year&state_code&district_id&category&page&page_size` | paginated imported records |
| GET | `/api/crimes/choropleth?year&category&metric&level` | values keyed by id + class breaks |
| GET | `/api/crimes/trends?level&ids&categories&metric&year_from&year_to` | series + Theil–Sen/Kendall trend tests |
| GET | `/api/crimes/distribution?level&id&year_from&year_to` | category breakdown |
| GET | `/api/crimes/ranking?...&sort&order&page` | descriptive sortable table |
| GET | `/api/district/{id}?year` | district crime fingerprint + similar districts |
| GET | `/api/districts/compare?a&b` | two profiles + similarity |
| GET | `/api/hotspots?method=gistar\|lisa&year&category&metric&fdr` | Gi* / LISA classifications |
| GET | `/api/hotspots/kde?district_id&bbox&years&category&bandwidth_m` | KDE grid (GeoJSON) |
| GET | `/api/spatial/morans-i` | global Moran's I by year |
| GET | `/api/clusters?method=kmeans\|dbscan\|hdbscan&...` | district clusters + profiles + PCA |
| GET | `/api/clusters/points?district_id&eps_m&min_samples` | haversine DBSCAN on points |
| GET | `/api/temporal/monthly`, `/api/temporal/weekday` | STL seasonality, weekday χ² |
| GET | `/api/spatial-analysis?variable&year&category&response` | correlation, OLS, residual Moran's I |
| GET | `/api/layers`, `/api/layers/{id}?bbox` | context layer catalogue / bbox-filtered OSM features |
| GET | `/api/justice/datasets`, `/api/justice/catalog` | datasets with justice tables; available rates (with reasons when unavailable), years, provenance, rate validation |
| GET | `/api/justice/rates?rate&year&category&level` | recomputed rate per State/UT with numerator, denominator and NCRB published value |
| GET | `/api/justice/trends?rate&ids&category` · `/api/justice/export.csv` | national + selected State/UT series · labelled CSV |
| GET | `/api/population/catalog` · `/api/population/indicator?indicator&level&year` | indicators, years, sources and caveats · one indicator per State/UT or district with class breaks |
| GET | `/api/population/profile/{id}` · `/api/population/export.csv` | every indicator for one area with its rank · labelled CSV |
| GET | `/api/ml/status` · POST `/api/ml/train` · GET `/api/ml/results?run_id` | ML runs |
| GET | `/api/data-quality` | data-quality report |
| GET | `/api/export/csv`, `/api/export/geojson` | labelled exports (PNG and PDF are generated client-side) |

Expensive analytics are TTL-cached per dataset; responses are gzip-compressed.

## 13. Dataset sources

| Dataset | Provider | Licence | Link |
|---|---|---|---|
| Crime in India | NCRB, Ministry of Home Affairs | GoI publication | https://www.ncrb.gov.in/crime-in-india.html |
| District-wise IPC/SLL crimes | NCRB via OGD Platform India | GODL-India | https://www.data.gov.in/ |
| Crime in India report tables (17A.2, 18A.2, 19A.6, …) | NCRB, Ministry of Home Affairs | GoI publication | https://www.ncrb.gov.in/crime-in-india-table-content.html |
| Crime in India district-wise releases | NCRB, Ministry of Home Affairs | GoI publication | https://www.ncrb.gov.in/crime-in-india-additional-table.html |
| Census 2011 PCA | Office of the Registrar General & Census Commissioner | GoI | https://censusindia.gov.in/census.website/data/census-tables |
| Population Projections for India and States 2011–2036 | Technical Group on Population Projections, National Commission on Population / MoHFW | GoI | https://main.mohfw.gov.in/ |
| Local Government Directory | Ministry of Panchayati Raj | GoI | https://lgdirectory.gov.in/ |
| geoBoundaries IND ADM1/ADM2 (bundled) | geoBoundaries (DataMeet/ECI; Pathways/LGD) | CC BY 2.5 IN / ODbL 1.0 | https://www.geoboundaries.org/ |
| Survey of India boundaries | Survey of India | NGP 2022 terms | https://onlinemaps.surveyofindia.gov.in/ |
| OpenStreetMap | OSM contributors | ODbL 1.0 | https://www.openstreetmap.org/ |
| VIIRS night-time lights | Earth Observation Group | CC BY 4.0 | https://eogdata.mines.edu/products/vnl/ |
| Bhuvan LULC | ISRO NRSC | NRSC policy | https://bhuvan.nrsc.gov.in/ |

Boundaries are used for statistical aggregation only and are **not an authoritative depiction** of India's external or internal boundaries; use Survey of India maps for official purposes.

## 14. Limitations

* **Under-reporting**, which varies by crime type, place and social group.
* **Changes in reporting practices** (online FIRs, help desks, campaigns) can raise recorded counts without any change in incidence.
* **Boundary changes**: state reorganisations (Telangana 2014, Ladakh 2019) and districts created after the 2021 boundary vintage. Andhra Pradesh went from 13 districts to 26 in 2022 and Rajasthan added 17 in 2023; those have no boundary here, so 45 of NCRB's 959 reporting units and 3.4% of 2023 cases are reported by name and left unmatched rather than assigned to a neighbour.
* **Police vs revenue districts**: NCRB reports by police district. Commissionerates and `X Rural` / `X City` units are folded into their revenue district and summed, which means a mapped district's figure can cover a slightly different area than its boundary.
* **One year of district data**: NCRB publishes district-wise tables as .xlsx for the 2023 edition only, so the temporal, seasonality and ML modules run on the demo panel unless you add earlier years.
* **Context variables are synthetic**: `urbanization`, `road_density`, `nightlight_index` and friends ship as demo values. The Relationships and ML pages correlate against them until real OSM or raster context is imported.
* **Population denominators**: the last census is 2011; later figures are projections; floating populations are not captured.
* **Dataset gaps and definition changes** (e.g. IPC → BNS from July 2024).
* **Ecological fallacy**: district patterns say nothing about individuals.
* **Correlation ≠ causation.**
* **Not remote sensing**: the VIIRS night-lights and Bhuvan land-cover entries in the layer catalogue are declared research extensions — there is no raster ingestion or zonal-statistics code in the repo.
* **Implementation notes:** PostGIS code paths and Docker are written to spec but were validated here only through the file backend; XGBoost requires an OpenMP runtime.

## 15. Ethics

* Aggregate units only (district/state × year, or de-identified points with location, date and category). Uploads containing personal-data columns are rejected.
* No individual-level prediction, risk scoring or profiling of communities; no "dangerous area" labels; neutral cluster names.
* Explainable models only, compared against a naive baseline, with the limits of explanation stated.
* Demo, uploaded and official data are always labelled — in the UI, API responses and exports.
* Outputs must not be the sole basis for policing or resource allocation.

## 16. Future research directions

* **Satellite imagery:** LULC, NDVI, VIIRS night-time lights and built-up density as zonal statistics (Rasterio), stored in `spatial_features`.
* **Road-network analysis:** OSM graphs with NetworkX/OSMnx, i.e. connectivity, intersection density and accessibility to transit and services.
* **Spatial econometrics:** spatial lag/error models (PySAL `spreg`), GWR, space–time scan statistics.
* **Spatiotemporal deep learning** (once baselines are stable): CNN + temporal models, ConvLSTM on grids, GNNs and temporal graph networks over the district adjacency graph already built in `app/gis/weights.py`.

## 17. Testing

```bash
python -m pytest                 # 108 tests: API, importer validation, state/district normalisation,
                                 # spatial weights & queries, Moran/LISA/Gi* vs esda, KDE, temporal, clustering, ML split/metrics/pipeline
npm --prefix frontend test       # filters, map state/colour scales, API loading & error handling, component states
```
