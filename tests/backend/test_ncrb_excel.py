"""Flattening NCRB's print-oriented .xlsx workbooks.

Fixtures are built in-memory with openpyxl so the tests pin the *layout* (side-by-side panels,
merged nested headers, 'State:' section rows) without shipping copies of NCRB's files. Where the
real 2023 workbooks are present, a second set of tests runs against them and is skipped otherwise.
"""
from pathlib import Path

import pandas as pd
import pytest

from app.services.ncrb_excel import read_ncrb_excel, read_district_table, read_state_panel, _grid

RAW = Path(__file__).resolve().parents[2] / "data" / "raw" / "ncrb" / "2023"
real = pytest.mark.skipif(not RAW.exists(), reason="NCRB workbooks not downloaded")


def write(tmp_path, rows, merges=(), name="t.xlsx"):
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    for r in rows:
        ws.append(list(r))
    for m in merges:
        ws.merge_cells(m)
    path = tmp_path / name
    wb.save(path)
    return path


def test_panel_layout_stitches_the_panels_on_state(tmp_path):
    """Two panels, each repeating SL | State/UT, with a measure merged over two sub-columns."""
    path = write(tmp_path, [
        ["TABLE 17A.2", None, None, None,          "TABLE 17A.2", None, None, None],
        ["SL", "State/UT", "Cases Reported", None,  "SL", "State/UT", "Final Report", None],
        [None, None, None, None,                   None, None, "FR False", "FR Mistake"],
        ["[1]", "[2]", "[3]", "[4]",               "[1]", "[2]", "[5]", "[6]"],
        ["STATES:", None, None, None,              "STATES:", None, None, None],
        [1, "Kerala", 100, 7,                      1, "Kerala", 11, 12],
        [2, "Goa", 200, 8,                         2, "Goa", 21, 22],
        [None, "TOTAL ALL INDIA", 300, 15,         None, "TOTAL ALL INDIA", 32, 34],
    ], merges=["C2:D2", "G2:H2"])
    out = read_state_panel(_grid(path))

    assert list(out["State/UT"]) == ["Kerala", "Goa"]           # the roll-up row is dropped
    assert "SL" not in " ".join(out.columns)
    # the merged heading is carried into its own sub-columns, and no further
    assert "Final Report - FR False" in out.columns and "Final Report - FR Mistake" in out.columns
    assert "Cases Reported" in out.columns
    kerala = out.set_index("State/UT").loc["Kerala"]
    assert kerala["Cases Reported"] == 100 and kerala["Final Report - FR False"] == 11


def test_district_layout_carries_the_state_down_its_block(tmp_path):
    path = write(tmp_path, [
        ["Districtwise IPC Crimes - 2023"],
        ["S. No", "State/UT/District", "Offences affecting the Human Body", None],
        [None, None, "Murder (Sec.302 IPC)", "Hurt (Total)"],
        [1, 2, 3, 4],
        ["State: Kerala", None, None, None],
        [1, "Ernakulam", 10, 20],
        [2, "Thrissur", 30, 40],
        [None, "Total Districts", 40, 60],
        ["State: Goa", None, None, None],
        [1, "North Goa", 5, 6],
    ], merges=["C2:D2"])
    out = read_district_table(_grid(path))

    assert len(out) == 3                                         # 'Total Districts' is not a district
    assert list(out["State/UT"]) == ["Kerala", "Kerala", "Goa"]
    assert list(out["District"]) == ["Ernakulam", "Thrissur", "North Goa"]
    assert "Offences affecting the Human Body - Murder (Sec.302 IPC)" in out.columns
    assert out.iloc[0]["Offences affecting the Human Body - Murder (Sec.302 IPC)"] == 10


def test_a_non_ncrb_sheet_is_rejected_rather_than_mangled(tmp_path):
    path = write(tmp_path, [["a", "b"], [1, 2]])
    with pytest.raises(ValueError, match="does not look like an NCRB table"):
        read_ncrb_excel(path)


# ---- against the real published workbooks ----------------------------------------------------------------
@real
@pytest.mark.parametrize("name,measures", [
    ("TABLE17A2.xlsx", ["cases_reported", "cases_chargesheeted", "cases_disposed_by_police"]),
    ("TABLE18A2.xlsx", ["cases_convicted", "trials_completed", "cases_pending_trial_end"]),
    ("TABLE19A6.xlsx", ["persons_arrested", "persons_convicted", "persons_chargesheeted"]),
])
def test_real_justice_tables_import_cleanly(name, measures):
    from app.services.justice import import_justice_table

    res = import_justice_table(read_ncrb_excel(RAW / name), year=2023, source_name=name)
    rep = res.report
    assert not rep["errors"] and not rep["unmapped_columns"], rep
    assert res.records.state_code.nunique() == 36                # 28 States + 8 UTs, none unknown
    assert set(measures) <= set(res.records["measure"])
    # every rate NCRB printed must survive recomputation from the counts
    assert rep["rate_validation"]["mismatches"] == 0, rep["rate_validation"]["examples"]


@real
def test_real_district_table_shape():
    df = read_ncrb_excel(RAW / "1DistrictwiseIPCCrimes20231.xlsx")
    assert {"State/UT", "District"} <= set(df.columns)
    assert df["State/UT"].nunique() == 36 and len(df) > 700
    assert not df["District"].str.contains("Total", case=False).any()
    assert df.columns[-1].endswith("Total Cognizable IPC crimes")
    counts = pd.to_numeric(df.iloc[:, -1], errors="coerce")
    assert counts.notna().all() and (counts >= 0).all()


@real
def test_charge_sheet_spelling_variants_map_to_one_measure():
    """NCRB writes 'Charge sheeted', 'ChargeSheeted' and 'Chargesheeted' in the same workbook."""
    from app.gis.normalization import header_key

    keys = {header_key(s) for s in ["Cases Charge sheeted (Col.16+Col.17)", "Cases ChargeSheeted",
                                    "Charge Sheets Submitted - Cases Charge sheeted", "Chargesheets submitted cases chargesheeted"]}
    assert all("chargesheet" in k and "charge sheet" not in k for k in keys)
