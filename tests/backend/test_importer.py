import json

import pandas as pd

from app.services.importer import DatasetMeta, detect_layout, import_crime_table, import_population_table, normalise_columns, write_dataset


def wide_table():
    return pd.DataFrame([
        {"STATE/UT": "KARNATAKA", "DISTRICT": "BENGALURU CITY", "YEAR": 2012, "MURDER": 10, "THEFT": "1,200", "TOTAL IPC CRIMES": 1300},
        {"STATE/UT": "KARNATAKA", "DISTRICT": "MYSURU", "YEAR": 2012, "MURDER": 3, "THEFT": 400, "TOTAL IPC CRIMES": 450},
        {"STATE/UT": "KARNATAKA", "DISTRICT": "MYSURU", "YEAR": 2012, "MURDER": 3, "THEFT": 400, "TOTAL IPC CRIMES": 450},  # duplicate
        {"STATE/UT": "KARNATAKA", "DISTRICT": "TOTAL", "YEAR": 2012, "MURDER": 13, "THEFT": 1600, "TOTAL IPC CRIMES": 1750},  # aggregate
        {"STATE/UT": "KARNATAKA", "DISTRICT": "G.R.P.", "YEAR": 2012, "MURDER": 0, "THEFT": 50, "TOTAL IPC CRIMES": 50},  # police unit
        {"STATE/UT": "KARNATAKA", "DISTRICT": "NOWHERE", "YEAR": 2012, "MURDER": 1, "THEFT": 1, "TOTAL IPC CRIMES": 2},  # unknown
        {"STATE/UT": "ATLANTIS", "DISTRICT": "X", "YEAR": 2012, "MURDER": 1, "THEFT": 1, "TOTAL IPC CRIMES": 2},  # unknown state
        {"STATE/UT": "KARNATAKA", "DISTRICT": "MYSURU", "YEAR": 2150, "MURDER": 1, "THEFT": 1, "TOTAL IPC CRIMES": 2},  # bad year
        {"STATE/UT": "KARNATAKA", "DISTRICT": "BELAGAVI", "YEAR": 2012, "MURDER": -4, "THEFT": "NA", "TOTAL IPC CRIMES": 2},  # invalid counts
    ])


def test_detect_wide_layout():
    df, _ = normalise_columns(wide_table())
    info = detect_layout(list(df.columns))
    assert info["layout"] == "wide"
    assert info["state"] == "state ut" and info["district"] == "district" and info["year"] == "year"
    assert info["category_columns"] == {"murder": "murder", "theft": "theft"}
    assert info["total_columns"] == ["total ipc crimes"]


def test_import_wide_table_validation():
    res = import_crime_table(wide_table(), max_year=2025)
    r = res.report
    rec = res.records
    assert r["unknown_states"] == ["ATLANTIS"]
    assert [d["district"] for d in r["unknown_districts"]] == ["NOWHERE"]
    assert r["duplicate_records"] == 2
    assert r["invalid_year_rows"] == 1
    assert r["invalid_count_values"] == 1 and r["missing_count_values"] == 1
    assert r["aggregate_rows_skipped"] == 1
    assert r["non_territorial_units"] == ["G.R.P."]
    theft_blr = rec[(rec.district_id == "KA-bangalore") & (rec.category_id == "theft")]["count"].tolist()
    assert theft_blr == [1200]  # thousands separator parsed
    assert rec[rec.match_method == "non_territorial"]["district_id"].isna().all()
    # totals are never stored as a category
    assert set(rec["category_id"]) == {"murder", "theft"}
    # no double counting from TOTAL row
    assert rec[rec.district_id.notna()]["count"].sum() == 10 + 1200 + 3 + 400


def test_import_long_table():
    df = pd.DataFrame({
        "State": ["Maharashtra", "Maharashtra", "Maharashtra"], "District": ["Pune", "Pune", "Pune"], "Year": [2020, 2020, 2020],
        "Crime Head": ["Theft", "Cyber Crimes", "Total IPC Crimes"], "Cases": [100, 20, 999],
    })
    res = import_crime_table(df, max_year=2025)
    assert res.report["detected_layout"] == "long"
    assert res.report["total_rows_skipped"] == 1
    assert dict(zip(res.records.category_id, res.records["count"])) == {"theft": 100, "cyber_crime": 20}


def test_personal_data_columns_rejected():
    df = pd.DataFrame({"State": ["Goa"], "District": ["North Goa"], "Year": [2020], "Theft": [5], "Name of Accused": ["x"]})
    res = import_crime_table(df, max_year=2025)
    assert any("personal data" in e for e in res.report["errors"])
    assert "name of accused" not in res.records.columns


def test_missing_required_columns():
    res = import_crime_table(pd.DataFrame({"foo": [1], "bar": [2]}))
    assert res.records.empty and res.report["errors"]


def test_population_import_lakhs():
    df = pd.DataFrame({"State/UT": ["Goa"], "District": ["North Goa"], "Year": [2020], "Population (in lakhs)": [8.18]})
    pop, rep = import_population_table(df)
    assert pop.iloc[0]["district_id"] == "GA-north-goa"
    assert abs(pop.iloc[0]["population"] - 818000) < 1


def test_write_dataset_without_population_warns(tmp_path):
    res = import_crime_table(wide_table(), max_year=2025)
    meta = DatasetMeta(dataset_id="t1", name="test", kind="uploaded")
    out = write_dataset(tmp_path / "t1", meta, res, source_files=["x.csv"])
    report = json.loads((out / "import_report.json").read_text())
    manifest = json.loads((out / "manifest.json").read_text())
    assert "⚠ Population denominator unavailable. Rate calculation disabled." in report["warnings"]
    assert manifest["kind"] == "uploaded" and manifest["notice"] is None


def test_demo_manifest_is_labelled(tmp_path):
    res = import_crime_table(wide_table(), max_year=2025)
    out = write_dataset(tmp_path / "d", DatasetMeta(dataset_id="d", name="demo", kind="demo"), res, source_files=[])
    manifest = json.loads((out / "manifest.json").read_text())
    assert manifest["notice"].startswith("DEMO DATA — NOT OFFICIAL NCRB DATA")
