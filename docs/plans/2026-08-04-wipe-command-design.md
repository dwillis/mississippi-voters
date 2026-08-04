# `wipe` command design

## Purpose

Add a command that removes previously-ingested data for a given snapshot
date, so a bad or unwanted weekly load can be undone without recreating the
whole DuckDB file.

## Scope

`wipe` operates on ingested DB rows only — it does not touch the raw SOS CSV
drop files on disk.

- Deletes `voters` rows where `snapshot_date = DATE`.
- Deletes `ingests` rows where `snapshot_date = DATE` (both `voters` and
  `history` kind rows, if present).
- `voting_history` holds only the latest cumulative file (replaced on every
  ingest, not kept per-week like `voters`). If the wiped date matches the
  date currently loaded into `voting_history`, those rows are deleted too,
  and `voter_party` is rebuilt from what's left (which will be empty until
  the next ingest brings history back).
- If nothing was ingested for the given date, `wipe` is a no-op that reports
  zero counts. No confirmation prompt — consistent with how `ingest` and
  `subset` already act without one.

## Implementation

- `ingest.wipe(db_path, snapshot_date) -> dict` in `msvoters/ingest.py`,
  mirroring the existing `ingest()` orchestration style: open the
  connection, do the deletes, optionally rebuild `voter_party` via the
  existing `rebuild_voter_party`, return a summary dict, close the
  connection.
- Summary shape: `{"date": ..., "voters_removed": int, "history_removed":
  int | None, "ingests_removed": int, "party_rows": int | None}`.
  `history_removed`/`party_rows` are `None` when the date didn't match
  `voting_history`'s current snapshot.
- New CLI command in `msvoters/cli.py`:
  `uv run msvoters wipe DATE [--db PATH]` (`DATE` is `YYYY-MM-DD`). Prints a
  short summary line with the counts above.

## Testing

Add to `tests/test_ingest.py`:
- Ingest a small fixture, wipe its date, assert `voters`, `ingests`,
  `voting_history`, and `voter_party` are all cleared.
- Wipe a date with nothing ingested: assert all-zero/no-op result, no error.
