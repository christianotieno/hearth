#!/bin/zsh
# Writes this morning's brief to data/brief.html, shown at http://localhost:8787/control/brief.
# Run on weekday mornings by the com.hearth.brief launch agent (install: ./scripts/install-brief.sh).
# Gathers the house and the weather here, then asks Claude for the page, reading Calendar and Gmail itself.
set -euo pipefail
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
FONT="$HOME/.claude/skills/synced/0aa747eb-1f15-4a26-a915-335ef5b246c9_9cc4f108-8aa5-46cf-afe6-6166b4d06435/morning/assets/fonts/fraunces-latin-600-normal.woff2"

echo "--- $(date '+%F %T') morning brief"
house="$(uv run python -m hearth.cli brief --json 2>&1 || echo "Hearth wasn't answering, so there is no house data today.")"
weather="$(curl -s -m 15 'https://api.open-meteo.com/v1/forecast?latitude=41.1496&longitude=-8.6109&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code,sunrise,sunset&hourly=temperature_2m,precipitation_probability&timezone=Europe%2FLisbon&forecast_days=2' || echo "No forecast today.")"

rm -f data/brief.src.html
prompt="$(cat scripts/morning-brief.md)

Today is $(date '+%A %d %B %Y'), $(date '+%H:%M') in Porto.

Hearth (house data, JSON):
$house

Open-Meteo forecast for Porto (JSON):
$weather"

claude -p "$prompt" \
  --allowedTools "Skill" "Read" "Edit(/$ROOT/data/brief.src.html)" \
    "mcp__claude_ai_Google_Calendar__list_events" "mcp__claude_ai_Google_Calendar__get_event" \
    "mcp__claude_ai_Gmail__search_threads" "mcp__claude_ai_Gmail__get_thread"

[[ -s data/brief.src.html ]] || { echo "Claude didn't write a brief"; exit 1; }
if [[ -f "$FONT" ]]; then
  python3 -c 'import sys,base64; s=open(sys.argv[1]).read(); f=base64.b64encode(open(sys.argv[2],"rb").read()).decode(); open(sys.argv[3],"w").write(s.replace("__FONT__", f))' \
    data/brief.src.html "$FONT" data/brief.html.tmp
else
  sed 's/__FONT__//' data/brief.src.html > data/brief.html.tmp  # headline falls back to Georgia
fi
mv data/brief.html.tmp data/brief.html
echo "Brief written: http://localhost:8787/control/brief"
