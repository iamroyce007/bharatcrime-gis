# `data/` layout

| Directory | Committed? | What it holds |
|---|---|---|
| `raw/` | no (see `.gitignore`) | source documents exactly as downloaded from the publisher |
| `external/reference/` | yes | hand-maintained registries: States/UTs and aliases, district aliases and overrides, crime categories, justice measures |
| `external/population/` | yes | tidy tables extracted from the raw population sources |
| `external/osm/` | no | OpenStreetMap context features (re-fetched by `scripts/ingestion/fetch_osm_context.py`) |
| `processed/geography/` | yes | simplified boundaries and the district/state registries the whole app joins on |
| `processed/population/` | yes | the official population reference layer served by `/api/population` |
| `processed/datasets/` | yes, except `uploaded_*` | one directory per imported dataset (`manifest.json`, records, `import_report.json`) |
| `demo/` | yes | the labelled synthetic demo dataset — **DEMO DATA, NOT OFFICIAL NCRB DATA** |

Official, uploaded and demo data are never mixed: every dataset directory carries a `kind` and the UI labels it.

## Raw source documents

These are not committed because of their size. Download them once to the paths below; the extraction
scripts read them from there by default.

| Path | Source | Approx. size |
|---|---|---|
| `raw/population_projections/Report_Population_Projection_2019.pdf` | [Population Projections for India and States 2011–2036](https://main.mohfw.gov.in/sites/default/files/Population%20Projection%20Report%202011-2036%20-%20upload_compressed_0.pdf) — Report of the Technical Group on Population Projections, National Commission on Population, Ministry of Health & Family Welfare (July 2020) | 11 MB |
| `raw/census/DDW_PCA0000_2011_Indiastatedist.xlsx` | [Census of India 2011 Primary Census Abstract](https://censusindia.gov.in/census.website/data/census-tables), India/State/District level — Office of the Registrar General & Census Commissioner | 1.4 MB |
| `raw/ncrb/<year>/*.xlsx` | NCRB *Crime in India* report and district tables, published directly on [ncrb.gov.in](https://www.ncrb.gov.in/crime-in-india-table-content.html) — fetched by `scripts/ingestion/fetch_ncrb_tables.py`, no API key | 18 KB – 700 KB each |
| `raw/boundaries/` | [geoBoundaries](https://www.geoboundaries.org/) India ADM1/ADM2 — fetched by `scripts/ingestion/fetch_boundaries.py` | ~50 MB |

## Rebuilding the derived layers

```bash
python scripts/ingestion/fetch_boundaries.py && python scripts/processing/build_boundaries.py
python scripts/ingestion/fetch_ncrb_tables.py --set justice district
python scripts/ingestion/import_ncrb_justice.py
python scripts/ingestion/import_ncrb_district.py
python scripts/ingestion/extract_population_projections.py
python scripts/ingestion/extract_census2011_pca.py
python scripts/processing/build_population.py
```

Each script prints a report and refuses to guess: unmatched States/UTs, unidentifiable table columns
and districts without a Census counterpart are reported and left empty rather than filled in.
