"""Tests for groupable-geography aggregation in reports."""

import pytest

from msvoters import db as dbmod
from msvoters import reports
from msvoters.ingest import ingest
from test_publish import _drop  # tests/ is on sys.path; it is not a package


def _con(tmp_path, drops):
    data = tmp_path / "data"
    data.mkdir()
    for token, rows in drops:
        _drop(data, token, rows)
    dbp = tmp_path / "t.duckdb"
    ingest(data, dbp)
    return dbmod.connect(dbp)


def test_unit_summary_groups_by_cong(tmp_path):
    con = _con(tmp_path, [("7272026", [(1, "Hinds", "Active"), (2, "De Soto", "Active")])])
    out = reports.unit_summary(con, reports.latest_snapshot(con), None, "cong")
    assert set(out) == {"USH01"}
    assert out["USH01"]["code"] == "USH01"
    assert out["USH01"]["total"] == 2


def test_unit_summary_rejects_unknown_column(tmp_path):
    con = _con(tmp_path, [("7272026", [(1, "Hinds", "Active")])])
    with pytest.raises(ValueError, match="geography column"):
        reports.unit_summary(con, reports.latest_snapshot(con), None, "last_name")


def test_county_summary_still_keyed_by_county(tmp_path):
    con = _con(tmp_path, [("7272026", [(1, "Hinds", "Active"), (2, "De Soto", "Active")])])
    out = reports.county_summary(con, reports.latest_snapshot(con), None)
    assert out["Hinds"]["county"] == "Hinds"
    assert "code" not in out["Hinds"]


def test_unit_series_aligned_to_snapshots(tmp_path):
    con = _con(tmp_path, [
        ("7272026", [(1, "Hinds", "Active")]),
        ("832026", [(1, "Hinds", "Active"), (2, "Hinds", "Active")]),
    ])
    assert reports.unit_series(con, "cong") == {"USH01": [1, 2]}


def test_unit_series_rejects_unknown_column(tmp_path):
    con = _con(tmp_path, [("7272026", [(1, "Hinds", "Active")])])
    with pytest.raises(ValueError, match="geography column"):
        reports.unit_series(con, "first_name")
