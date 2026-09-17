# data/raw — original downloads (not committed)

Place official tables here exactly as downloaded, then import them:

```bash
python scripts/ingestion/import_ncrb.py data/raw/<file>.csv --kind official \
  --dataset-id ncrb_district_ipc_2001_2012 --name "NCRB district-wise IPC crimes 2001–2012" \
  --provider "National Crime Records Bureau via data.gov.in" --source-url "<resource URL>" --license "GODL-India" \
  --population data/external/<district_population>.csv
```

Suggested official sources
* NCRB *Crime in India*: https://www.ncrb.gov.in/crime-in-india.html
* Open Government Data Platform (search "district wise crimes committed IPC"): https://www.data.gov.in/
* Census 2011 district population (Primary Census Abstract): https://censusindia.gov.in/

`boundaries/` is filled by `python scripts/ingestion/fetch_boundaries.py`.
