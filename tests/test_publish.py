"""Tests for the static-site JSON built by ``msvoters publish``."""

import json

import pytest

from msvoters import db, geo
from msvoters.ingest import ingest
from msvoters.publish import publish, slugify

COLS = [n for _s, n, _k in db.VOTER_COLUMNS]


def _voters(rows):
    header = ",".join(src for src, _n, _k in db.VOTER_COLUMNS) + ",IPD,\n"
    out = [header]
    for row in rows:
        vid, county, status = row[:3]
        extra = row[3] if len(row) > 3 else {}
        r = [""] * len(COLS)
        r[COLS.index("voter_id")] = str(vid)
        r[COLS.index("res_county")] = county
        r[COLS.index("status")] = status
        r[COLS.index("cong")] = "USH01"
        r[COLS.index("res_city")] = "TUPELO"
        r[COLS.index("res_zip_code")] = "38801"
        for col, val in extra.items():
            r[COLS.index(col)] = val
        out.append(",".join(r) + "\n")
    return "".join(out)


def _history(ids):
    head = "Mapping Value,FIRST,MIDDLE,LAST,SUFFIX,ELECTION,TYPE,DATE,PARTY,\n"
    return head + "".join(f"{i},A,,B,,2023 Primary,Primary,08/08/2023,Democrat,\n" for i in ids)


def _drop(folder, token, rows):
    (folder / f"Weekly Distribution_kkirkpatrick_{token}_94.csv").write_text(_voters(rows))
    (folder / f"Weekly Distribution_kkirkpatrick_{token}_94VotingHistory.csv").write_text(
        _history([r[0] for r in rows])
    )


def _build(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    _drop(data, "7272026", [(1, "Hinds", "Active"), (2, "Hinds", "Active"), (3, "De Soto", "Active")])
    _drop(data, "832026", [(1, "Hinds", "Inactive"), (3, "De Soto", "Active"), (4, "De Soto", "Active")])
    dbp = tmp_path / "t.duckdb"
    ingest(data, dbp)
    out = tmp_path / "site"
    return publish(dbp, out), out


def test_slugify():
    assert slugify("De Soto") == "de-soto"
    assert slugify("St. Mary's") == "st-mary-s"


def test_publish_files_and_totals(tmp_path):
    res, out = _build(tmp_path)
    assert res["snapshot"] == "2026-08-03"
    latest = json.loads((out / "latest.json").read_text())
    assert latest["previous"] == "2026-07-27"
    assert latest["totals"] == {"total": 3, "active": 2, "inactive": 1}
    assert latest["turnover"] == {"added": 1, "removed": 1, "net": 0}
    assert [c["county"] for c in latest["counties"]] == ["De Soto", "Hinds"]
    desoto = latest["counties"][0]
    assert (desoto["total"], desoto["added"], desoto["removed"], desoto["net"]) == (2, 1, 0, 1)
    assert desoto["delta_1wk"] == 1 and desoto["delta_52wk"] is None
    assert {p.name for p in (out / "counties").glob("*.json")} == {"de-soto.json", "hinds.json"}


def test_history_and_county_detail(tmp_path):
    _res, out = _build(tmp_path)
    hist = json.loads((out / "history.json").read_text())
    assert [s["date"] for s in hist["snapshots"]] == ["2026-07-27", "2026-08-03"]
    assert hist["snapshots"][1]["net"] == 0 and hist["snapshots"][0]["net"] is None
    assert [s["days"] for s in hist["snapshots"]] == [None, 7]
    assert json.loads((out / "latest.json").read_text())["days_since_previous"] == 7
    assert hist["counties"] == {"Hinds": [2, 1], "De Soto": [1, 2]}
    d = json.loads((out / "counties" / "de-soto.json").read_text())
    assert d["history"] == [1, 2]
    assert d["new_registrants"]["by_city"] == [["TUPELO", 1]]
    assert d["new_registrants"]["by_party"] == [["Democrat", 1]]


def test_stale_county_files_removed(tmp_path):
    _res, out = _build(tmp_path)
    (out / "counties" / "gone.json").write_text("{}")
    publish(tmp_path / "t.duckdb", out)
    assert not (out / "counties" / "gone.json").exists()


def _build_districts(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    _drop(data, "7272026", [
        (1, "Hinds", "Active", {"sen": "SS18", "rep": "SH78"}),
        (2, "Hinds", "Active", {"sen": "SS7", "rep": "SH78"}),
        (3, "De Soto", "Active", {"sen": "", "rep": "SH104"}),
    ])
    _drop(data, "832026", [
        (1, "Hinds", "Active", {"sen": "SS18", "rep": "SH78"}),
        (2, "Hinds", "Active", {"sen": "SS7", "rep": "SH78"}),
        (4, "Hinds", "Active", {"sen": "SS18", "rep": "SH78"}),
    ])
    dbp = tmp_path / "t.duckdb"
    ingest(data, dbp)
    out = tmp_path / "site"
    publish(dbp, out)
    return out


def test_district_files_written(tmp_path):
    out = _build_districts(tmp_path)
    assert {p.name for p in (out / "districts").glob("*.json")} == {
        "cong.json", "sen.json", "rep.json"}


def test_sen_level_shape_and_geoids(tmp_path):
    out = _build_districts(tmp_path)
    sen = json.loads((out / "districts" / "sen.json").read_text())
    assert sen["level"] == "sen"
    assert sen["snapshot"] == "2026-08-03"
    assert sen["previous"] == "2026-07-27"
    assert sen["history_dates"] == ["2026-07-27", "2026-08-03"]
    units = {u["code"]: u for u in sen["units"]}
    assert units["SS18"]["geoid"] == "28018"
    assert units["SS7"]["geoid"] == "28007"
    assert units["SS18"]["total"] == 2
    assert units["SS18"]["history"] == [1, 2]
    assert units["SS18"]["added"] == 1 and units["SS18"]["removed"] == 0
    assert units["SS18"]["net"] == 1
    assert units["SS18"]["delta_1wk"] == 1


def test_blank_district_codes_counted_not_dropped(tmp_path):
    out = _build_districts(tmp_path)
    sen = json.loads((out / "districts" / "sen.json").read_text())
    # Voter 3 had an empty sen code, so it never became a unit of its own...
    assert [u["code"] for u in sen["units"]] == ["SS18", "SS7"]
    # ...and by the latest snapshot that voter is off the roll entirely.
    assert sen["unassigned"] == 0
    # SH104 was only ever voter 3's, so it has no current registrants either.
    rep = json.loads((out / "districts" / "rep.json").read_text())
    assert [u["code"] for u in rep["units"]] == ["SH78"]


def test_unassigned_counts_voters_with_no_district_code(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    _drop(data, "7272026", [
        (1, "Hinds", "Active", {"sen": "SS18"}),
        (2, "Hinds", "Active", {"sen": ""}),
    ])
    dbp = tmp_path / "t.duckdb"
    ingest(data, dbp)
    out = tmp_path / "site"
    publish(dbp, out)
    sen = json.loads((out / "districts" / "sen.json").read_text())
    assert [u["code"] for u in sen["units"]] == ["SS18"]
    assert sen["unassigned"] == 1


def _geo_dir(tmp_path, name, props, prop="GEOID"):
    gdir = tmp_path / "geo"
    gdir.mkdir(exist_ok=True)
    (gdir / name).write_text(json.dumps({
        "type": "Topology", "arcs": [],
        "objects": {"units": {"type": "GeometryCollection", "geometries": [
            {"type": "Polygon", "arcs": [], "properties": {prop: v}} for v in props]}},
    }))
    return gdir


def test_publish_raises_when_boundaries_disagree(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    _drop(data, "7272026", [(1, "Hinds", "Active", {"sen": "SS18"})])
    dbp = tmp_path / "t.duckdb"
    ingest(data, dbp)
    gdir = _geo_dir(tmp_path, "sen.topo.json", ["28099"])
    with pytest.raises(geo.GeoMismatch, match="28018"):
        publish(dbp, tmp_path / "site", geo_dir=gdir)


def test_publish_writes_nothing_when_boundaries_disagree(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    _drop(data, "7272026", [(1, "Hinds", "Active", {"sen": "SS18"})])
    dbp = tmp_path / "t.duckdb"
    ingest(data, dbp)
    gdir = _geo_dir(tmp_path, "sen.topo.json", ["28099"])
    out = tmp_path / "site"
    with pytest.raises(geo.GeoMismatch):
        publish(dbp, out, geo_dir=gdir)
    assert not (out / "latest.json").exists()


def test_publish_accepts_matching_boundaries(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    _drop(data, "7272026", [(1, "Hinds", "Active", {"sen": "SS18"})])
    dbp = tmp_path / "t.duckdb"
    ingest(data, dbp)
    gdir = _geo_dir(tmp_path, "sen.topo.json", ["28018"])
    _geo_dir(tmp_path, "counties.topo.json", ["Hinds"], prop="NAME")
    res = publish(dbp, tmp_path / "site", geo_dir=gdir)
    assert res["snapshot"] == "2026-07-27"


def test_publish_skips_validation_when_no_boundaries(tmp_path):
    out = _build_districts(tmp_path)
    assert (out / "districts" / "sen.json").exists()


def test_units_carry_the_boundary_join_key(tmp_path):
    out = _build_districts(tmp_path)
    latest = json.loads((out / "latest.json").read_text())
    # Only Hinds has voters in the latest snapshot of this fixture.
    keys = {c["county"]: c["geokey"] for c in latest["counties"]}
    assert keys == {"Hinds": "HINDS"}
    sen = json.loads((out / "districts" / "sen.json").read_text())
    assert {u["code"]: u["geokey"] for u in sen["units"]} == {
        "SS18": "28018", "SS7": "28007"}


def test_county_geokey_resolves_aliases(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    _drop(data, "7272026", [(1, "Jeff Davis", "Active")])
    dbp = tmp_path / "t.duckdb"
    ingest(data, dbp)
    out = tmp_path / "site"
    publish(dbp, out)
    latest = json.loads((out / "latest.json").read_text())
    # TIGER calls it Jefferson Davis; the browser joins on what we publish.
    assert latest["counties"][0]["geokey"] == "JEFFERSONDAVIS"
