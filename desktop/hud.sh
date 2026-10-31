#!/bin/zsh
# Shows or hides the Übersicht HUD; the wallpaper stays. Hidden panels stop polling, and Übersicht
# remembers the choice across restarts. Sparklines record nothing while hidden.
# Usage: hud.sh [on|off|toggle]   (default toggle)
set -euo pipefail

APP='application id "tracesOf.Uebersicht"'
# One at a time: Übersicht saves its settings on every change, and all at once they overwrite each other.
hidden() {
  /usr/bin/osascript -e "tell $APP" -e 'repeat with panel in (get id of every widget)' \
    -e "set hidden of widget id (contents of panel) to $1" -e 'delay 0.15' -e 'end repeat' -e 'end tell' >/dev/null
}

case "${1:-toggle}" in
  on) hidden false ;;
  off) hidden true ;;
  toggle)
    if [[ "$(/usr/bin/osascript -e "tell $APP to get hidden of every widget")" == *false* ]]; then
      hidden true
    else
      hidden false
    fi
    ;;
  *) echo "Usage: hud [on|off|toggle]" >&2; exit 2 ;;
esac
