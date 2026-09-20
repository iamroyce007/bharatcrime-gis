#!/usr/bin/env python
"""Download official NCRB 'Crime in India' tables straight from ncrb.gov.in — no API key needed.

    python scripts/ingestion/fetch_ncrb_tables.py --list                 # show what is published
    python scripts/ingestion/fetch_ncrb_tables.py --set justice          # tables 17A.2, 18A.2, 19A.6
    python scripts/ingestion/fetch_ncrb_tables.py --set district         # district-wise crime tables
    python scripts/ingestion/fetch_ncrb_tables.py --set justice district --year 2023
    python scripts/ingestion/fetch_ncrb_tables.py --match "17A.2" "18A.2"

NCRB publishes every Crime in India table as .xlsx (and .pdf) on its own site. The data.gov.in
mirror needs a registered API key; this does not. Two index pages are scraped:

  /crime-in-india-table-content.html     the numbered report tables (17A.2, 18A.2, 19A.6, …)
  /crime-in-india-additional-table.html  the extra releases, including district-wise crime

The site is a Yii app that serves Hindi by default and switches language per session, so the
session is put into English first — otherwise the table listings come back empty.

Files land in data/raw/ncrb/<year>/ with a sources.json recording, per file, the published title,
the page it came from, the URL, the byte size and a SHA-256, so an import can cite its provenance.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "ncrb"
BASE = "https://www.ncrb.gov.in"
# a plain browser UA: the site's firewall rejects agents containing a URL
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36")

PAGES = {"report": "crime-in-india-table-content", "additional": "crime-in-india-additional-table"}
# curated sets: what the app actually uses, by published title
SETS = {
    "justice": [r"^17A\.2\b", r"^18A\.2\b", r"^19A\.6\b"],
    "district": [r"District.?wise"],
    "justice_all": [r"^1[789][AB]\."],
}
ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S | re.I)
CELL = re.compile(r"<t[dh][^>]*>(.*?)</t[dh]>", re.S | re.I)
XLSX = re.compile(r"(?:uploads/files/|href=\")([^\"']*?\.xlsx)", re.I)
TAGS = re.compile(r"<[^>]+>")


def clean(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(TAGS.sub(" ", fragment))).strip()


class NCRB:
    """A session that speaks English to the NCRB site."""

    def __init__(self, timeout: float = 60):
        self.client = httpx.Client(headers={"User-Agent": UA}, follow_redirects=True, timeout=timeout)
        self._english = False

    def close(self):
        self.client.close()

    def _to_english(self, slug: str) -> None:
        if self._english:
            return
        page = self.client.get(f"{BASE}/{slug}.html")
        page.raise_for_status()
        token = re.search(r'name="csrf-token" content="([^"]+)"', page.text)
        if not token:
            raise SystemExit("NCRB site layout changed: no CSRF token on the page.")
        res = self.client.post(f"{BASE}/api/language/set",
                               data={"lang": "en", "slug": slug, "_csrf": token.group(1)},
                               headers={"X-Requested-With": "XMLHttpRequest", "Referer": f"{BASE}/{slug}.html"})
        if res.status_code != 200 or '"success":1' not in res.text:
            raise SystemExit(f"could not switch the NCRB session to English: {res.status_code} {res.text[:120]}")
        self._english = True

    def index(self, page: str, year: int) -> list[dict]:
        """[{title, file, url, page}] for one listing page and year."""
        slug = PAGES[page]
        self._to_english(slug)
        res = self.client.get(f"{BASE}/{slug}.html", params={"year": year})
        res.raise_for_status()
        out, seen = [], set()
        for row in ROW.findall(res.text):
            files = XLSX.findall(row)
            if not files:
                continue
            cells = [clean(c) for c in CELL.findall(row)]
            # the title is the longest non-numeric cell; sizes look like '[ 21.97 KB ]'
            title = max((c for c in cells if len(c) > 6 and not c.startswith("[")), key=len, default=files[0])
            for f in files:
                name = f.rsplit("/", 1)[-1]
                if name in seen:
                    continue
                seen.add(name)
                out.append({"title": title, "file": name, "url": f"{BASE}/uploads/files/{name}",
                            "page": f"{BASE}/{slug}.html?year={year}", "listing": page, "year": year})
        return out

    def download(self, entry: dict, dest: Path) -> dict:
        res = self.client.get(entry["url"])
        res.raise_for_status()
        ctype = res.headers.get("content-type", "")
        if "spreadsheet" not in ctype and not res.content[:2] == b"PK":
            raise SystemExit(f"{entry['file']}: not a spreadsheet ({ctype})")
        dest.write_bytes(res.content)
        return {**entry, "bytes": len(res.content), "sha256": hashlib.sha256(res.content).hexdigest(),
                "downloaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "path": str(dest.relative_to(ROOT))}


def selected(entries: list[dict], patterns: list[str]) -> list[dict]:
    return [e for e in entries if any(re.search(p, e["title"], re.I) for p in patterns)]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--year", type=int, default=2023, help="Crime in India edition (default 2023)")
    ap.add_argument("--set", nargs="+", choices=sorted(SETS), default=[], help="curated table sets")
    ap.add_argument("--match", nargs="+", default=[], help="extra regexes matched against the published title")
    ap.add_argument("--list", action="store_true", help="print the published tables and exit")
    ap.add_argument("--out", type=Path, default=RAW)
    args = ap.parse_args()

    ncrb = NCRB()
    try:
        entries = []
        for page in PAGES:
            found = ncrb.index(page, args.year)
            print(f"{page:11s} listing: {len(found)} xlsx tables for {args.year}")
            entries += found
        if args.list:
            for e in entries:
                print(f"  [{e['listing']:10s}] {e['title'][:86]}")
            return 0

        patterns = [p for s in args.set for p in SETS[s]] + list(args.match)
        if not patterns:
            ap.error("choose --set and/or --match, or pass --list")
        want = selected(entries, patterns)
        if not want:
            print("Nothing matched. Run --list to see the published titles.")
            return 1

        out_dir = args.out / str(args.year)
        out_dir.mkdir(parents=True, exist_ok=True)
        records = []
        for e in want:
            got = ncrb.download(e, out_dir / e["file"])
            records.append(got)
            print(f"  ✓ {got['bytes']:>9,d} B  {e['file']:<44s} {e['title'][:60]}")

        path = args.out / "sources.json"
        existing = json.loads(path.read_text()) if path.exists() else []
        by_file = {r["file"]: r for r in existing if isinstance(r, dict) and "file" in r}
        by_file.update({r["file"]: r for r in records})
        path.write_text(json.dumps(sorted(by_file.values(), key=lambda r: r["file"]), indent=2))
        print(f"\n{len(records)} file(s) → {out_dir.relative_to(ROOT)}  ·  provenance in {path.relative_to(ROOT)}")
        print("Next: python scripts/ingestion/import_ncrb_justice.py   (justice tables)")
        print("      python scripts/ingestion/import_ncrb.py <district table> --year %d ..." % args.year)
        return 0
    finally:
        ncrb.close()


if __name__ == "__main__":
    raise SystemExit(main())
