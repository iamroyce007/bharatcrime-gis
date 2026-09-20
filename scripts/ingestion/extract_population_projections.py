#!/usr/bin/env python
"""Extract official population projections from the MoHFW / National Commission on Population report
"Population Projections for India and States 2011-2036" (Report of the Technical Group on Population
Projections, July 2020) into a tidy State/UT x year table.

    python scripts/ingestion/extract_population_projections.py \
        data/raw/population_projections/Report_Population_Projection_2019.pdf

Tables used
  Table 8  (pp. 47-59)   projected TOTAL population by sex, every year 2011-2036 ('000)
  Table 9  (pp. 60-72)   projected URBAN population by sex, every year 2011-2036 ('000)
  Table 21 (pp. 263-264) quinquennial totals with explicit row labels -- used as ground truth

Tables 8 and 9 print three States/UTs side by side with the name in a wrapped header cell, so the text
order of the header does not reliably follow the column order (e.g. on p.58 the columns are actually
Lakshadweep / Puducherry / A&N Islands). Column *numbers* are printed under the header and are stable,
so every column block is identified by matching its 2011/2016/2021/2026/2031/2036 values against the
labelled rows of Table 21 instead of by reading the header. A block that cannot be matched uniquely is
an error, not a guess.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

import pandas as pd  # noqa: E402

from app.services.reference import state_normalizer  # noqa: E402

ANCHORS = [2011, 2016, 2021, 2026, 2031, 2036]
YEARS = range(2011, 2037)
T21_PAGES = (263, 264)           # 1-based
T8_PAGES = range(47, 60)
T9_PAGES = range(60, 73)
NUM = re.compile(r"^-?[\d,]+$")


def _ints(tokens: list[str]) -> list[int]:
    return [int(t.replace(",", "")) for t in tokens]


def parse_table21(pdf) -> pd.DataFrame:
    """-> DataFrame [name, year, persons, males, females] from the labelled quinquennial table."""
    rows: dict[tuple[str, int], tuple[int, int, int]] = {}
    for page_no, years in zip(T21_PAGES, [ANCHORS[:3], ANCHORS[3:]]):
        for line in (pdf.pages[page_no - 1].extract_text() or "").split("\n"):
            tokens = line.strip().split()
            nums = [t for t in tokens if NUM.match(t)]
            if len(nums) < 9:
                continue
            values = _ints(nums[-9:])
            name = " ".join(tokens[: len(tokens) - 9]).strip()
            name = re.sub(r"^\d+\s*\d*\s*", "", name).strip(" *")   # drop the Sr.No. prefix
            if not name or name.startswith("Sr"):
                continue
            for i, year in enumerate(years):
                rows[(name, year)] = tuple(values[i * 3 : i * 3 + 3])
    df = pd.DataFrame([{"name": n, "year": y, "persons": v[0], "males": v[1], "females": v[2]}
                       for (n, y), v in rows.items()])
    return df.sort_values(["name", "year"]).reset_index(drop=True)


def parse_wide_table(pdf, pages) -> dict[int, dict[int, tuple[int, int, int]]]:
    """Table 8/9 layout -> {first column number of a block: {year: (persons, males, females)}}."""
    blocks: dict[int, dict[int, tuple[int, int, int]]] = {}
    for page_no in pages:
        text = pdf.pages[page_no - 1].extract_text() or ""
        # The whole numeric body is read as one token stream: some pages break a row across two lines.
        body = text.split("Females", 1)[-1].split("Female", 1)[-1]
        tokens = [t for t in body.split() if NUM.match(t)]
        if not tokens:
            raise ValueError(f"page {page_no}: no numeric rows found")
        # column-number line: '1' (the Year column) then one consecutive run, three numbers per block.
        # Its tokens can come out of order when the digits sit at slightly different heights, so the run
        # is rebuilt from its span rather than read in sequence.
        head, rest = None, None
        for width in (10, 7):                                   # 3 blocks, or 2 on the last page
            cand = _ints(tokens[:width])
            run = sorted(cand[1:])
            if cand[0] == 1 and run == list(range(run[0], run[0] + width - 1)):
                head, rest = run, tokens[width:]
                break
        if head is None:
            raise ValueError(f"page {page_no}: could not read the column-number row: {tokens[:12]}")
        n_blocks = len(head) // 3
        per_row = 1 + n_blocks * 3
        values = _ints(rest)
        if len(values) % per_row:                               # trailing page number
            values = values[: len(values) // per_row * per_row]
        for start in range(0, len(values), per_row):
            row = values[start : start + per_row]
            year = row[0]
            if year not in YEARS:
                raise ValueError(f"page {page_no}: unexpected year {year}")
            for b in range(n_blocks):
                blocks.setdefault(head[b * 3], {})[year] = tuple(row[1 + b * 3 : 4 + b * 3])
    return blocks


def match_blocks(blocks, truth: pd.DataFrame, tol: int = 3) -> dict[int, str]:
    """Identify each column block by its anchor-year values (never by the printed header).

    Table 8 and Table 21 are rounded independently, so a handful of values differ by 1 thousand
    (Goa 2011: 1,459 vs 1,458). A block must therefore agree with exactly one State/UT to within
    `tol` on all 18 anchor values, and disagree with every other one.
    """
    truth_key = {name: [tuple(g.loc[y, ["persons", "males", "females"]]) for y in ANCHORS]
                 for name, g in ((n, grp.set_index("year")) for n, grp in truth.groupby("name"))}
    out, problems = {}, []
    for col, series in sorted(blocks.items()):
        got = [series[y] for y in ANCHORS]
        fits = [(name, max(abs(a - b) for ga, ta in zip(got, ref) for a, b in zip(ga, ta)))
                for name, ref in truth_key.items()]
        close = sorted((d, name) for name, d in fits if d <= tol)
        if len(close) != 1:
            problems.append((col, got[0], [n for _, n in close] or min(fits, key=lambda f: f[1])[0]))
            continue
        out[col] = close[0][1]
    if problems:
        raise ValueError(f"column blocks not identifiable from Table 21: {problems}")
    if len(set(out.values())) != len(out):
        raise ValueError("two column blocks matched the same State/UT")
    worst = max((max(abs(a - b) for ga, ta in zip([blocks[c][y] for y in ANCHORS], truth_key[n])
                     for a, b in zip(ga, ta)), n) for c, n in out.items())
    print(f"  identified {len(out)} column blocks against Table 21 (largest rounding difference "
          f"{worst[0]} thousand, {worst[1]})")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf", nargs="?", type=Path,
                    default=ROOT / "data/raw/population_projections/Report_Population_Projection_2019.pdf")
    ap.add_argument("--out", type=Path, default=ROOT / "data/external/population/ncp_projections_state_2011_2036.csv")
    args = ap.parse_args()

    import pdfplumber

    with pdfplumber.open(args.pdf) as pdf:
        truth = parse_table21(pdf)
        total = parse_wide_table(pdf, T8_PAGES)
        urban = parse_wide_table(pdf, T9_PAGES)
    names = match_blocks(total, truth)
    print(f"Table 21: {truth.name.nunique()} labelled units · Table 8: {len(total)} column blocks, all identified")
    # Table 9 prints the same column numbers as Table 8, so the same mapping applies; urban <= total checks it.
    if set(urban) != set(names):
        raise SystemExit(f"Table 9 column numbers differ from Table 8: {sorted(set(urban) ^ set(names))}")

    norm = state_normalizer()
    rows, unknown = [], []
    for col, name in names.items():
        if name.upper() == "INDIA":                             # national total, recomputed from the parts
            continue
        match = norm.match(name)
        if not match.matched or match.method == "fuzzy":
            unknown.append(f"{name} ({match.method}{'' if match.matched else ''}"
                           f"{' -> ' + str(match.name) if match.matched else ''})")
            continue
        for year in YEARS:
            p, m, f = total[col][year]
            up, um, uf = urban[col][year]
            if up > p:
                raise SystemExit(f"{name} {year}: urban {up} exceeds total {p} — column mapping is wrong")
            rows.append({"state_code": match.id, "source_name": name, "year": year,
                         "persons": p * 1000, "males": m * 1000, "females": f * 1000,
                         "urban_persons": up * 1000, "urban_males": um * 1000, "urban_females": uf * 1000})
    if unknown:
        raise SystemExit(f"unrecognised State/UT names: {unknown}")

    df = pd.DataFrame(rows)
    merged = df.groupby("state_code").source_name.nunique()
    for code in merged[merged > 1].index:                       # DNH + Daman & Diu -> DH (UT merger, 2020)
        print(f"  {code}: summing {sorted(df[df.state_code == code].source_name.unique())} (merged UT)")
    out = (df.drop(columns="source_name").groupby(["state_code", "year"], as_index=False).sum()
             .sort_values(["state_code", "year"]))
    out["urban_share_pct"] = (out.urban_persons / out.persons * 100).round(2)
    out["sex_ratio"] = (out.females / out.males * 1000).round(1)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(args.out, index=False)

    india = truth[(truth.name == "INDIA")].set_index("year").persons * 1000
    print(f"\n{len(out):,} rows · {out.state_code.nunique()} States/UTs · years {out.year.min()}-{out.year.max()}")
    for year in (2011, 2026, 2036):
        s = int(out[out.year == year].persons.sum())
        print(f"  {year}: sum of States/UTs {s:,}  ·  Table 21 INDIA {int(india[year]):,}  ·  diff {s - int(india[year]):+,}")
    print(f"\nwrote {args.out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
