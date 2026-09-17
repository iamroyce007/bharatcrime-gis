#!/usr/bin/env python
"""Download official NCRB 'Crime in India' tables from the Open Government Data Platform India (data.gov.in).

    export DATA_GOV_IN_API_KEY=<your key>                       # free: data.gov.in → sign in → My Account → API key
    python scripts/ingestion/fetch_ncrb_datagovin.py            # all tables in TABLES
    python scripts/ingestion/fetch_ncrb_datagovin.py --list     # show what would be fetched (no key needed)

Resources are located through data.gov.in's public catalogue listing by catalogue id + title pattern, then
downloaded through the official API (api.data.gov.in) with your personal key — direct file links require the
website's download form. Files are saved to data/raw/ncrb/<edition>/ with a sources.json recording title,
resource id, catalogue, publisher and retrieval time. Licence: Government Open Data License – India (GODL).

Manual alternative: download the CSVs from the data.gov.in resource pages yourself and place them in
data/raw/ncrb/<edition>/ — the importer detects the table type from its columns and the year from the file name.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
DEST = ROOT / "data" / "raw" / "ncrb"
API = "https://www.data.gov.in/backend/dmspublic/v1/resources"
RESOURCE_API = "https://api.data.gov.in/resource/{uuid}"
# data.gov.in's firewall rejects non-browser user agents (and user agents containing URLs).
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; BharatCrimeGIS/1.0)"}

# 'Crime in India' catalogue ids on data.gov.in
CATALOGS = {2017: 6749027, 2018: 6750431, 2019: 6854592, 2020: 6903545, 2021: 7274816, 2022: 603005071, 2023: 604507456}

# key -> (title regex, editions)
TABLES = {
    "police_disposal_ipc": (r"^State/UT-?s?-wise (Details of )?Police Disposal of (IPC|Indian Penal Code \(IPC\)) Crime Cases", range(2017, 2024)),
    "court_disposal_ipc": (r"^State/UT-?s?-wise (Details of )?Court Disposal of (IPC|Indian Penal Code \(IPC\)) Crime", range(2017, 2024)),
    "persons_arrested_disposal_ipc": (r"^State/UT-?s?-wise (Details of )?(Arrested Persons Disposal|Disposal of Persons Arrested) under (IPC|Indian Penal Code \(IPC\)) Crimes during", range(2017, 2024)),
    "state_ipc_crimes_3yr": (r"^State/UT-wise IPC Crimes (during )?from \d{4} to \d{4}", range(2017, 2021)),
    "district_ipc_crimes": (r"^District-wise Number of Indian Penal Code \(IPC\) Crimes during", [2022]),
}


def catalogue(ref: int, client: httpx.Client) -> list[dict]:
    rows, offset = [], 0
    while True:
        r = client.get(API, params={"filters[catalog_reference]": ref, "limit": 100, "offset": offset})
        r.raise_for_status()
        batch = r.json().get("data", {}).get("rows", [])
        rows += batch
        if len(batch) < 100:
            return rows
        offset += 100


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--only", choices=list(TABLES), action="append")
    args = ap.parse_args()
    wanted = {k: v for k, v in TABLES.items() if not args.only or k in args.only}
    try:
        from dotenv import load_dotenv

        load_dotenv(ROOT / ".env")
    except ImportError:
        pass
    api_key = os.environ.get("DATA_GOV_IN_API_KEY")
    if not args.list and not api_key:
        print("DATA_GOV_IN_API_KEY is not set. Create a free key at https://www.data.gov.in (My Account → API key),\n"
              "then: export DATA_GOV_IN_API_KEY=... (or add it to .env). Use --list to preview without a key.")
        return 2
    manifest = []
    with httpx.Client(headers=HEADERS, timeout=90, follow_redirects=True) as client:
        cache: dict[int, list[dict]] = {}
        for key, (pattern, editions) in wanted.items():
            rx = re.compile(pattern, re.I)
            for edition in editions:
                if edition not in cache:
                    cache[edition] = catalogue(CATALOGS[edition], client)
                rows = cache[edition]
                hits = [r for r in rows if rx.search(r["title"][0]) and "SLL" not in r["title"][0] and "Metropolitan" not in r["title"][0]]
                if len(hits) != 1:
                    print(f"!! {key} {edition}: {len(hits)} matches — skipped")
                    continue
                res = hits[0]
                title, uuid = res["title"][0], res["uuid"][0]
                url = RESOURCE_API.format(uuid=uuid)
                target = DEST / str(edition) / f"{key}_{edition}.csv"
                entry = {"key": key, "edition": edition, "title": title, "resource_id": uuid, "api": url,
                         "page": "https://www.data.gov.in" + res["node_alias"][0], "catalog": res["catalog_title"][0],
                         "catalog_reference": CATALOGS[edition], "file": str(target.relative_to(ROOT)),
                         "publisher": "National Crime Records Bureau (NCRB), Ministry of Home Affairs",
                         "license": "Government Open Data License - India (GODL)"}
                if args.list:
                    print(f"{key:32s} {edition}  {res['file_size'][0]:>7} B  {title}")
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                resp = client.get(url, params={"api-key": api_key, "format": "csv", "limit": 5000, "offset": 0})
                if resp.status_code != 200 or resp.text.lstrip().startswith("{"):
                    print(f"!! {key} {edition}: API returned {resp.status_code}: {resp.text[:160]}")
                    continue
                target.write_bytes(resp.content)
                entry.update({"bytes": len(resp.content), "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
                manifest.append(entry)
                print(f"saved {target.relative_to(ROOT)} ({len(resp.content):,} B)")
                time.sleep(0.5)
    if manifest:
        path = DEST / "sources.json"
        existing = json.loads(path.read_text()) if path.exists() else []
        merged = {e["file"]: e for e in existing} | {e["file"]: e for e in manifest}
        path.write_text(json.dumps(sorted(merged.values(), key=lambda e: (e["key"], e["edition"])), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
