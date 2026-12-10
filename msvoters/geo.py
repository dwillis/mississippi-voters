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


def norm_county(name: str | None) -> str:
    """Uppercase, letters only — so 'De Soto' and 'DeSoto' are the same key.

    TIGER and the voter file disagree on county spelling and punctuation, and
    the join has to survive that.
    """
    return re.sub(r"[^A-Z]", "", (name or "").upper())
