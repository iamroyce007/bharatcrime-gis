"""Population reference layer: extraction invariants, indicators, denominators and the API.

These run against the built layer in data/processed/population. They assert relationships that must
hold for any correct build (totals, ranges, provenance) rather than pinning individual figures, so a
rebuild from a newer official source does not break them.
"""
import numpy as np
import pandas as pd
import pytest

from app.services import population
from app.services.analytics import AnalysisUnavailable

pytestmark = pytest.mark.skipif(not population.available(), reason="population layer not built")


def test_state_table_covers_every_state_and_year():
    df = population.state_table()
    assert df.state_code.nunique() == 36                      # 28 States + 8 UTs
    assert population.years() == list(range(2011, 2037))
    assert len(df) == 36 * 26 and not df.duplicated(["state_code", "year"]).any()
    assert (df.persons > 0).all() and (df.urban_persons <= df.persons).all()
    assert (df.males + df.females - df.persons).abs().max() <= 2000   # published rounding to thousands


def test_2011_matches_the_census_and_totals_are_consistent():
    df = population.state_table()
    census = pd.read_csv(population._dir().parent.parent / "external/population/census2011_state_pca.csv")
    base = df[df.year == 2011].set_index("state_code").persons
    cen = census.groupby("state_code").persons.sum()   # DNH and Daman & Diu merged into DH in 2020
    # Telangana and Ladakh were carved out after 2011, so the Census parent is compared to parent+child
    for parent, child in [("AP", "TG"), ("JK", "LA")]:
        assert base[parent] + base[child] == pytest.approx(cen[parent], rel=1e-4)
    for code in set(cen.index) - {"AP", "JK"}:
        assert base[code] == pytest.approx(cen[code], abs=1000), code
    assert abs(base.sum() - cen.sum()) < 2000


def test_growth_is_monotonic_for_india_and_share_sums_to_100():
    df = population.state_table()
    national = df.groupby("year").persons.sum()
    assert national.is_monotonic_increasing
    assert national[2026] > national[2011]
    for year in (2011, 2026, 2036):
        assert df[df.year == year].share_of_india_pct.sum() == pytest.approx(100, abs=0.01)


def test_district_table_is_census_2011_and_never_invents_a_count():
    df = population.district_table()
    assert len(df) == 735 and df.district_id.is_unique
    assert df.has_census_2011.sum() < len(df)                  # districts created after 2011 exist
    assert df.loc[~df.has_census_2011, "persons"].isna().all()
    assert df.loc[~df.has_census_2011, "persons_estimated"].isna().all()
    # Jaintia Hills and Karbi Anglong were split after 2011 and are not assigned to one successor,
    # so the district counts fall exactly that much short of the national Census total
    assert df.persons.sum() + 395_124 + 956_313 == 1_210_854_977
    assert (df.sex_ratio.dropna().between(500, 1200)).all()   # Daman 534, Mahe 1,184
    assert (df.literacy_rate_pct.dropna().between(20, 100)).all()


def test_estimated_district_population_sums_to_the_state_projection():
    df = population.district_table()
    state = population.state_population(population.default_year())
    by_state = df.groupby("state_code").persons_estimated.sum()
    for code, total in by_state.items():
        if code in state.index and total > 0:
            assert total == pytest.approx(state[code], rel=1e-3), code


@pytest.mark.parametrize("level,size", [("state", 36 * 26), ("national", 26)])
def test_denominator_shape(level, size):
    d = population.denominator(level)
    assert len(d) == size and d.index.names == ["id", "year"] and (d > 0).all()


def test_denominator_district_scales_census_by_state_growth():
    d = population.denominator("district")
    base = population.district_table().set_index("district_id").persons.dropna()
    assert d.xs(2011, level="year").round().astype(int).equals(base.round().astype(int).rename_axis("id"))
    assert (d.xs(2036, level="year") > 0).all()


def test_indicator_levels_are_enforced():
    with pytest.raises(AnalysisUnavailable, match="not available for district"):
        population.indicator("annual_growth_pct", "district")
    with pytest.raises(AnalysisUnavailable, match="not available for state"):
        population.indicator("literacy_rate_pct", "state")
    with pytest.raises(AnalysisUnavailable, match="Unknown indicator"):
        population.indicator("nope")
    with pytest.raises(AnalysisUnavailable, match="outside the projection range"):
        population.indicator("persons", "state", 1999)


def test_indicator_labels_projections_and_no_data():
    census = population.indicator("persons", "state", 2011)
    assert census["basis"] == "Census enumeration" and not census["warnings"]
    proj = population.indicator("persons", "state", 2026)
    assert proj["basis"] == "official projection" and any("projection" in w for w in proj["warnings"])
    assert proj["summary"]["with_data"] == 36
    assert proj["summary"]["total"] == pytest.approx(population.state_population(2026).sum())

    dist = population.indicator("persons", "district")
    assert dist["year"] == 2011 and dist["summary"]["with_data"] < dist["summary"]["areas"]
    assert any("no Census 2011 figure" in w for w in dist["warnings"])
    assert all(v["value"] is None or np.isfinite(v["value"]) for v in dist["values"])

    est = population.indicator("persons_estimated", "district", 2026)
    assert est["indicator"]["estimated"] and any("uniform growth" in w for w in est["warnings"])


def test_profile_ranks_and_unknown_area():
    delhi = population.profile("DL", 2026)
    density = next(i for i in delhi["indicators"] if i["id"] == "density_per_km2")
    assert delhi["level"] == "state" and density["rank"] == 1        # most densely populated State/UT
    district = population.profile("DL-north-east")
    assert district["level"] == "district" and district["as_of"] == "2011"
    assert next(i for i in district["indicators"] if i["id"] == "density_per_km2")["rank"] == 1
    with pytest.raises(AnalysisUnavailable, match="Unknown area"):
        population.profile("ZZ-nowhere")


def test_per_lakh():
    counts = pd.Series({"DL": 1000.0, "SK": 1000.0})
    out = population.per_lakh(counts, "state", 2026)
    assert out["DL"] == pytest.approx(1000 / population.state_population(2026)["DL"] * 1e5)
    assert out["SK"] > out["DL"]                                     # Sikkim has far fewer people than Delhi


# ---- API ------------------------------------------------------------------------------------------------
def test_api_catalog_carries_provenance_and_caveats(client):
    cat = client.get("/api/population/catalog").json()
    assert cat["current_year"] in cat["years"]
    ids = {i["id"] for i in cat["indicators"]}
    assert {"persons", "density_per_km2", "share_of_india_pct", "sex_ratio"} <= ids
    publishers = " ".join(s["publisher"] for s in cat["sources"])
    assert "National Commission on Population" in publishers and "Registrar General" in publishers
    assert all(s.get("url") for s in cat["sources"])
    assert any("not a measure of crime" in c or "not a measure" in c for c in cat["caveats"])
    assert "denominator" in cat["ethics_note"]


def test_api_indicator_and_errors(client):
    res = client.get("/api/population/indicator", params={"indicator": "density_per_km2", "level": "state", "year": 2026}).json()
    assert res["indicator"]["unit"] == "per km²" and len(res["values"]) == 36
    top = max(res["values"], key=lambda v: v["value"])
    assert top["id"] == "DL" and top["value"] > 10000
    assert client.get("/api/population/indicator", params={"indicator": "nope"}).status_code == 422
    assert client.get("/api/population/indicator", params={"indicator": "persons", "level": "planet"}).status_code == 422
    assert client.get("/api/population/profile/ZZ-nowhere").status_code == 404


def test_api_export_has_a_provenance_header(client):
    res = client.get("/api/population/export.csv", params={"level": "state", "year": 2026})
    assert res.status_code == 200
    header = [l for l in res.text.splitlines() if l.startswith("#")]
    assert any("Population Projections" in l for l in header) and any("caveat:" in l for l in header)
    body = pd.read_csv(pd.io.common.StringIO("\n".join(l for l in res.text.splitlines() if not l.startswith("#"))))
    assert len(body) == 36 and (body.year == 2026).all()
