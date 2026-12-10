"""Tests for the SOS filename date parser."""

import datetime as dt

from msvoters import db, ingest
from msvoters.ingest import parse_filename_date


def test_single_digit_month_and_day():
    # 832026 -> rest "83" -> 8/3/2026
    assert parse_filename_date(
        "Weekly Distribution_kkirkpatrick_832026_94.csv"
    ) == dt.date(2026, 8, 3)


def test_two_digit_day():
    # 7272026 -> rest "727" -> 7/27/2026
    assert parse_filename_date(
        "Weekly Distribution_kkirkpatrick_7272026_94.csv"
    ) == dt.date(2026, 7, 27)


def test_history_suffix():
    assert parse_filename_date(
        "Weekly Distribution_kkirkpatrick_832026_94VotingHistory.csv"
    ) == dt.date(2026, 8, 3)


def test_ambiguous_picks_nearest_mtime():
    # 1222026 -> rest "122" -> 1/22/2026 or 12/2/2026
    near_dec = parse_filename_date(
        "Weekly Distribution_kkirkpatrick_1222026_94.csv", reference=dt.date(2026, 11, 15)
    )
    assert near_dec == dt.date(2026, 12, 2)
    near_jan = parse_filename_date(
        "Weekly Distribution_kkirkpatrick_1222026_94.csv", reference=dt.date(2026, 1, 20)
    )
    assert near_jan == dt.date(2026, 1, 22)


def test_two_digit_month_unambiguous():
    # 1132026 -> rest "113" -> 1/13/2026 (11/3 also valid? rest "113": m=11 d=3 -> Nov 3; m=1 d=13 -> Jan 13)
    # Both valid -> use reference tiebreak.
    jan13 = parse_filename_date(
        "Weekly Distribution_kkirkpatrick_1132026_94.csv", reference=dt.date(2026, 1, 1)
    )
    assert jan13 == dt.date(2026, 1, 13)


def test_parses_the_statewide_voter_file_naming():
    # The SOS changed its export naming: the staffer and the trailing code both
    # differ from the older "Weekly Distribution_kkirkpatrick_..._94" files.
    assert parse_filename_date(
        "Statewide Voter File_mlennep_12152026_1515.csv"
    ) == dt.date(2026, 12, 15)
    assert parse_filename_date(
        "Statewide Voter File_mlennep_12152026_1515VotingHistory.csv"
    ) == dt.date(2026, 12, 15)


def test_statewide_naming_is_disambiguated_by_reference():
    # 1212026 reads as 1/21/2026 or 12/1/2026; the drop was downloaded in late
    # November, so the December reading is the right one.
    assert parse_filename_date(
        "Statewide Voter File_mlennep_1212026_1515.csv",
        reference=dt.date(2026, 11, 25),
    ) == dt.date(2026, 12, 1)


def test_old_naming_still_parses():
    # 10192026 is ambiguous (1/19 or 10/19); discovery always passes the file's
    # timestamp as the reference, as it does for every other drop.
    assert parse_filename_date(
        "Weekly Distribution_kkirkpatrick_10192026_94.csv",
        reference=dt.date(2026, 10, 13),
    ) == dt.date(2026, 10, 19)


def test_rejects_nonmatching_filename():
    import pytest
    with pytest.raises(ValueError):
        parse_filename_date("some_other_file.csv")


def test_wipe_noop_when_nothing_ingested():
    import tempfile, os
    with tempfile.TemporaryDirectory() as tmp:
        db_path = os.path.join(tmp, "t.duckdb")
        con = db.connect(db_path)
        db.init_schema(con)
        con.close()

        summary = ingest.wipe(db_path, dt.date(2026, 8, 3))
        assert summary["voters_removed"] == 0
        assert summary["ingests_removed"] == 0
        assert summary["history_removed"] is None
        assert summary["party_rows"] is None


def test_wipe_removes_voters_history_and_ingests():
    import tempfile, os
    with tempfile.TemporaryDirectory() as tmp:
        db_path = os.path.join(tmp, "t.duckdb")
        con = db.connect(db_path)
        db.init_schema(con)
        target = dt.date(2026, 8, 3)

        # voters row for the target date
        con.execute(
            "INSERT INTO voters (snapshot_date, voter_id) VALUES (?, ?)",
            [target.isoformat(), 1],
        )
        # ingests bookkeeping for the target date (both kinds)
        con.execute(
            "INSERT INTO ingests (snapshot_date, kind, filename, row_count) "
            "VALUES (?, 'voters', 'f1.csv', 1)",
            [target.isoformat()],
        )
        con.execute(
            "INSERT INTO ingests (snapshot_date, kind, filename, row_count) "
            "VALUES (?, 'history', 'f2.csv', 1)",
            [target.isoformat()],
        )
        # voting_history currently holding the target date, with one primary
        con.execute(
            "INSERT INTO voting_history "
            "(snapshot_date, voter_id, election_name, election_type, election_date, party) "
            "VALUES (?, 1, 'Primary 2020', 'Primary', ?, 'Democrat')",
            [target.isoformat(), dt.date(2020, 3, 10).isoformat()],
        )
        ingest.rebuild_voter_party(con)
        assert con.execute("SELECT COUNT(*) FROM voter_party").fetchone()[0] == 1
        con.close()

        summary = ingest.wipe(db_path, target)
        assert summary["voters_removed"] == 1
        assert summary["ingests_removed"] == 2
        assert summary["history_removed"] == 1
        assert summary["party_rows"] == 0

        con = db.connect(db_path)
        assert con.execute("SELECT COUNT(*) FROM voters").fetchone()[0] == 0
        assert con.execute("SELECT COUNT(*) FROM ingests").fetchone()[0] == 0
        assert con.execute("SELECT COUNT(*) FROM voting_history").fetchone()[0] == 0
        assert con.execute("SELECT COUNT(*) FROM voter_party").fetchone()[0] == 0
        con.close()