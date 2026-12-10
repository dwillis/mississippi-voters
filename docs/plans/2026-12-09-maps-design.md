# Registration maps design

## Purpose

The site stops at the county, but `voters` carries 34 district columns plus
precinct, city and ZIP — and only `cong`, city and ZIP ever reach the site,
buried in one county page's "new to the roll" block. There is no map
anywhere. Add choropleth maps over the geographies the voter file already
codes cleanly, so weekly registration change is visible by place rather than
only as a sortable table of 82 counties.

## Scope

Four levels in v1, chosen because each crosswalks mechanically from the
voter file's own codes to Census TIGER GEOIDs:

| Column       | Sample  | GEOID   | Units |
| ------------ | ------- | ------- | ----- |
| `res_county` | `Hinds` | name    | 82    |
| `cong`       | `USH02` | `2802`  | 4     |
| `sen`        | `SS18`  | `28018` | 52    |
| `rep`        | `SH78`  | `28078` | 122   |

Out of scope: ZIP/ZCTA, precincts (no reliable statewide boundary file),
per-district detail pages, CVAP denominators, embeddable iframes.

One new page, `docs/maps.html`, added to the `pages` array in
`renderChrome()`. It holds one map plus a level switcher and a metric
switcher, styled with the existing `.controls` CSS, and a sorted table of
the same numbers below it via `makeSortable` — both the accessibility story
and the thing you actually want once the map shows you something.

View state lives in the URL (`maps.html?level=rep&metric=pct4w`), read on
load and written with `history.replaceState` on change, so a view is
linkable. Counties click through to `county.html?c=slug`; districts are not
clickable in v1 because there are no district pages yet.

## Data pipeline

`reports.county_summary()` already does the right aggregation and only
hardcodes `v.res_county`. Generalize it to
`unit_summary(con, snapshot, prev, col)`, keeping `county_summary` as a
wrapper so existing callers and `test_publish.py` don't move.

`col` is interpolated into the SQL, so it must be validated against
`db.DISTRICT_COLUMNS | {"res_county"}` and raise on anything else.

`publish.build()` gains `districts/<level>.json` for `cong`, `sen` and
`rep`. Counties need no new file; `latest.json` already has everything.

```json
{"level":"sen","snapshot":"2026-10-19","previous":"2026-10-12",
 "unassigned":412,
 "history_dates":["2026-09-14", "..."],
 "units":[{"code":"SS18","geoid":"28018","total":40123,
           "active":35112,"inactive":5011,
           "dem":12004,"rep":15880,"other":3,"no_history":12236,
           "added":44,"removed":9,"net":35,
           "delta_1wk":35,"delta_4wk":260,
           "history":[39863,39901,"..."]}]}
```

Each level file carries its own history series, mirroring
`counties/<slug>.json`, and reuses the existing `_lag()` helper for the
week-distance deltas.

## Boundaries

`docs/geo/{counties,cong,sen,rep}.topo.json`, built by a separate
`scripts/build_geo.py` run only when district lines change — not part of
`msvoters publish`. Each file keeps one property, `GEOID`, and nothing else.

Coordinates are **projected at build time** and quantized to integers, so
the browser needs no projection library: it decodes arcs, concatenates path
strings and sets `fill`. That is what keeps the page dependency-free, in
keeping with Chart.js being the site's only outside piece.

Budget: roughly 40KB for counties and ~120KB for the 122 House districts,
simplified — comparable to what `latest.json` already costs.

### Vintage validation

The main correctness risk is the TIGER vintage. Mississippi's legislative
lines have been redrawn since the 2022 plan, and a mismatched boundary year
produces districts that render blank or, worse, render fine with the wrong
shape. Nothing about the output looks broken.

So the build validates that the set of district codes present in the voter
file and the set of GEOIDs in the boundary file match exactly, and fails
listing every unmatched code on each side. Same check for 82/82 counties,
where the thing to watch is `DeSoto` against TIGER's spelling.

## Metrics

| Metric                      | Scale             |
| --------------------------- | ----------------- |
| Net change, 1 week          | diverging at 0    |
| Net change, 4 weeks         | diverging at 0    |
| % change, 4 weeks (default) | diverging at 0    |
| New registrations per 1,000 | sequential        |
| Inactive share              | sequential        |
| Derived-party margin        | diverging at 0    |
| Total registered            | sequential        |

The default is % change over 4 weeks, deliberately. A raw-total choropleth
of Mississippi is a map of where people live — Hinds, Harrison and DeSoto
light up every week and tell you nothing new. Rates and deltas are the
reason to draw this at all.

Scales are binned rather than continuous, and diverging scales are forced
symmetric around zero so a color means the same amount on both sides.

Exact hex values are not fixed here. The site has light and dark palettes
(`--bg` and friends in `site.css`), so the ramps must be legible in both,
readable for colorblind users, and not carried by red/green alone.

With 5 snapshots ingested, `delta_52wk` is `null` everywhere and 4 weeks is
the longest honest window. A metric that can't be computed disables its menu
option rather than rendering a map of nulls.

## Caveats the page carries

- The `unassigned` count is displayed, not swallowed. Some voters have blank
  district codes, and a map that silently drops them misstates its
  denominator.
- Derived-party margin shows the "no primary history" share beside it —
  about 43% statewide. The footer's existing note isn't enough on a map that
  paints the state red and blue.
- Totals include Inactive voters, consistent with the rest of the site.

## Testing

Extend the `test_publish.py` pattern with a small two-snapshot in-memory DB:

- Shape of `districts/sen.json`, and the `added`/`removed`/`net` and `_lag`
  math.
- The code→GEOID mapping for `cong`, `sen` and `rep`.
- The crosswalk validator raises on an unknown district code.
- `unit_summary` rejects a column outside the allowlist.

No browser tests; the repo has no harness for them.
