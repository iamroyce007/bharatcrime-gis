"""Explicit, auditable normalisation of Indian state and district names.

Pipeline:  raw name -> text normalisation -> exact/alias lookup -> fuzzy (within state)
           -> cross-state lookup for known reorganisations -> unmatched (reported, never guessed).

Every match returns *how* it was matched so import reports can be reviewed.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from rapidfuzz import fuzz, process

_PUNCT = re.compile(r"[^a-z0-9 ]+")
_SPACES = re.compile(r"\s+")
_DISTRICT_SUFFIX = re.compile(r"\b(district|dist|distt|zilla|jilla)\b")
_COMMISSIONERATE = re.compile(r"\b(commissionerate|commissionarate|commr|commissioner|comm|police commissionerate|cp|pc)\b")
# NCRB reports by POLICE district. A revenue district is often split into several police units
# ('Jaipur East', 'Jaipur Rural', 'Jaipur Crime'), so these qualifiers are dropped as a late fallback
# — only after the full name has failed to match, so real names like 'East Godavari' are untouched.
_DIRECTION = r"(?:north|south)\s+(?:east|west)|north|south|east|west|upper|lower|central|eastern|western"
_POLICE_QUALIFIER = re.compile(rf"\b(rural|city|urban|metro|metropolitan|crime|police district|police|{_DIRECTION})\b")
_TRAILING_DIRECTION = re.compile(rf"^(?P<base>.+?)\s+\(?(?P<dir>{_DIRECTION})\)?$")


def normalize_text(value: str | None) -> str:
    """Lower-case, strip diacritics (Bihār -> bihar), '&' -> 'and', drop punctuation."""
    if value is None:
        return ""
    text = unicodedata.normalize("NFKD", str(value))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.lower().replace("&", " and ")
    text = _PUNCT.sub(" ", text)
    return _SPACES.sub(" ", text).strip()


_PAREN_COL = re.compile(r"\([^()]*\bcols?\b[^()]*\)", re.I)
_COL_TOKENS = re.compile(r"\bcols?\s+\d+\b")
_SECTION = re.compile(r"\b(u s |under )?(secs?|sections?)\s+\d+[a-z]?(\s*(and|to|\d+[a-z]?)\b)*(\s*(of )?ipc)?\b")
_TRAILING_NUM = re.compile(r"(\s+\d+)+$")
# NCRB spells it 'Charge Sheet', 'Charge sheeted' and 'Chargesheeted' in the same workbook
_CHARGESHEET = re.compile(r"charge\s+sheet")


def header_key(raw) -> str:
    """Normalise an NCRB table header or crime-head label: drop column references and formulas
    ('Total Cases for Trial (Col.3+Col.4) - (Col. 5)'), API field-name underscores, IPC section references
    ('Murder (Sec.302 IPC)') and trailing numbers."""
    text = _PAREN_COL.sub(" ", str(raw))
    key = normalize_text(text)
    key = _COL_TOKENS.sub(" ", key)
    key = _SECTION.sub(" ", key)
    key = _CHARGESHEET.sub("chargesheet", key)
    key = _SPACES.sub(" ", key).strip()
    return _TRAILING_NUM.sub("", key).strip()


def ascii_name(value: str) -> str:
    """Display-friendly name without diacritics, keeping original capitalisation."""
    text = unicodedata.normalize("NFKD", value)
    return "".join(ch for ch in text if not unicodedata.combining(ch)).strip()


def slugify(value: str) -> str:
    return normalize_text(value).replace(" ", "-")


@dataclass
class MatchResult:
    input: str
    id: str | None
    name: str | None
    method: str  # exact | alias | fuzzy | reorganised | commissionerate | non_territorial | unmatched
    score: float = 100.0
    notes: list[str] = field(default_factory=list)

    @property
    def matched(self) -> bool:
        return self.id is not None


@dataclass
class StateRecord:
    code: str
    name: str
    type: str
    aliases: list[str]


class StateNormalizer:
    def __init__(self, registry: dict):
        self.states = [StateRecord(s["code"], s["name"], s["type"], s.get("aliases", [])) for s in registry["states"]]
        self.splits = registry.get("splits", [])
        self._lookup: dict[str, tuple[str, str]] = {}
        for s in self.states:
            self._lookup[normalize_text(s.name)] = (s.code, "exact")
            self._lookup[normalize_text(s.code)] = (s.code, "alias")
            for alias in s.aliases:
                self._lookup.setdefault(normalize_text(alias), (s.code, "alias"))
        self.by_code = {s.code: s for s in self.states}
        patterns = registry.get("non_territorial_units", {}).get("patterns", [])
        self.non_territorial = [normalize_text(p) for p in patterns]

    @classmethod
    def from_file(cls, path: Path) -> "StateNormalizer":
        return cls(json.loads(Path(path).read_text()))

    def match(self, raw: str | None, fuzzy_threshold: float = 90) -> MatchResult:
        key = normalize_text(raw)
        if not key:
            return MatchResult(str(raw), None, None, "unmatched", 0, ["empty state name"])
        if key in self._lookup:
            code, method = self._lookup[key]
            return MatchResult(str(raw), code, self.by_code[code].name, method)
        best = process.extractOne(key, list(self._lookup.keys()), scorer=fuzz.ratio)
        if best and best[1] >= fuzzy_threshold:
            code, _ = self._lookup[best[0]]
            return MatchResult(str(raw), code, self.by_code[code].name, "fuzzy", float(best[1]))
        return MatchResult(str(raw), None, None, "unmatched", float(best[1]) if best else 0.0)

    def successor_states(self, code: str, year: int | None) -> list[str]:
        """States that were carved out of `code` after `year` (e.g. AP -> TG for pre-2014 records)."""
        out = []
        for split in self.splits:
            if split["parent"] == code and (year is None or year < split["effective_year"]):
                out.append(split["child"])
        return out

    def is_non_territorial(self, raw_district: str | None) -> bool:
        key = normalize_text(raw_district)
        if not key:
            return False
        return any(key == p or key.startswith(p + " ") or key.endswith(" " + p) or f" {p} " in f" {key} " for p in self.non_territorial)


class DistrictNormalizer:
    """Matches district names to the boundary registry, scoped by state.

    `districts` rows need: id, name, state_code. `aliases` rows: state_code, alias, district_id, note.
    """

    def __init__(self, districts: list[dict], aliases: list[dict], states: StateNormalizer):
        self.states = states
        self.by_state: dict[str, dict[str, dict]] = {}
        self.by_id: dict[str, dict] = {}
        for d in districts:
            self.by_id[d["id"]] = d
            self.by_state.setdefault(d["state_code"], {})[normalize_text(d["name"])] = d
        self.aliases: dict[tuple[str, str], tuple[str, str]] = {}
        for a in aliases:
            self.aliases[(a["state_code"], normalize_text(a["alias"]))] = (a["district_id"], a.get("note", ""))

    def _lookup_in_state(self, state_code: str, key: str, fuzzy_threshold: float) -> MatchResult | None:
        table = self.by_state.get(state_code, {})
        if key in table:
            d = table[key]
            return MatchResult(key, d["id"], d["name"], "exact")
        if (state_code, key) in self.aliases:
            did, note = self.aliases[(state_code, key)]
            if did in self.by_id:
                return MatchResult(key, did, self.by_id[did]["name"], "alias", 100, [note] if note else [])
        stripped = _SPACES.sub(" ", _DISTRICT_SUFFIX.sub(" ", key)).strip()
        if stripped != key and stripped:
            # recurse so 'Belagavi District' reaches the alias table as well as the registry
            hit = self._lookup_in_state(state_code, stripped, fuzzy_threshold)
            if hit:
                hit.input = key
                return hit
        if _COMMISSIONERATE.search(key):
            base = _SPACES.sub(" ", _COMMISSIONERATE.sub(" ", stripped)).strip()
            hit = self._lookup_in_state(state_code, base, fuzzy_threshold) if base and base != key else None
            if hit:
                hit.method = "commissionerate"
                hit.notes.append("Police commissionerate approximated to its revenue district; boundaries may not coincide.")
                return hit
        # NCRB writes the direction last ('Kameng East', 'Garo Hills South West'); the registry writes it first
        reversed_dir = _TRAILING_DIRECTION.match(stripped)
        if reversed_dir:
            flipped = f"{reversed_dir['dir']} {reversed_dir['base']}".strip()
            if flipped in table:
                d = table[flipped]
                return MatchResult(key, d["id"], d["name"], "alias", 100,
                                   ["Direction written last by the source; matched to the registry spelling."])
        # a police unit inside a revenue district: drop the qualifier and match the parent
        base = _SPACES.sub(" ", _POLICE_QUALIFIER.sub(" ", stripped)).strip()
        if base and base != stripped:
            # recurse so a stripped name still goes through the alias table ('Ahmedabad City' -> Ahmadabad)
            hit = self._lookup_in_state(state_code, base, fuzzy_threshold)
            if hit:
                hit.method = "police_unit"
                hit.notes.append(f"Police unit '{key}' aggregated into its revenue district; NCRB reports by "
                                 "police district, so several units can share one boundary.")
                return hit
        if table:
            best = process.extractOne(stripped, list(table.keys()), scorer=fuzz.ratio)
            if best and best[1] >= fuzzy_threshold:
                d = table[best[0]]
                return MatchResult(key, d["id"], d["name"], "fuzzy", float(best[1]), ["fuzzy match — review"])
        return None

    def match(self, raw_district: str | None, state_code: str | None, year: int | None = None,
              fuzzy_threshold: float = 88) -> MatchResult:
        raw = "" if raw_district is None else str(raw_district)
        key = normalize_text(raw)
        if not key:
            return MatchResult(raw, None, None, "unmatched", 0, ["empty district name"])
        if self.states.is_non_territorial(raw):
            return MatchResult(raw, None, None, "non_territorial", 100,
                               ["Police unit / aggregate row without a district boundary"])
        if state_code:
            hit = self._lookup_in_state(state_code, key, fuzzy_threshold)
            if hit:
                hit.input = raw
                return hit
            for child in self.states.successor_states(state_code, year):
                hit = self._lookup_in_state(child, key, fuzzy_threshold)
                if hit:
                    hit.input = raw
                    hit.method = "reorganised"
                    hit.notes.append(f"Reported under {state_code} ({year}); district now lies in {child}.")
                    return hit
        return MatchResult(raw, None, None, "unmatched", 0)


def load_district_aliases(path: Path) -> list[dict]:
    import csv

    if not Path(path).exists():
        return []
    with open(path, newline="", encoding="utf-8") as fh:
        return [row for row in csv.DictReader(fh) if row.get("alias")]
