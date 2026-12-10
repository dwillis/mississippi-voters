"""Tests for the voter-file code to Census GEOID crosswalk."""

import json

import pytest

from msvoters import geo


def test_cong_codes():
    assert geo.code_to_geoid("cong", "USH01") == "2801"
    assert geo.code_to_geoid("cong", "USH04") == "2804"


def test_legislative_codes_zero_pad():
    assert geo.code_to_geoid("sen", "SS18") == "28018"
    assert geo.code_to_geoid("sen", "SS7") == "28007"
    assert geo.code_to_geoid("rep", "SH78") == "28078"
    assert geo.code_to_geoid("rep", "SH104") == "28104"


def test_codes_are_trimmed_and_uppercased():
    assert geo.code_to_geoid("sen", "  ss18 ") == "28018"


def test_unmappable_code_returns_none():
    assert geo.code_to_geoid("sen", "") is None
    assert geo.code_to_geoid("sen", None) is None
    assert geo.code_to_geoid("sen", "SH78") is None  # House code, Senate level


def test_unknown_level_raises():
    with pytest.raises(ValueError, match="unknown level"):
        geo.code_to_geoid("schd", "JPS")


def test_county_names_normalize_across_spellings():
    assert geo.norm_county("De Soto") == geo.norm_county("DeSoto")
    assert geo.norm_county("Jeff Davis") == "JEFFDAVIS"
    assert geo.norm_county("st. mary's") == "STMARYS"
    assert geo.norm_county(None) == ""
