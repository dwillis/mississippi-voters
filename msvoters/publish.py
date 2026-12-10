"""Build the static-site JSON (``docs/data``) from the DuckDB database.

Shapes the results of ``reports`` into three kinds of file the GitHub Pages
site fetches: ``latest.json`` (current week), ``history.json`` (all snapshots)
and ``counties/<slug>.json`` (one per county). ``events.json`` is hand-edited
and never overwritten.
"""

from __future__ import annotations

import datetime as _dt
import json
import re
from pathlib import Path

from . import db, geo, reports


def slugify(county: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", county.lower()).strip("-")


def _rows(section: reports.Section) -> list[dict]:
    return [dict(zip(section.columns, r)) for r in section.rows]


def _lag(dates: list[str], values: list[int], days: int) -> int | None:
    """Change vs. the snapshot closest to *days* before the latest one.

    Snapshots can be skipped, so this goes by calendar distance, not position.
    Returns None when history doesn't reach back that far (within 3 days).
    """
    if len(values) < 2:
        return None
    last = _dt.date.fromisoformat(dates[-1])
    target = last - _dt.timedelta(days=days)
    i = min(range(len(dates) - 1),
            key=lambda i: abs((_dt.date.fromisoformat(dates[i]) - target).days))
    if abs((_dt.date.fromisoformat(dates[i]) - target).days) > 3:
        return None
    return values[-1] - values[i]


DISTRICT_LEVELS = ("cong", "sen", "rep")


def _district_file(con, level: str, snapshot_date: _dt.date,
                   prev: _dt.date | None, dates: list[str]) -> dict:
    """One ``districts/<level>.json`` payload.

    ``unassigned`` is published rather than dropped: some voters carry no code
    for a given district type, and a map that hides them misstates its own
    denominator.
    """
    summary = reports.unit_summary(con, snapshot_date, prev, level)
    series = reports.unit_series(con, level)
    n = len(dates)
    units = []
    for code, row in sorted(summary.items()):
        hist = series.get(code, [0] * n)[:n]
        geoid = geo.code_to_geoid(level, code)
        units.append({**row, "geoid": geoid, "geokey": geoid,
                      "history": hist,
                      "delta_1wk": _lag(dates, hist, 7),
                      "delta_4wk": _lag(dates, hist, 28)})
    return {"level": level,
            "snapshot": snapshot_date.isoformat(),
            "previous": prev.isoformat() if prev else None,
            "unassigned": reports.unit_unassigned(con, snapshot_date, level),
            "history_dates": dates,
            "units": units}


def build(con, snapshot_date: _dt.date | None = None) -> dict:
    """Return {relative path: payload} for every file to write."""
    snapshot_date = snapshot_date or reports.resolve_snapshot(con, None)
    prev = reports.previous_snapshot(con, snapshot_date)
    hist = reports.history(con)
    hist["snapshots"] = [s for s in hist["snapshots"] if s["date"] <= snapshot_date.isoformat()]
    n_snaps = len(hist["snapshots"])
    for series in hist["counties"].values():
        del series[n_snaps:]

    totals = reports.totals(con, snapshot_date)
    by_title = {s.title.split(" — ")[0]: s for s in totals}
    cur = hist["snapshots"][-1]

    summary = reports.county_summary(con, snapshot_date, prev)
    for county, row in summary.items():
        series = hist["counties"].get(county, [])
        row["slug"] = slugify(county)
        # The key the boundary file joins on, resolved here so the browser
        # never needs its own copy of the county aliases.
        row["geokey"] = geo.norm_county(county)
        dates = [x["date"] for x in hist["snapshots"]]
        row["delta_1wk"] = _lag(dates, series, 7)
        row["delta_4wk"] = _lag(dates, series, 28)
        row["delta_52wk"] = _lag(dates, series, 364)

    latest: dict = {
        "snapshot": snapshot_date.isoformat(),
        "previous": prev.isoformat() if prev else None,
        "days_since_previous": cur["days"],
        "generated_at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
        "totals": {"total": cur["total"], "active": cur["active"], "inactive": cur["inactive"]},
        "regn_trend_12mo": [[m, n] for m, n in
                            by_title["Registration trend"].rows],
        "counties": sorted(summary.values(), key=lambda r: r["county"]),
    }
    if prev is not None:
        cmp_ = {s.title.split(" — ")[0]: s for s in reports.compare(con, prev, snapshot_date)}
        latest["turnover"] = {r["measure"].split(" ")[0]: r["count"]
                              for r in _rows(cmp_["Roll turnover"])}
        latest["status_delta"] = _rows(cmp_["Status delta"])
        latest["status_movement"] = _rows(cmp_["Status movement (voters present in both snapshots)"])
        latest["party_mix"] = _rows(cmp_["Derived-party mix shift"])

    files: dict[str, object] = {"latest.json": latest, "history.json": hist}

    new_by = reports.county_new_registrants(con, snapshot_date, prev)
    trend = reports.county_regn_trend(con, snapshot_date)
    for county, row in summary.items():
        detail = {
            "snapshot": snapshot_date.isoformat(),
            "previous": latest["previous"],
            **row,
            "history": hist["counties"].get(county, []),
            "history_dates": [s["date"] for s in hist["snapshots"]],
            "new_registrants": new_by.get(county, {}),
            "regn_trend_12mo": trend.get(county, []),
        }
        files[f"counties/{row['slug']}.json"] = detail

    dates = [s["date"] for s in hist["snapshots"]]
    for level in DISTRICT_LEVELS:
        files[f"districts/{level}.json"] = _district_file(
            con, level, snapshot_date, prev, dates)
    return files


def _check_boundaries(files: dict, geo_dir: Path) -> None:
    """Fail if a boundary file is present but disagrees with the data.

    Absent boundary files are fine — they are built out of band by
    ``scripts/build_geo.sh`` and the site degrades to tables without them.
    """
    checks = [("county", "counties.topo.json",
               [c["county"] for c in files["latest.json"]["counties"]])]
    checks += [(level, f"{level}.topo.json",
                [u["code"] for u in files[f"districts/{level}.json"]["units"]])
               for level in DISTRICT_LEVELS]
    for level, name, codes in checks:
        path = geo_dir / name
        if path.exists():
            geo.validate_crosswalk(level, codes, geo.topology_keys(path, level))


def publish(db_path, out_dir: str | Path, snapshot_date: _dt.date | None = None,
            geo_dir: str | Path | None = None) -> dict:
    out = Path(out_dir)
    con = db.connect(db_path)
    try:
        files = build(con, snapshot_date)
    finally:
        con.close()
    # Before anything is written, so a vintage mismatch leaves the published
    # site untouched rather than half-updated. No geo_dir means no boundary
    # files to check against -- the caller decides where they live, so this
    # never depends on the working directory.
    if geo_dir is not None:
        _check_boundaries(files, Path(geo_dir))
    (out / "counties").mkdir(parents=True, exist_ok=True)
    (out / "districts").mkdir(parents=True, exist_ok=True)
    # Drop county files for counties that no longer exist (renames, etc.).
    keep = {out / p for p in files}
    for stale in (out / "counties").glob("*.json"):
        if stale not in keep:
            stale.unlink()
    for rel, payload in files.items():
        with open(out / rel, "w") as fh:
            json.dump(payload, fh, separators=(",", ":"))
    return {"snapshot": files["latest.json"]["snapshot"], "files": len(files),
            "bytes": sum((out / p).stat().st_size for p in files)}
