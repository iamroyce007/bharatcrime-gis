import pandas as pd
import pytest

from app.gis.normalization import normalize_text
from app.services import reference


@pytest.mark.parametrize("raw,expected", [
    ("Bihār", "bihar"), ("A & N Islands", "a and n islands"), ("  Tamil   Nādu ", "tamil nadu"), ("J&K", "j and k"), (None, ""),
])
def test_normalize_text(raw, expected):
    assert normalize_text(raw) == expected


@pytest.mark.parametrize("raw,code,method", [
    ("Maharashtra", "MH", "exact"), ("MAHARASHTRA", "MH", "exact"), ("Orissa", "OD", "alias"), ("Uttaranchal", "UK", "alias"),
    ("Pondicherry", "PY", "alias"), ("Delhi UT", "DL", "alias"), ("A & N Islands", "AN", "alias"), ("D&N Haveli", "DH", "alias"),
    ("Karnatka", "KA", "fuzzy"), ("Rājasthān", "RJ", "exact"),
])
def test_state_normalization(raw, code, method):
    m = reference.state_normalizer().match(raw)
    assert m.id == code
    assert m.method == method


def test_unknown_state_is_not_guessed():
    m = reference.state_normalizer().match("TOTAL (ALL INDIA)")
    assert not m.matched and m.method == "unmatched"


@pytest.mark.parametrize("raw,state,expected,method", [
    ("Bengaluru", "KA", "KA-bangalore", "alias"),
    ("Bangalore", "KA", "KA-bangalore", "exact"),
    ("Bombay", "MH", "MH-mumbai", "alias"),
    ("Calcutta", "WB", "WB-kolkata", "alias"),
    ("Gurugram", "HR", "HR-gurgaon", "alias"),
    ("Prayagraj", "UP", "UP-allahabad", "alias"),
    ("Hyderabad City", "TG", "TG-hydrabad", "alias"),
    ("PUNE COMMR.", "MH", "MH-pune", "commissionerate"),
    ("Aurangabad", "BR", "BR-aurangabad", "exact"),
    ("Aurangabad", "MH", "MH-aurangabad", "exact"),
    ("Pune District", "MH", "MH-pune", "exact"),
    ("Kozhikkode", "KL", "KL-kozhikode", "fuzzy"),
])
def test_district_normalization(raw, state, expected, method):
    m = reference.district_normalizer().match(raw, state, 2020)
    assert m.id == expected, m
    assert m.method == method


def test_duplicate_district_names_resolved_by_state():
    reg = reference.district_registry()
    dup_names = reg[reg["name"].duplicated(keep=False)]
    assert len(dup_names) > 0
    assert reg["id"].is_unique


def test_reorganised_state_lookup():
    # a pre-2014 Andhra Pradesh record for a district now in Telangana
    m = reference.district_normalizer().match("Karimnagar", "AP", 2010)
    assert m.id == "TG-karimnagar"
    assert m.method == "reorganised"


def test_reorganisation_not_applied_after_split():
    m = reference.district_normalizer().match("Karimnagar", "AP", 2020)
    assert not m.matched


@pytest.mark.parametrize("raw", ["G.R.P.", "GRP", "Railways", "CID", "Crime Branch", "TOTAL"])
def test_non_territorial_units(raw):
    m = reference.district_normalizer().match(raw, "MH", 2020)
    assert m.method == "non_territorial" and m.id is None


def test_unknown_district_reported_not_guessed():
    m = reference.district_normalizer().match("Example Nagar", "MP", 2020)
    assert m.method == "unmatched"


def test_all_aliases_point_to_real_districts():
    from app.core.config import get_settings
    from app.gis.normalization import load_district_aliases

    ids = set(reference.district_registry()["id"])
    aliases = load_district_aliases(get_settings().reference_dir / "district_aliases.csv")
    missing = [a for a in aliases if a["district_id"] not in ids]
    assert not missing, missing


def test_category_taxonomy_aliases_unique():
    lookup = reference.category_lookup()
    assert lookup["theft"] == "theft"
    assert lookup["hurt grevious hurt"] == "hurt"
    tax = pd.DataFrame(reference.category_taxonomy()["categories"])
    assert tax["id"].is_unique


# ---- NCRB police districts ------------------------------------------------------------------------------
class TestPoliceDistrictMatching:
    """NCRB reports by POLICE district, which does not line up with revenue districts: a district can be
    split into several police units, and the source writes some names back to front."""

    def test_direction_written_last_is_flipped(self):
        for raw, expected in [("Kameng East", "East Kameng"), ("Siang Upper", "Upper Siang"),
                              ("Subansiri Lower", "Lower Subansiri")]:
            m = reference.district_normalizer().match(raw, "AR", year=2023)
            assert m.name == expected, raw
            assert m.method == "alias" and "Direction written last" in " ".join(m.notes)

    def test_several_police_units_resolve_to_one_revenue_district(self):
        ids = {reference.district_normalizer().match(n, "RJ", year=2023).id
               for n in ["Jaipur", "Jaipur East", "Jaipur West", "Jaipur Rural", "Jaipur Crime", "Jaipur Metro"]}
        assert len(ids) == 1 and ids != {None}
        assert reference.district_normalizer().match("Jaipur East", "RJ", year=2023).method == "police_unit"

    def test_a_qualifier_never_overrides_a_real_district_name(self):
        """'East Godavari' and 'North Goa' must match themselves, not be stripped to a parent."""
        assert reference.district_normalizer().match("East Godavari", "AP", year=2023).method == "exact"
        assert reference.district_normalizer().match("North Goa", "GA", year=2023).method == "exact"
        assert reference.district_normalizer().match("West Godavari", "AP", year=2023).name == "West Godavari"

    def test_stripped_names_still_reach_the_alias_table(self):
        assert reference.district_normalizer().match("Ahmedabad City", "GJ", year=2023).name == "Ahmadabad"
        assert reference.district_normalizer().match("Belagavi District", "KA", year=2023).name == "Belgaum"

    def test_commissionerates_map_to_their_revenue_district(self):
        for raw, state, expected in [("Cyberabad Commissionerate", "TG", "Rangareddy"),
                                     ("Rachakonda Commissionerate", "TG", "Medchal"),
                                     ("CP Jalandhar", "PB", "Jalandhar"),
                                     ("Howrah PC", "WB", "Haora")]:
            m = reference.district_normalizer().match(raw, state, year=2023)
            assert m.name == expected, raw
            assert "boundaries may not coincide" in " ".join(m.notes)

    def test_units_without_a_boundary_are_flagged_not_guessed(self):
        for raw in ["Cyber Ahmedabad Range", "Special Task Force", "Intelligence Wing", "SCRB", "GRP"]:
            assert reference.district_normalizer().match(raw, "GJ", year=2023).method == "non_territorial", raw

    def test_districts_created_after_the_boundary_vintage_stay_unmatched(self):
        """AP's 2022 reorganisation and Rajasthan's 2023 districts have no boundary here — they must be
        reported, never fuzzy-matched onto a neighbour."""
        for raw, state in [("Alluri Sitharama Raju", "AP"), ("Dr BR Ambedkar Konaseema", "AP"),
                           ("Didwana-Kuchaman", "RJ"), ("Kotputli-Behror", "RJ")]:
            assert reference.district_normalizer().match(raw, state, year=2023).id is None, raw
