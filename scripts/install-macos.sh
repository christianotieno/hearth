#!/bin/zsh
# Installs Hearth as a background service that starts at login and restarts if it stops.
# Run on the Mac that will host it (the Mac mini):  ./scripts/install-macos.sh
# Remove with:                                       ./scripts/install-macos.sh --uninstall
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LABEL="com.hearth.server"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
DOMAIN="gui/$(id -u)"

if [[ "${1:-}" == "--uninstall" ]]; then
  launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
  rm -f "$PLIST"
  echo "Hearth service removed. Your data in $ROOT/data is untouched."
  exit 0
fi

command -v uv >/dev/null || { echo "uv is required: brew install uv"; exit 1; }
cd "$ROOT"
[[ -f .env ]] || { cp .env.example .env; echo "Created .env from .env.example. Edit it to add your calendars."; }
uv sync --no-dev
mkdir -p logs "$HOME/Library/LaunchAgents"
sed "s#__ROOT__#$ROOT#g" deploy/$LABEL.plist > "$PLIST"

launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
launchctl bootstrap "$DOMAIN" "$PLIST"

PORT="$(grep -E '^HEARTH_PORT=' .env | cut -d= -f2 || true)"; PORT="${PORT:-8787}"
HOST="$(scutil --get LocalHostName 2>/dev/null || hostname -s)"
echo "Hearth is running: http://$HOST.local:$PORT"
echo "Logs: $ROOT/logs/hearth.log"
