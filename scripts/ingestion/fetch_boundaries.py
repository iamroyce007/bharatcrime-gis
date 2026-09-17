#!/usr/bin/env python
"""Download India ADM1/ADM2 boundaries from geoBoundaries (pinned release) into data/raw/boundaries.

Licences: ADM1 CC BY 2.5 IN (DataMeet / ECI); ADM2 ODbL 1.0 (Pathways Data / LGD).
Boundaries are for statistical aggregation only — not an authoritative depiction of India's borders.
"""
from __future__ import annotations

import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
DEST = ROOT / "data" / "raw" / "boundaries"
BASE = "https://github.com/wmgeolab/geoBoundaries/raw/9469f09/releaseData/gbOpen/IND"
FILES = {
    "geoBoundaries-IND-ADM1_simplified.geojson": f"{BASE}/ADM1/geoBoundaries-IND-ADM1_simplified.geojson",
    "geoBoundaries-IND-ADM2_simplified.geojson": f"{BASE}/ADM2/geoBoundaries-IND-ADM2_simplified.geojson",
}


def main() -> int:
    DEST.mkdir(parents=True, exist_ok=True)
    for name, url in FILES.items():
        target = DEST / name
        if target.exists() and "--force" not in sys.argv:
            print(f"exists  {target.relative_to(ROOT)}")
            continue
        print(f"fetch   {url}")
        with httpx.stream("GET", url, follow_redirects=True, timeout=120) as r:
            r.raise_for_status()
            with open(target, "wb") as fh:
                for chunk in r.iter_bytes():
                    fh.write(chunk)
        print(f"saved   {target.relative_to(ROOT)} ({target.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
