"""Tests for groupable-geography aggregation in reports."""

import datetime as _dt

import pytest

from msvoters import db as dbmod
from msvoters import reports
from msvoters.ingest import ingest
from test_publish import _drop, _voters  # tests/ is on sys.path; it is not a package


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


def test_snapshots_lists_a_roll_that_has_no_history_file(tmp_path):
    """A voters-only load must still show up in ``msvoters snapshots``.

    ``voting_history`` keeps only the latest cumulative file, so loading an
    older one walks the table backwards and is worth skipping. The listing used
    to inner-join the history ingests, which hid those snapshots entirely even
    though every other command could see them.
    """
    data = tmp_path / "data"
    data.mkdir()
    _drop(data, "7272026", [(1, "Hinds", "Active"), (2, "Hinds", "Active")])
    # A roll with no history file beside it.
    (data / "Weekly Distribution_kkirkpatrick_832026_94.csv").write_text(
        _voters([(1, "Hinds", "Active"), (2, "Hinds", "Active"), (3, "De Soto", "Active")])
    )
    dbp = tmp_path / "t.duckdb"
    ingest(data, dbp)
    con = dbmod.connect(dbp)

    rows = {r[0]: r[1:] for r in reports.snapshots(con).rows}
    assert sorted(rows) == [_dt.date(2026, 7, 27), _dt.date(2026, 8, 3)]
    assert rows[_dt.date(2026, 7, 27)][0] == 2
    assert rows[_dt.date(2026, 8, 3)][0] == 3
    # Nothing to report for the history column, not a missing row.
    assert rows[_dt.date(2026, 8, 3)][1] is None
    assert rows[_dt.date(2026, 7, 27)][1] is not None
