"""Read the .xlsx tables NCRB publishes on ncrb.gov.in into flat frames the importers understand.

NCRB's workbooks are laid out for printing, not for parsing, in two shapes:

  panel      17A.2 / 18A.2 / 19A.6 and friends: the columns are split into several side-by-side
             panels, each repeating `SL | State/UT` before its own group of measures, with the
             measure name on one row and its sub-measures (or Male/Female/Transgender/Total) on
             the next, and a `[n]` column-number row underneath.
  district   the district-wise releases: a header nested up to four rows deep, a column-number
             row, then `State: <name>` marker rows separating blocks of districts.

Both rely on merged cells, so the sheet is read through openpyxl and every merged range is filled
with its own value before anything is interpreted — forward-filling a row instead would bleed a
heading across the panel boundary next to it.

Nothing here decides what a column *means*; that stays in `justice.py` and `importer.py`. This
module only undoes the presentation.
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

STATE_COL = re.compile(r"^state\s*/?\s*ut$", re.I)
# the unit column is "State/UT/District", "State/District" or plain "District" depending on the release
DISTRICT_COL = re.compile(r"^(state\s*/?\s*(ut\s*/?\s*)?)?district$", re.I)
SERIAL_COL = re.compile(r"^(sl|s\.?\s*no\.?|sr\.?\s*no\.?)$", re.I)
COLNUM = re.compile(r"^\[?\d+\]?$")
SECTION = re.compile(r"^(state|union\s*territory|ut)\s*:\s*(.+)$", re.I)
# rows that are section labels or published aggregates rather than a reporting unit
SKIP_UNIT = re.compile(r"^(states?|union\s*territories?|uts?|total.*|grand\s*total|all\s*india)\s*:?\s*$", re.I)


def _grid(path: Path | str, sheet: int | str = 0) -> pd.DataFrame:
    """The sheet as strings, with every merged range filled with the range's value."""
    import openpyxl

    wb = openpyxl.load_workbook(path, data_only=True, read_only=False)
    ws = wb.worksheets[sheet] if isinstance(sheet, int) else wb[sheet]
    grid = [[c.value for c in row] for row in ws.iter_rows(max_row=ws.max_row, max_col=ws.max_column)]
    for rng in ws.merged_cells.ranges:
        value = grid[rng.min_row - 1][rng.min_col - 1]
        for r in range(rng.min_row - 1, rng.max_row):
            for c in range(rng.min_col - 1, rng.max_col):
                grid[r][c] = value
    wb.close()
    return pd.DataFrame(grid)


def _text(value) -> str:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def _header_rows(grid: pd.DataFrame, key: re.Pattern) -> tuple[int, int]:
    """(first header row, column-number row). The column-number row ends the header."""
    head = next((r for r in range(min(12, len(grid)))
                 if any(key.match(_text(v)) for v in grid.iloc[r])), None)
    if head is None:
        raise ValueError("no header row: this does not look like an NCRB table")
    for r in range(head + 1, min(head + 8, len(grid))):
        cells = [_text(v) for v in grid.iloc[r] if _text(v)]
        if cells and sum(bool(COLNUM.match(c)) for c in cells) >= 0.8 * len(cells):
            return head, r
    raise ValueError("no column-number row under the header")


def _labels(grid: pd.DataFrame, head: int, numbers: int) -> list[str]:
    """One name per column: the header rows joined top-down, duplicates removed."""
    out = []
    for c in range(grid.shape[1]):
        parts: list[str] = []
        for r in range(head, numbers):
            t = _text(grid.iat[r, c])
            if t and t not in parts and not COLNUM.match(t):
                parts.append(t)
        out.append(" - ".join(parts))
    return out


def read_state_panel(grid: pd.DataFrame) -> pd.DataFrame:
    """Side-by-side panels keyed by State/UT -> one row per State/UT."""
    head, numbers = _header_rows(grid, STATE_COL)
    labels = _labels(grid, head, numbers)
    key_cols = [c for c, l in enumerate(labels) if STATE_COL.match(l)]
    if not key_cols:
        raise ValueError("no State/UT column")
    body = grid.iloc[numbers + 1 :]

    panels = []
    for i, key in enumerate(key_cols):
        end = key_cols[i + 1] if i + 1 < len(key_cols) else grid.shape[1]
        value_cols = [c for c in range(key, end) if c != key and not SERIAL_COL.match(labels[c]) and labels[c]]
        frame = body.iloc[:, [key, *value_cols]].copy()
        frame.columns = ["State/UT", *[labels[c] for c in value_cols]]
        frame["State/UT"] = frame["State/UT"].map(_text)
        frame = frame[(frame["State/UT"] != "") & ~frame["State/UT"].str.match(SKIP_UNIT)]
        panels.append(frame.drop_duplicates(subset="State/UT").set_index("State/UT"))

    out = pd.concat(panels, axis=1)
    out = out.loc[:, ~out.columns.duplicated()]
    return out.reset_index()


def read_district_table(grid: pd.DataFrame) -> pd.DataFrame:
    """Header nested over `State: <name>` blocks -> one row per district with its State/UT."""
    head, numbers = _header_rows(grid, DISTRICT_COL)
    labels = _labels(grid, head, numbers)
    unit_col = next(c for c, l in enumerate(labels) if DISTRICT_COL.match(l))
    value_cols = [c for c, l in enumerate(labels)
                  if c != unit_col and l and not SERIAL_COL.match(l) and not DISTRICT_COL.match(l)]

    rows, state = [], None
    for _, raw in grid.iloc[numbers + 1 :].iterrows():
        first, unit = _text(raw.iloc[0]), _text(raw.iloc[unit_col])
        section = SECTION.match(first) or SECTION.match(unit)
        if section:
            state = section.group(2).strip()
            continue
        if not unit or SKIP_UNIT.match(unit) or state is None:
            continue
        rows.append({"State/UT": state, "District": unit,
                     **{labels[c]: raw.iloc[c] for c in value_cols}})
    if not rows:
        raise ValueError("no district rows found under any 'State:' heading")
    return pd.DataFrame(rows)


def read_ncrb_excel(path: Path | str, sheet: int | str = 0) -> pd.DataFrame:
    """Flatten an NCRB workbook, detecting which of the two layouts it uses."""
    grid = _grid(path, sheet)
    # `State: <name>` rows separating blocks of districts are what makes it a district release
    if any(SECTION.match(_text(v)) for r in range(min(40, len(grid))) for v in grid.iloc[r]):
        return read_district_table(grid)
    return read_state_panel(grid)


def is_ncrb_workbook(path: Path | str) -> bool:
    return str(path).lower().endswith((".xlsx", ".xlsm"))


def select_district_categories(df: pd.DataFrame, spec: dict, year: int) -> tuple[pd.DataFrame, dict]:
    """Pick the mapped crime-head columns out of a flattened district table -> long rows.

    NCRB prints a sub-total at every level of its crime-head hierarchy, so the columns are chosen by
    published column number from `spec` rather than by matching names, and each one's header must still
    contain the fragment recorded with it. The category left over ('other_ipc') is the published total
    minus everything mapped: if that residual is ever negative the selection overlaps and the caller
    is told, instead of the double count reaching the dataset.
    """
    report: dict = {"spec_columns": len(spec["categories"]), "warnings": [], "errors": []}
    units = [c for c in spec["unit_columns"] if c in df.columns]
    if len(units) < 2:
        report["errors"].append(f"unit columns {spec['unit_columns']} not found")
        return pd.DataFrame(), report
    value_cols = [c for c in df.columns if c not in units]

    def pick(col_no: int, expect: str, what: str) -> str | None:
        # column 1 is the serial number and column 2 the unit, so the value columns start at 3
        idx = col_no - 1 - len(units)
        if not 0 <= idx < len(value_cols):
            report["errors"].append(f"{what}: column {col_no} is outside this sheet ({len(value_cols)} value columns)")
            return None
        name = value_cols[idx]
        if expect.lower() not in name.lower():
            report["errors"].append(f"{what}: column {col_no} is {name!r}, expected it to contain {expect!r} — "
                                    "the table layout has changed, mapping aborted")
            return None
        return name

    total_col = pick(spec["total"]["col"], spec["total"]["expect"], "total")
    chosen = {cat: pick(c["col"], c["expect"], cat) for cat, c in spec["categories"].items()}
    if report["errors"] or total_col is None:
        return pd.DataFrame(), report

    numeric = df[[*units, total_col, *chosen.values()]].copy()
    for c in numeric.columns[len(units):]:
        numeric[c] = pd.to_numeric(numeric[c].astype(str).str.replace(",", "", regex=False), errors="coerce")

    mapped_sum = numeric[list(chosen.values())].sum(axis=1)
    residual = numeric[total_col] - mapped_sum
    negative = int((residual < 0).sum())
    if negative:
        worst = numeric.loc[residual.idxmin(), units].tolist()
        report["errors"].append(
            f"mapped crime heads exceed the published total in {negative} districts (worst: {worst}) — "
            "the column selection double counts; fix ncrb_district_columns before importing")
        return pd.DataFrame(), report

    long = numeric.melt(id_vars=units, value_vars=list(chosen.values()), var_name="column", value_name="Count")
    long["Category"] = long["column"].map({v: k.replace("_", " ") for k, v in chosen.items()})
    leftover = numeric[units].assign(Count=residual, Category=spec["residual_category"].replace("_", " "))
    out = pd.concat([long.drop(columns="column"), leftover], ignore_index=True)
    out["Year"] = year
    out = out.rename(columns={units[1]: "District"})
    out = out[out["Count"].notna()]

    report["districts"] = int(df.shape[0])
    report["categories_emitted"] = int(out["Category"].nunique())
    report["published_total"] = int(numeric[total_col].sum())
    report["residual_share_pct"] = round(float(residual.sum() / numeric[total_col].sum() * 100), 2)
    report["note"] = spec.get("excluded_note")
    return out[["State/UT", "District", "Year", "Category", "Count"]], report
