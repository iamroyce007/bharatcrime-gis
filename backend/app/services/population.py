"""Official population reference layer: State/UT projections and Census 2011 district detail.

Built by scripts/processing/build_population.py from
  - Population Projections for India and States 2011-2036 (Technical Group, National Commission on
    Population / MoHFW, July 2020) -- State/UT, every year 2011-2036, the same series NCRB uses as a
    rate denominator between censuses;
  - Census of India 2011 Primary Census Abstract -- district detail.

The layer is reference data and does not belong to a crime dataset, so it is loaded once and shared.
Nothing here is a measure of crime: population is a denominator, and a dense or populous district is
not a dangerous one.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from app.analytics.metrics import class_breaks
from app.core.config import get_settings
from app.services.analytics import AnalysisUnavailable

ETHICS_NOTE = ("Population figures describe how many people live in an area. They are used as rate "
               "denominators and as context; they are not crime measures and say nothing about safety.")


class Indicator:
    """One mappable population measure."""

    def __init__(self, id: str, label: str, column: str, unit: str, level: str, decimals: int = 1,
                 description: str = "", estimated: bool = False):
        self.id, self.label, self.column, self.unit = id, label, column, unit
        self.level, self.decimals, self.description, self.estimated = level, decimals, description, estimated

    def as_dict(self) -> dict:
        return {"id": self.id, "label": self.label, "unit": self.unit, "levels": list(self.level),
                "decimals": self.decimals, "description": self.description, "estimated": self.estimated}


# level: "s" = available for States/UTs, "d" = for districts, "sd" = both
INDICATORS = [
    Indicator("persons", "Population", "persons", "people", "sd", 0,
              "Total population. State/UT figures follow the official projection for the selected year; "
              "district figures are Census 2011 counts."),
    Indicator("density_per_km2", "People per km²", "density_per_km2", "per km²", "sd", 0,
              "Population divided by the area of the boundary drawn on this map."),
    Indicator("share_of_india_pct", "Share of India", "share_of_india_pct", "%", "sd", 2,
              "Percentage of India's population living in this area."),
    Indicator("urban_share_pct", "Urban population", "urban_share_pct", "%", "sd", 1,
              "Percentage of the population living in urban areas."),
    Indicator("sex_ratio", "Sex ratio", "sex_ratio", "females per 1,000 males", "sd", 0,
              "Females per 1,000 males."),
    Indicator("growth_since_2011_pct", "Growth since 2011", "growth_since_2011_pct", "%", "s", 1,
              "Projected change in population since the 2011 Census."),
    Indicator("annual_growth_pct", "Annual growth", "annual_growth_pct", "% per year", "s", 2,
              "Projected change over the previous year."),
    Indicator("literacy_rate_pct", "Literacy rate", "literacy_rate_pct", "%", "d", 1,
              "Literates as a percentage of the population aged 7 and above (Census 2011)."),
    Indicator("work_participation_pct", "Work participation", "work_participation_pct", "%", "d", 1,
              "Workers as a percentage of the total population (Census 2011)."),
    Indicator("avg_household_size", "Household size", "avg_household_size", "people", "d", 2,
              "Average number of people per household (Census 2011)."),
    Indicator("child_share_pct", "Children aged 0–6", "child_share_pct", "%", "d", 1,
              "Children aged 0–6 as a percentage of the population (Census 2011)."),
    Indicator("persons_estimated", "Population (estimated)", "persons_estimated", "people", "d", 0,
              "Census 2011 district count scaled by its State/UT's projected growth. An estimate: it assumes "
              "growth was uniform inside the State/UT and ignores district boundary changes since 2011.",
              estimated=True),
    Indicator("density_estimated_per_km2", "People per km² (estimated)", "density_estimated_per_km2", "per km²", "d", 0,
              "Estimated current population divided by the mapped area. Carries the same caveats as the "
              "estimated population.", estimated=True),
]
BY_ID = {i.id: i for i in INDICATORS}


def _dir() -> Path:
    return get_settings().data_dir / "processed" / "population"


@lru_cache(maxsize=1)
def manifest() -> dict:
    path = _dir() / "manifest.json"
    if not path.exists():
        raise AnalysisUnavailable(
            "The population layer has not been built. Run scripts/ingestion/extract_population_projections.py, "
            "scripts/ingestion/extract_census2011_pca.py and scripts/processing/build_population.py.")
    return json.loads(path.read_text())


@lru_cache(maxsize=1)
def state_table() -> pd.DataFrame:
    manifest()
    return pd.read_csv(_dir() / "state_population.csv")


@lru_cache(maxsize=1)
def district_table() -> pd.DataFrame:
    manifest()
    return pd.read_csv(_dir() / "district_population.csv")


def available() -> bool:
    try:
        manifest()
        return True
    except AnalysisUnavailable:
        return False


def years() -> list[int]:
    return sorted(int(y) for y in state_table().year.unique())


def default_year() -> int:
    return int(manifest()["current_year"])


def state_population(year: int | None = None) -> pd.Series:
    """State/UT code -> projected population for `year` (official projection; 2011 is the Census)."""
    df = state_table()
    y = default_year() if year is None else year
    if y not in set(df.year):
        y = min(years(), key=lambda c: abs(c - y))
    return df[df.year == y].set_index("state_code").persons.astype(float)


def state_population_by_year() -> pd.Series:
    """(state_code, year) -> population, for per-year rate denominators."""
    df = state_table()
    return df.set_index(["state_code", "year"]).persons.astype(float)


def district_population(year: int | None = None, *, estimated: bool = True) -> pd.Series:
    """District id -> population. Census 2011 counts, optionally scaled to `year` (an estimate)."""
    df = district_table()
    if not estimated:
        return df.set_index("district_id").persons.astype(float).dropna()
    y = default_year() if year is None else year
    factor = state_population(y) / state_population(2011)
    scaled = df.persons.astype(float) * df.state_code.map(factor)
    return pd.Series(scaled.values, index=df.district_id).dropna()


def _clean(value):
    if value is None or (isinstance(value, float) and (np.isnan(value) or np.isinf(value))):
        return None
    return float(value)


def catalog() -> dict:
    m = manifest()
    df = district_table()
    return {
        "years": years(),
        "current_year": default_year(),
        "indicators": [i.as_dict() for i in INDICATORS],
        "levels": {
            "state": {"count": int(state_table().state_code.nunique()), "years": m["state_years"],
                      "source": "official projection (Census 2011 for 2011)"},
            "district": {"count": int(len(df)), "with_census_2011": int(df.has_census_2011.sum()),
                         "without_census_2011": int((~df.has_census_2011).sum()), "year": 2011,
                         "source": "Census of India 2011 Primary Census Abstract"},
        },
        "sources": m["sources"],
        "caveats": m["caveats"],
        "ethics_note": ETHICS_NOTE,
        "built_at": m["built_at"],
        "license": m["license"],
    }


def indicator(indicator_id: str, level: str = "state", year: int | None = None) -> dict:
    ind = BY_ID.get(indicator_id)
    if ind is None:
        raise AnalysisUnavailable(f"Unknown indicator '{indicator_id}'. Available: {', '.join(BY_ID)}.")
    key = "s" if level == "state" else "d"
    if key not in ind.level:
        where = "States/UTs" if key == "d" else "districts"
        raise AnalysisUnavailable(f"'{ind.label}' is not available for {level}s — it is published for {where} only.")

    warnings: list[str] = []
    if level == "state":
        y = default_year() if year is None else year
        if y not in set(state_table().year):
            raise AnalysisUnavailable(f"Year {y} is outside the projection range {years()[0]}–{years()[-1]}.")
        df = state_table()[state_table().year == y].rename(columns={"state_code": "id"})
        as_of = str(y)
        basis = "Census enumeration" if y == 2011 else "official projection"
        if y != 2011:
            warnings.append(f"{y} figures are projections from the 2011 Census, not an enumeration.")
    else:
        y = 2011 if not ind.estimated else (default_year() if year is None else year)
        df = district_table().rename(columns={"district_id": "id"})
        if ind.estimated:
            df = df.copy()
            factor = state_population(y) / state_population(2011)
            df["persons_estimated"] = df.persons * df.state_code.map(factor)
            df["density_estimated_per_km2"] = df.persons_estimated / df.area_km2
            basis = f"Census 2011 scaled to {y} by State/UT projected growth"
            warnings.append("Estimated figures assume uniform growth inside each State/UT and ignore district "
                            "boundary changes since 2011. Use them as context, not as official counts.")
        else:
            basis = "Census enumeration"
        as_of = str(y)
        missing = int((~district_table().has_census_2011).sum())
        if missing:
            warnings.append(f"{missing} of {len(df)} districts were created or renamed after 2011 and have no "
                            f"Census 2011 figure; they are shown as no data.")

    values = [{"id": r.id, "name": r.name, "state_code": getattr(r, "state_code", r.id),
               "value": _clean(getattr(r, ind.column, None))}
              for r in df.itertuples()]
    present = [v["value"] for v in values if v["value"] is not None]
    total = float(df[ind.column].sum()) if ind.column in ("persons", "persons_estimated") else None
    return {
        "indicator": ind.as_dict(),
        "level": level,
        "year": y,
        "as_of": as_of,
        "basis": basis,
        "values": values,
        "breaks": class_breaks(present, 5),
        "summary": {"areas": len(values), "with_data": len(present),
                    "min": min(present) if present else None, "max": max(present) if present else None,
                    "median": float(np.median(present)) if present else None,
                    "total": total},
        "ethics_note": ETHICS_NOTE,
        "warnings": warnings,
    }


def profile(area_id: str, year: int | None = None) -> dict:
    """Every indicator for one State/UT or district, with its rank."""
    y = default_year() if year is None else year
    state = state_table()[state_table().year == y]
    if area_id in set(state.state_code):
        row, frame, level, ind_key = state[state.state_code == area_id].iloc[0], state, "state", "s"
        name, as_of = row["name"], str(y)
    else:
        df = district_table()
        if area_id not in set(df.district_id):
            raise AnalysisUnavailable(f"Unknown area '{area_id}'.")
        row, frame, level, ind_key = df[df.district_id == area_id].iloc[0], df, "district", "d"
        name, as_of = row["name"], "2011"
    out = []
    for ind in INDICATORS:
        if ind_key not in ind.level or ind.column not in frame.columns:
            continue
        series = frame[ind.column].astype(float)
        value = _clean(row.get(ind.column))
        rank = int((series > value).sum()) + 1 if value is not None else None
        out.append({**ind.as_dict(), "value": value, "rank": rank, "of": int(series.notna().sum())})
    return {"id": area_id, "name": name, "level": level, "as_of": as_of,
            "state_code": row.get("state_code", area_id), "indicators": out, "ethics_note": ETHICS_NOTE}


DENOMINATOR_NOTE = {
    "state": "Official projections (Technical Group / National Commission on Population, 2020) — the same "
             "series NCRB uses as a rate denominator between censuses.",
    "national": "Official projections summed over the 36 States/UTs.",
    "district": "Census 2011 district counts scaled by State/UT projected growth — an estimate, not an "
                "enumeration; district rates should be read with that in mind.",
}


@lru_cache(maxsize=4)
def denominator(level: str = "state") -> pd.Series:
    """Reference population indexed by (id, year), for rates in datasets that carry no population."""
    state = state_table()
    if level == "state":
        return state.set_index(["state_code", "year"]).persons.astype(float).rename_axis(["id", "year"])
    if level == "national":
        nat = state.groupby("year").persons.sum().astype(float)
        return pd.concat({"IN": nat}, names=["id"]).rename_axis(["id", "year"])
    if level != "district":
        raise AnalysisUnavailable(f"Unknown level '{level}'.")
    base = district_table()[["district_id", "state_code", "persons"]].dropna(subset=["persons"])
    factors = (state.set_index(["state_code", "year"]).persons / state_population(2011)).rename("f").reset_index()
    joined = base.merge(factors, on="state_code")
    joined["value"] = joined.persons * joined.f
    return joined.set_index(["district_id", "year"]).value.astype(float).rename_axis(["id", "year"])


def per_lakh(counts: pd.Series, level: str = "state", year: int | None = None) -> pd.Series:
    """Counts indexed by area id -> incidence per lakh (100,000) people."""
    pop = state_population(year) if level == "state" else district_population(year)
    return counts / counts.index.map(pop) * 1e5


def export_rows(level: str = "state", year: int | None = None) -> pd.DataFrame:
    if level == "state":
        y = default_year() if year is None else year
        df = state_table()
        df = df[df.year == y].drop(columns=["source"], errors="ignore")
        return df.sort_values("name").reset_index(drop=True)
    df = district_table().drop(columns=["match_method", "state_growth_factor"], errors="ignore")
    return df.sort_values(["state_code", "name"]).reset_index(drop=True)
