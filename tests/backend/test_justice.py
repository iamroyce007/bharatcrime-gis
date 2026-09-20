"""Justice-outcome importer, aggregation and API tests. Fixtures use NCRB header layouts with invented numbers."""
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from app.gis.normalization import header_key
from app.services import justice

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "ncrb"


def load(name, **kw):
    return justice.import_justice_table(pd.read_csv(FIX / name), source_name=name, **kw)


@pytest.mark.parametrize("raw,expected", [
    ("Total Cases for Trial (Col.3+Col.4) - (Col. 5)", "total cases for trial"),
    ("Cases Pending Invsgn.at end of the year (Col.6-9-19-20) (Col.22)", "cases pending invsgn at end of the year"),
    ("chargesheeting_rate__col_18__19_100____col__23_", "chargesheeting rate"),
    ("Conviction Rate (Col.22=Col.16/ Col.19) *100", "conviction rate"),
    ("Murder (Sec.302 IPC)", "murder"),
    ("Cases Not Investigated Under 157_1_b CRPC (Col.7)", "cases not investigated under 157 1 b crpc"),
])
def test_header_key(raw, expected):
    assert header_key(raw) == expected


def test_police_table():
    r = load("police_disposal_ipc_2023.csv")
    rep = r.report
    assert rep["stage"] == "police" and not rep["unmapped_columns"] and not rep["errors"]
    assert rep["year_source"] == "file name" and rep["years"] == [2023]
    assert rep["aggregate_state_rows_skipped"] == 1
    assert set(r.records["state_code"]) == {"KL", "OD", "DL"}  # Orissa and 'Delhi UT' via aliases
    assert {"cases_chargesheeted", "cases_disposed_by_police", "published_police_pendency_rate"} <= set(r.records["measure"])
    assert rep["rate_validation"]["checked"] > 0 and rep["rate_validation"]["mismatches"] == 0


def test_court_table_ignores_state_category_column_and_flags_published_mismatch():
    r = load("court_disposal_ipc_2020.csv")
    rep = r.report
    assert rep["stage"] == "court" and rep["ignored_columns"] == ["Category"]
    assert (r.records["category_id"] == justice.TOTAL).all()
    assert "published_court_pendency_rate" in set(r.records["measure"])  # ambiguous 'pendency percentage' resolved by stage
    ex = rep["rate_validation"]["examples"]
    assert rep["rate_validation"]["mismatches"] == 1 and ex[0]["state_code"] == "OD" and ex[0]["published"] == 45.0
    assert ex[0]["recomputed"] == 30.0


def test_persons_table_uses_totals_only():
    r = load("persons_arrested_disposal_ipc_2020.csv")
    assert r.report["stage"] == "persons"
    assert len(r.report["sex_disaggregated_columns_not_imported"]) == 10
    kl = r.records[(r.records.state_code == "KL")].set_index("measure")["value"]
    assert kl["persons_arrested"] == 1200 and kl["persons_convicted"] == 300


def test_api_field_name_headers():
    r = load("court_disposal_ipc_api_style_2021.csv")
    assert not r.report["unmapped_columns"] and r.report["years"] == [2021]
    assert r.report["rate_validation"]["mismatches"] == 0


def test_year_required():
    df = pd.read_csv(FIX / "court_disposal_ipc_2020.csv")
    r = justice.import_justice_table(df, source_name="court_disposal.csv")
    assert r.records.empty and any("year" in e for e in r.report["errors"])
    assert not justice.import_justice_table(df, year=2020).records.empty


def test_rejects_personal_data_and_invalid_values():
    df = pd.DataFrame({"State/UT": ["Kerala", "Goa"], "Persons Arrested - Total": [10, -3], "Conviction Rate": [120, 50], "Name of Accused": ["x", "y"]})
    r = justice.import_justice_table(df, year=2022)
    assert any("personal data" in e for e in r.report["errors"])
    assert r.report["invalid_count_values"] == 1 and r.report["invalid_rate_values"] == 1


def test_aggregation_is_ratio_of_sums_not_mean_of_ratios():
    r = load("court_disposal_ipc_2020.csv")
    nat = justice.compute_rate(justice.aggregate_measures(r.records, "national"), "conviction_rate").iloc[0]
    # KL 300/500, OD 30/100, DL 150/300 -> 480/900 = 53.33 (mean of ratios would be 50.0)
    assert nat["numerator"] == 480 and nat["denominator"] == 900
    assert nat["value"] == pytest.approx(53.333, abs=1e-3)


def test_totals_preferred_over_crime_heads_and_state_rows_over_districts():
    recs = pd.DataFrame([
        # state-level total row and crime-head rows for the same state-year
        {"state_code": "KL", "district_id": None, "unit_name": "Kerala", "year": 2022, "category_id": "__total__", "measure": "persons_arrested", "value": 100, "match_method": "state_level"},
        {"state_code": "KL", "district_id": None, "unit_name": "Kerala", "year": 2022, "category_id": "theft", "measure": "persons_arrested", "value": 40, "match_method": "state_level"},
        {"state_code": "KL", "district_id": None, "unit_name": "Kerala", "year": 2022, "category_id": "murder", "measure": "persons_arrested", "value": 10, "match_method": "state_level"},
        # district rows that must not be added to the published state figure
        {"state_code": "KL", "district_id": "KL-ernakulam", "unit_name": "Ernakulam", "year": 2022, "category_id": "__total__", "measure": "persons_arrested", "value": 30, "match_method": "exact"},
        # a state with only crime heads: summed
        {"state_code": "GA", "district_id": None, "unit_name": "Goa", "year": 2022, "category_id": "theft", "measure": "persons_arrested", "value": 7, "match_method": "state_level"},
        {"state_code": "GA", "district_id": None, "unit_name": "Goa", "year": 2022, "category_id": "murder", "measure": "persons_arrested", "value": 3, "match_method": "state_level"},
    ])
    state = justice.aggregate_measures(recs, "state")["persons_arrested"]
    assert state[("KL", 2022)] == 100 and state[("GA", 2022)] == 10
    assert justice.aggregate_measures(recs, "state", "theft")["persons_arrested"][("KL", 2022)] == 40
    assert justice.aggregate_measures(recs, "district")["persons_arrested"][("KL-ernakulam", 2022)] == 30


def test_missing_component_gives_nan_not_zero():
    wide = pd.DataFrame({"cases_convicted": [10.0, 5.0], "trials_completed": [20.0, np.nan]},
                        index=pd.MultiIndex.from_tuples([("A", 2020), ("B", 2020)], names=["id", "year"]))
    out = justice.compute_rate(wide, "conviction_rate")
    assert out.loc[("A", 2020), "value"] == 50 and np.isnan(out.loc[("B", 2020), "value"])


def test_population_rate_and_availability():
    r = load("persons_arrested_disposal_ipc_2020.csv")
    avail = justice.rate_availability(r.records, has_population=False)
    assert avail["person_conviction_rate"]["available"]
    assert not avail["arrests_per_100k"]["available"] and "Population" in avail["arrests_per_100k"]["reason"]
    assert not avail["conviction_rate"]["available"] and "cases_convicted" in avail["conviction_rate"]["reason"]
    wide = justice.aggregate_measures(r.records, "state")
    pop = pd.Series({("KL", 2020): 3.5e7}).rename_axis(["id", "year"])
    per100k = justice.compute_rate(wide, "arrests_per_100k", pop)
    assert per100k.loc[("KL", 2020), "value"] == pytest.approx(1200 / 3.5e7 * 1e5)
    assert np.isnan(per100k.loc[("OD", 2020), "value"])


def test_person_conviction_rate():
    r = load("persons_arrested_disposal_ipc_2020.csv")
    out = justice.compute_rate(justice.aggregate_measures(r.records, "state"), "person_conviction_rate")
    assert out.loc[("KL", 2020), "value"] == pytest.approx(300 / (300 + 30 + 270) * 100)


# ---- API ------------------------------------------------------------------------------------------------
@pytest.fixture()
def justice_dataset(tmp_path, monkeypatch, client):
    from app.core.cache import clear_all_caches
    from app.core.config import get_settings
    from app.services.importer import DatasetMeta, ImportResult, write_dataset
    from app.services.store import get_store

    frames = [load(n).records for n in ["police_disposal_ipc_2023.csv", "court_disposal_ipc_2020.csv", "persons_arrested_disposal_ipc_2020.csv", "court_disposal_ipc_api_style_2021.csv"]]
    empty = ImportResult(pd.DataFrame(columns=["state_code", "district_id", "unit_name", "year", "category_id", "count", "match_method"]), None, {"warnings": [], "errors": []})
    write_dataset(tmp_path / "test_justice", DatasetMeta(dataset_id="test_justice", name="fixture justice", kind="uploaded"),
                  empty, source_files=[], justice=pd.concat(frames, ignore_index=True), justice_reports=[{"source": "fixtures"}])
    settings = get_settings()
    original = type(settings).dataset_dirs
    monkeypatch.setattr(type(settings), "dataset_dirs", property(lambda self: original.fget(self) + [tmp_path]))
    get_store().refresh()
    clear_all_caches()
    yield "test_justice"
    monkeypatch.undo()
    get_store().refresh()
    clear_all_caches()


def test_api_justice_catalog_and_rates(client, justice_dataset):
    assert any(d["dataset_id"] == justice_dataset for d in client.get("/api/justice/datasets").json())
    cat = client.get("/api/justice/catalog", params={"dataset": justice_dataset}).json()["data"]
    assert cat["years"] == [2020, 2021, 2023]
    rates = {r["id"]: r for r in cat["rates"]}
    # NCRB State/UT tables carry no population, so the denominator comes from the official projections
    assert rates["conviction_rate"]["available"] and rates["arrests_per_100k"]["available"]
    assert cat["population_source"] == "reference" and "projection" in cat["population_note"]
    res = client.get("/api/justice/rates", params={"dataset": justice_dataset, "rate": "conviction_rate", "year": 2020}).json()["data"]
    od = next(v for v in res["values"] if v["id"] == "OD")
    assert od["value"] == 30.0 and od["published"] == 45.0
    assert res["national"]["value"] == pytest.approx(53.333, abs=1e-3)
    cs = client.get("/api/justice/rates", params={"dataset": justice_dataset, "rate": "chargesheeting_rate"}).json()["data"]
    assert cs["year"] == 2023 and all(v["value"] is None or 0 <= v["value"] <= 100 for v in cs["values"])


def test_api_justice_trends_export_and_errors(client, justice_dataset):
    tr = client.get("/api/justice/trends", params={"dataset": justice_dataset, "rate": "conviction_rate", "ids": "KL"}).json()["data"]
    assert [s["id"] for s in tr["series"]] == ["IN", "KL"]
    assert [p["year"] for p in tr["series"][1]["points"]] == [2020, 2021]
    csv = client.get("/api/justice/export.csv", params={"dataset": justice_dataset, "year": 2020})
    assert csv.status_code == 200 and "conviction_rate" in csv.text
    assert client.get("/api/justice/rates", params={"dataset": justice_dataset, "rate": "nope"}).status_code == 422
    assert client.get("/api/justice/catalog", params={"dataset": "demo_synthetic_v1"}).status_code == 404


def test_population_denominator_comes_from_the_reference_layer(client, justice_dataset):
    """A justice-only dataset has no population of its own; rates fall back to the official projections
    and say so, rather than silently reporting no data."""
    from app.services import population

    res = client.get("/api/justice/rates", params={"dataset": justice_dataset, "rate": "arrests_per_100k", "year": 2020}).json()["data"]
    kl = next(v for v in res["values"] if v["id"] == "KL")
    assert kl["denominator"] == population.denominator("state")[("KL", 2020)]
    assert kl["value"] == pytest.approx(1200 / kl["denominator"] * 1e5, abs=1e-3)
    assert any("Denominator:" in w for w in res["warnings"])


def test_justice_only_dataset_is_not_default_for_crime_pages(client, justice_dataset):
    from app.services.store import get_store

    assert get_store().default_dataset_id() == "demo_synthetic_v1"
