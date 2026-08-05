# Wipe Command Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add `uv run msvoters wipe DATE` to remove ingested data for a snapshot date from the DuckDB database.

**Architecture:** A new `ingest.wipe(db_path, snapshot_date)` function deletes the date's `voters` and `ingests` rows; if the date matches `voting_history`'s current snapshot, it also clears `voting_history` and rebuilds `voter_party` via the existing `rebuild_voter_party`. A new `wipe` Click command in `cli.py` calls it and prints a summary.

**Tech Stack:** Python, DuckDB, Click, pytest.

See [docs/plans/2026-08-04-wipe-command-design.md](2026-08-04-wipe-command-design.md) for the full design rationale.

---

### Task 1: `ingest.wipe()` — no-op case

**Files:**
- Modify: `msvoters/ingest.py`
- Test: `tests/test_ingest.py`

**Step 1: Write the failing test**

Add to `tests/test_ingest.py` (needs a new import block at top: `import duckdb` and `from msvoters import db, ingest` — check existing imports first and extend rather than duplicate):

```python
def test_wipe_noop_when_nothing_ingested():
    con = duckdb.connect(":memory:")
    db.init_schema(con)
    con.close()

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
```

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_ingest.py::test_wipe_noop_when_nothing_ingested -v`
Expected: FAIL with `AttributeError: module 'msvoters.ingest' has no attribute 'wipe'`

**Step 3: Write minimal implementation**

Add to `msvoters/ingest.py` (after `rebuild_voter_party`, before the "Orchestration" section is fine, or right after it — place it right after `already_ingested`/before `ingest()` is also fine; put it directly after `ingest()` at the end of the file):

```python
def wipe(db_path, snapshot_date: _dt.date) -> dict:
    """Remove ingested data for *snapshot_date*.

    Deletes the date's ``voters`` and ``ingests`` rows. If ``voting_history``
    currently holds this same date (it only ever holds the latest cumulative
    file, not one-per-week like ``voters``), also clears ``voting_history``
    and rebuilds ``voter_party`` from what's left.
    """
    con = db.connect(db_path)
    db.init_schema(con)
    try:
        date_str = snapshot_date.isoformat()

        voters_removed = con.execute(
            "SELECT COUNT(*) FROM voters WHERE snapshot_date = ?", [date_str]
        ).fetchone()[0]
        con.execute("DELETE FROM voters WHERE snapshot_date = ?", [date_str])

        ingests_removed = con.execute(
            "SELECT COUNT(*) FROM ingests WHERE snapshot_date = ?", [date_str]
        ).fetchone()[0]
        con.execute("DELETE FROM ingests WHERE snapshot_date = ?", [date_str])

        history_removed = None
        party_rows = None
        history_matches = con.execute(
            "SELECT COUNT(*) FROM voting_history WHERE snapshot_date = ?", [date_str]
        ).fetchone()[0]
        if history_matches:
            history_removed = history_matches
            con.execute("DELETE FROM voting_history WHERE snapshot_date = ?", [date_str])
            party_rows = rebuild_voter_party(con)

        return {
            "date": date_str,
            "voters_removed": voters_removed,
            "ingests_removed": ingests_removed,
            "history_removed": history_removed,
            "party_rows": party_rows,
        }
    finally:
        con.close()
```

**Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_ingest.py::test_wipe_noop_when_nothing_ingested -v`
Expected: PASS

**Step 5: Commit**

```bash
git add msvoters/ingest.py tests/test_ingest.py
git commit -m "Add ingest.wipe() to remove a snapshot date's data"
```

---

### Task 2: `ingest.wipe()` — removes voters, ingests, history, and rebuilds party

**Files:**
- Modify: `tests/test_ingest.py`

**Step 1: Write the failing test**

Add to `tests/test_ingest.py`:

```python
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
```

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_ingest.py::test_wipe_removes_voters_history_and_ingests -v`
Expected: FAIL — likely on the `voters_removed`/counts assertions if Task 1's implementation has a bug, or PASS outright if Task 1 already covers this path correctly. If it fails, fix `ingest.wipe()` in `msvoters/ingest.py` from Task 1 until it passes (do not weaken the test).

**Step 3: Run full test file**

Run: `uv run pytest tests/test_ingest.py -v`
Expected: All PASS

**Step 4: Commit**

```bash
git add tests/test_ingest.py
git commit -m "Test ingest.wipe() removes voters/history/ingests and rebuilds voter_party"
```

---

### Task 3: CLI `wipe` command

**Files:**
- Modify: `msvoters/cli.py`

**Step 1: Add the command**

In `msvoters/cli.py`, add after the `subset_cmd` command (before the `if __name__ == "__main__":` line):

```python
@main.command()
@click.argument("date_str")
@click.option("--db", "db_path", default=None)
def wipe(date_str, db_path):
    """Remove ingested data for a snapshot DATE (YYYY-MM-DD)."""
    date = _dt.date.fromisoformat(date_str)
    summary = ingest.wipe(db.resolve_db(db_path), date)
    console.print(
        f"[bold]{summary['date']}[/bold]: "
        f"voters removed={summary['voters_removed']:,}, "
        f"ingests removed={summary['ingests_removed']:,}"
    )
    if summary["history_removed"] is not None:
        console.print(
            f"[dim]also cleared voting_history "
            f"({summary['history_removed']:,} rows) and rebuilt voter_party "
            f"({summary['party_rows']:,} rows)[/dim]"
        )
```

**Step 2: Manual smoke test**

Run: `uv run msvoters wipe 2026-08-03 --db data/test.duckdb`

Expected: prints a summary line without raising. Run it twice in a row — the second run should show `voters removed=0, ingests removed=0` and no history line (assuming that date isn't `voting_history`'s current snapshot, or if it is, the second run's `history_removed`/`party_rows` counts should reflect the now-empty table, i.e. `0` and `0`).

**Step 3: Commit**

```bash
git add msvoters/cli.py
git commit -m "Add msvoters wipe CLI command"
```

---

### Task 4: Update README

**Files:**
- Modify: `README.md`

**Step 1: Add to the Commands block**

In `README.md`, in the fenced command list (currently ending with `uv run msvoters subset [filters] -o FILE.csv`), add a line:

```
uv run msvoters wipe DATE                             # remove ingested data for a snapshot date
```

Then add a bullet below the existing `subset` bullet:

```
- `wipe` removes a snapshot date's `voters` rows and `ingests` bookkeeping. If
  the date matches `voting_history`'s current snapshot (it only ever holds
  the latest cumulative file), it also clears `voting_history` and rebuilds
  `voter_party`.
```

**Step 2: Commit**

```bash
git add README.md
git commit -m "Document wipe command in README"
```

---

### Task 5: Full test suite verification

**Step 1: Run the full suite**

Run: `uv run pytest -v`
Expected: All tests PASS, no regressions in `test_party.py` or the rest of `test_ingest.py`.

This is a verification-only task — no commit needed unless something needed fixing, in which case commit the fix separately with a description of what was wrong.
