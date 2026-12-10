"""Crosswalk between voter-file geography codes and Census TIGER GEOIDs.

The SOS voter file codes districts in its own way (``USH02``, ``SS18``,
``SH78``); TIGER identifies them by GEOID (``2802``, ``28018``, ``28078``).
Counties have no code in the file at all, only a name, so they are matched on
a normalized name instead.

Pure string and JSON work — no geometry library, so this stays testable. The
boundary files themselves are built out of band by ``scripts/build_geo.sh``.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

STATE_FIPS = "28"  # Mississippi

LEVELS = ("county", "cong", "sen", "rep")

# level -> (code pattern, zero-padded width of the district number)
_PATTERNS = {
    "cong": (re.compile(r"^USH(\d{1,2})$"), 2),
    "sen": (re.compile(r"^SS(\d{1,3})$"), 3),
    "rep": (re.compile(r"^SH(\d{1,3})$"), 3),
}


def code_to_geoid(level: str, code: str | None) -> str | None:
    """Return the TIGER GEOID for a voter-file district *code*, or None.

    None means the code is absent or does not belong to *level* — callers
    decide whether that is a data gap or an error.
    """
    if level not in _PATTERNS:
        raise ValueError(f"unknown level: {level!r}")
    pattern, width = _PATTERNS[level]
    m = pattern.match((code or "").strip().upper())
    return STATE_FIPS + m.group(1).zfill(width) if m else None


# Counties the voter file names differently from TIGER, after normalization.
# Keys are the voter file's spelling, values TIGER's.
_COUNTY_ALIASES = {
    "JEFFDAVIS": "JEFFERSONDAVIS",
}


def norm_county(name: str | None) -> str:
    """Uppercase, letters only — so 'De Soto' and 'DeSoto' are the same key.

    TIGER and the voter file disagree on county spelling and punctuation, and
    the join has to survive that. A few counties are named differently rather
    than merely punctuated differently (the voter file's 'Jeff Davis' is
    TIGER's 'Jefferson Davis'); those go through ``_COUNTY_ALIASES``.
    """
    key = re.sub(r"[^A-Z]", "", (name or "").upper())
    return _COUNTY_ALIASES.get(key, key)


class GeoMismatch(RuntimeError):
    """The geography in the data and the geography in the boundary file disagree.

    Almost always a TIGER vintage that does not match the district lines the
    SOS file reflects. That failure is silent on a map — districts render
    blank, or render with the wrong shape — so it is raised, not warned.
    """

    def __init__(self, level: str, unmappable: list[str],
                 missing: list[str], extra: list[str]):
        self.level, self.unmappable = level, unmappable
        self.missing, self.extra = missing, extra
        parts = [f"{level}: boundary file does not match the data"]
        if unmappable:
            parts.append(f"  codes that are not {level} codes: {unmappable}")
        if missing:
            parts.append(f"  in the data, no boundary: {missing}")
        if extra:
            parts.append(f"  boundary, not in the data: {extra}")
        parts.append("  check that the TIGER vintage matches the current districts")
        super().__init__("\n".join(parts))


def _join_key(level: str, code: str | None) -> str | None:
    """The key a unit joins on: normalized name for counties, GEOID otherwise."""
    return norm_county(code) or None if level == "county" else code_to_geoid(level, code)


def topology_keys(path: str | Path, level: str) -> set[str]:
    """Join keys for every geometry in a TopoJSON file.

    GEOID for districts, normalized NAME for counties.
    """
    topo = json.loads(Path(path).read_text())
    prop = "NAME" if level == "county" else "GEOID"
    keys = set()
    for obj in topo.get("objects", {}).values():
        for g in obj.get("geometries", [obj]):
            v = (g.get("properties") or {}).get(prop)
            if v is not None:
                keys.add(norm_county(v) if level == "county" else str(v))
    return keys


def validate_crosswalk(level: str, codes, keys: set[str]) -> dict[str, str]:
    """Map every *code* to its join key, or raise :class:`GeoMismatch`.

    Returns ``{code: key}``. Raises if any code is unmappable, any mapped key
    has no boundary, or any boundary has no data — all three at once, so one
    run names everything that is wrong.
    """
    mapped: dict[str, str] = {}
    unmappable: list[str] = []
    for code in codes:
        key = _join_key(level, code)
        if not key:
            unmappable.append(code)
        else:
            mapped[code] = key
    missing = sorted(set(mapped.values()) - keys)
    extra = sorted(keys - set(mapped.values()))
    if unmappable or missing or extra:
        raise GeoMismatch(level, sorted(unmappable), missing, extra)
    return mapped
