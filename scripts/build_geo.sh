#!/usr/bin/env bash
# Build docs/geo/*.topo.json from Census TIGER shapefiles.
#
# Run this only when district lines change -- NOT part of `msvoters publish`.
#
# Coordinates are PROJECTED HERE, so the browser needs no projection library:
# docs/map.js maps planar x/y straight into an SVG viewBox.
#
# Requires Node (for `npx mapshaper`), curl and unzip.
#
# Usage: scripts/build_geo.sh [TIGER_YEAR] [CONGRESS]
#   e.g. scripts/build_geo.sh 2024 119
#
# If `msvoters publish` then reports a GeoMismatch, the vintage is wrong for
# the district lines in the voter file: try another year, don't work around it.
set -euo pipefail

YEAR="${1:-2024}"
CONGRESS="${2:-119}"
STATE=28              # Mississippi
OUT=docs/geo
BASE="https://www2.census.gov/geo/tiger/TIGER${YEAR}"

# Albers equal-area centred on Mississippi. Equal-area matters: a choropleth
# read by area should not exaggerate one end of the state.
PROJ='+proj=aea +lat_1=30.5 +lat_2=34.5 +lat_0=32.5 +lon_0=-89.75 +datum=NAD83'

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$OUT"

fetch() {   # fetch <url-path> <name>
  echo "fetching $2"
  curl -sSfL --max-time 300 "$BASE/$1" -o "$TMP/$2.zip"
  mkdir -p "$TMP/$2"
  unzip -qo "$TMP/$2.zip" -d "$TMP/$2"
}

build() {   # build <name> <keep-field> <simplify%> <outfile>
  npx -y mapshaper "$TMP/$1/"*.shp \
    -filter "STATEFP === '$STATE'" \
    -filter-fields "$2" \
    -proj "$PROJ" \
    -simplify "$3" keep-shapes \
    -o format=topojson quantization=1e4 "$OUT/$4"
  ls -lh "$OUT/$4" | awk '{print "  -> " $9 " " $5}'
}

fetch "COUNTY/tl_${YEAR}_us_county.zip"                county
fetch "CD/tl_${YEAR}_${STATE}_cd${CONGRESS}.zip"       cd
fetch "SLDU/tl_${YEAR}_${STATE}_sldu.zip"              sldu
fetch "SLDL/tl_${YEAR}_${STATE}_sldl.zip"              sldl

build county NAME  8% counties.topo.json
build cd     GEOID 8% cong.topo.json
build sldu   GEOID 6% sen.topo.json
build sldl   GEOID 5% rep.topo.json

echo
echo "now run: uv run msvoters publish"
