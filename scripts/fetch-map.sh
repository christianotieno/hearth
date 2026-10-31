#!/bin/zsh
# Downloads the map Hearth draws event locations on, from the latest Protomaps OpenStreetMap build:
#   data/map/city.pmtiles    street detail for about 15 km around HEARTH_HOME (about 25 MB)
#   data/map/region.pmtiles  the surrounding country, low detail (about 30 MB)
# Run again every few months to pick up map changes:  ./scripts/fetch-map.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
command -v pmtiles >/dev/null || { echo "pmtiles is required: brew install pmtiles"; exit 1; }

env_value() { grep -E "^$1=" .env 2>/dev/null | head -1 | cut -d= -f2- | tr -d "\"'" || true; }
HOME_AT="$(env_value HEARTH_HOME)"; HOME_AT="${HOME_AT:-41.1496,-8.6109}"
REGION="$(env_value HEARTH_MAP_REGION)"; REGION="${REGION:--9.6,36.9,-6.1,42.2}"  # west,south,east,north; default Portugal
LAT="${HOME_AT%%,*}"; LON="${HOME_AT##*,}"
CITY="$(printf '%.4f,%.4f,%.4f,%.4f' $(( LON - 0.18 )) $(( LAT - 0.15 )) $(( LON + 0.18 )) $(( LAT + 0.15 )))"

BUILD="$(curl -sf https://build-metadata.protomaps.dev/builds.json | python3 -c 'import json,sys; print(json.load(sys.stdin)[-1]["key"])')"
SRC="https://build.protomaps.com/$BUILD"
mkdir -p data/map
echo "Map build $BUILD"
pmtiles extract "$SRC" data/map/city.pmtiles.tmp --bbox="$CITY" --maxzoom=15
pmtiles extract "$SRC" data/map/region.pmtiles.tmp --bbox="$REGION" --maxzoom=11
mv data/map/city.pmtiles.tmp data/map/city.pmtiles
mv data/map/region.pmtiles.tmp data/map/region.pmtiles
echo "Done. Reload Hearth to see the map."
