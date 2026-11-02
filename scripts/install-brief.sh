#!/bin/zsh
# Schedules the morning brief for weekdays at 07:03:  ./scripts/install-brief.sh
# Run it now:                                         launchctl kickstart gui/$(id -u)/com.hearth.brief
# Remove with:                                        ./scripts/install-brief.sh --uninstall
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LABEL="com.hearth.brief"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
DOMAIN="gui/$(id -u)"

launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
if [[ "${1:-}" == "--uninstall" ]]; then
  rm -f "$PLIST"
  echo "Morning brief unscheduled."
  exit 0
fi

mkdir -p "$ROOT/logs" "$HOME/Library/LaunchAgents"
sed "s#__ROOT__#$ROOT#g" "$ROOT/deploy/$LABEL.plist" > "$PLIST"
launchctl bootstrap "$DOMAIN" "$PLIST"
echo "Morning brief scheduled for weekdays at 07:03: http://localhost:8787/control/brief"
echo "Logs: $ROOT/logs/brief.log"
