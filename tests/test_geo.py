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
    assert geo.norm_county("Jackson") == "JACKSON"
    assert geo.norm_county("st. mary's") == "STMARYS"
    assert geo.norm_county(None) == ""


def _topo(tmp_path, name, props):
    """A minimal TopoJSON file carrying only the given properties."""
    p = tmp_path / name
    p.write_text(json.dumps({
        "type": "Topology", "arcs": [],
        "objects": {"units": {"type": "GeometryCollection",
                              "geometries": [{"type": "Polygon", "arcs": [],
                                              "properties": q} for q in props]}},
    }))
    return p


def test_topology_keys_reads_geoids(tmp_path):
    p = _topo(tmp_path, "sen.topo.json", [{"GEOID": "28018"}, {"GEOID": "28007"}])
    assert geo.topology_keys(p, "sen") == {"28018", "28007"}


def test_topology_keys_normalizes_county_names(tmp_path):
    p = _topo(tmp_path, "counties.topo.json", [{"NAME": "DeSoto"}, {"NAME": "Hinds"}])
    assert geo.topology_keys(p, "county") == {"DESOTO", "HINDS"}


def test_validate_crosswalk_maps_codes_to_geoids():
    assert geo.validate_crosswalk("sen", ["SS18", "SS7"], {"28018", "28007"}) == {
        "SS18": "28018", "SS7": "28007"}


def test_validate_crosswalk_matches_counties_by_name():
    assert geo.validate_crosswalk("county", ["De Soto"], {"DESOTO"}) == {
        "De Soto": "DESOTO"}


def test_validate_crosswalk_reports_every_mismatch():
    with pytest.raises(geo.GeoMismatch) as e:
        geo.validate_crosswalk("sen", ["SS18", "SS99", "bogus"], {"28018", "28123"})
    msg = str(e.value)
    assert "28099" in msg      # in the data, no boundary
    assert "28123" in msg      # boundary, no data
    assert "bogus" in msg      # not a Senate code at all
    assert "vintage" in msg    # points at the likely cause


def test_county_aliases_bridge_different_names():
    # The voter file says Jeff Davis; TIGER says Jefferson Davis.
    assert geo.norm_county("Jeff Davis") == geo.norm_county("Jefferson Davis")
    assert geo.validate_crosswalk("county", ["Jeff Davis"], {"JEFFERSONDAVIS"}) == {
        "Jeff Davis": "JEFFERSONDAVIS"}
