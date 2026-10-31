#!/bin/zsh
# Dresses a Mac in the Hearth theme: dark mode, copper accent, wallpaper, screen saver, Ghostty, an iTerm2
# "Hearth" profile and shell colours (p10k, bat, fzf). --panels adds the Übersicht desktop HUD, which reads
# a Hearth server, and its hide/show hotkey. Leave it off on a Mac that has its own panels.
# Theme only:        ./scripts/install-desktop.sh
# Theme and panels:  ./scripts/install-desktop.sh --panels http://<mac-mini-address>:8787
# Remove with:       ./scripts/install-desktop.sh --uninstall
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
CONF="$HOME/.config/hearth"
DYN="$HOME/Library/Application Support/iTerm2/DynamicProfiles"
WIDGETS="$HOME/Library/Application Support/Übersicht/widgets"
GUID="6E6F5C2A-1E2B-4F3B-9C8A-48454152544D"
MARK="# hearth-desktop"
HOTKEY_LABEL="com.hearth.hud-hotkey"
HOTKEY_PLIST="$HOME/Library/LaunchAgents/$HOTKEY_LABEL.plist"
SOURCE_LINE="[[ -f '$ROOT/desktop/hearth.zsh' ]] && source '$ROOT/desktop/hearth.zsh'  $MARK"

if [[ "${1:-}" == "--uninstall" ]]; then
  [[ -f ~/.zshrc ]] && sed -i '' "/$MARK\$/d" ~/.zshrc(:A)
  rm -f "$DYN/hearth.json"
  "$ROOT/desktop/install-ghostty.sh" --uninstall
  launchctl bootout "gui/$(id -u)/$HOTKEY_LABEL" 2>/dev/null || true
  rm -f "$HOTKEY_PLIST" "$CONF/hud-hotkey"
  rm -rf "$HOME/Library/Screen Savers/Hearth.saver"
  # Only our own link: a Mac can have panels of its own under the same name.
  [[ "$(readlink "$WIDGETS/hearth.widget" 2>/dev/null)" == "$ROOT/desktop/hearth.widget" ]] && rm "$WIDGETS/hearth.widget"
  if [[ -f "$CONF/iterm-default-guid" ]]; then
    defaults write com.googlecode.iterm2 "Default Bookmark Guid" -string "$(cat "$CONF/iterm-default-guid")"
  fi
  defaults delete -g AppleAccentColor 2>/dev/null || true
  defaults delete -g AppleHighlightColor 2>/dev/null || true
  STORE="$HOME/Library/Application Support/com.apple.wallpaper/Store/Index.plist"
  if [[ -f "$STORE.hearth-backup" ]]; then
    mv "$STORE.hearth-backup" "$STORE" && killall WallpaperAgent 2>/dev/null || true
  fi
  echo "Hearth desktop theme removed."
  echo "Übersicht and the fonts are still installed: brew uninstall --cask ubersicht font-michroma font-barlow font-barlow-semi-condensed"
  exit 0
fi

USAGE="Usage: $0 [--panels http://<mac-mini-address>:8787]"
PANELS=""
if [[ "${1:-}" == "--panels" ]]; then
  URL="${2:-${HEARTH_URL:-}}"
  [[ -n "$URL" ]] || { echo "$USAGE"; exit 1; }
  URL="${URL%/}"
  PANELS=1
elif [[ -n "${1:-}" ]]; then
  echo "$USAGE"
  exit 1
fi
mkdir -p "$CONF"

echo "→ Fonts"
command -v brew >/dev/null || { echo "Homebrew is required: https://brew.sh"; exit 1; }
for cask in font-michroma font-barlow font-barlow-semi-condensed; do
  brew list --cask "$cask" &>/dev/null || brew install --cask "$cask"
done

echo "→ Appearance: dark mode, copper accent and highlight, wallpaper"
osascript -e 'tell application "System Events" to tell appearance preferences to set dark mode to true'
defaults write -g AppleAccentColor -int 1                                # orange, the nearest system accent to copper
defaults write -g AppleHighlightColor -string "0.886275 0.466667 0.239216 Other"  # copper #e2773d
read W H <<<"$(system_profiler SPDisplaysDataType | awk '/Resolution:/ { print $2, $4; exit }')"
swiftc -O -o "$CONF/wallpaper" "$ROOT/desktop/wallpaper.swift"
# A new file name each time: macOS keeps showing a cached image if the path doesn't change.
WALL="$CONF/wallpaper-$(date +%s).png"
"$CONF/wallpaper" "$WALL" "${W:-3456}" "${H:-2234}"
python3 -I "$ROOT/desktop/set-wallpaper.py" "$WALL"   # every Space and display, not just the one showing
for old in "$CONF"/wallpaper-*.png; do                # only once nothing points at them
  [[ "$old" == "$WALL" ]] || rm -f "$old"
done

echo "→ Screen saver"
"$ROOT/desktop/install-saver.sh" "$WALL"

echo "→ iTerm2 profile"
mkdir -p "$DYN"
ln -sf "$ROOT/desktop/iterm-hearth.json" "$DYN/hearth.json"
current="$(defaults read com.googlecode.iterm2 "Default Bookmark Guid" 2>/dev/null || true)"
[[ -n "$current" && "$current" != "$GUID" ]] && print -r -- "$current" > "$CONF/iterm-default-guid"
defaults write com.googlecode.iterm2 "Default Bookmark Guid" -string "$GUID"
# Switch the sessions already open too: iTerm2 applies a profile it reads from its own output.
if pgrep -xq iTerm2; then
  for tty in $(osascript -e 'tell application "iTerm2" to get tty of every session of every tab of every window' | tr -d ','); do
    [[ -w "$tty" ]] && printf '\e]1337;SetProfile=Hearth\a' > "$tty"
  done
fi

echo "→ Ghostty"
"$ROOT/desktop/install-ghostty.sh"

echo "→ Shell colours"
touch ~/.zshrc
if grep -q "$MARK\$" ~/.zshrc; then
  # Update it where it is: it may point at another folder, and plugins may need to stay after it.
  # :A follows a symlinked .zshrc so sed keeps the link.
  sed -i '' "/$MARK\$/c\\
$SOURCE_LINE
" ~/.zshrc(:A)
else
  print -r -- "$SOURCE_LINE" >> ~/.zshrc
fi

if [[ -n "$PANELS" ]]; then
  echo "→ Desktop panels"
  curl -fsm 4 "$URL/api/state" >/dev/null || echo "Warning: no Hearth at $URL right now. The panels will keep trying."
  print -r -- "$URL" > "$CONF/url"
  brew list --cask ubersicht &>/dev/null || brew install --cask ubersicht
  mkdir -p "$WIDGETS"
  ln -sfn "$ROOT/desktop/hearth.widget" "$WIDGETS/hearth.widget"
  osascript -e 'tell application "System Events" to if not (exists login item "Übersicht") then make login item at end with properties {path:"/Applications/Übersicht.app", hidden:true}' >/dev/null
  # Übersicht doesn't watch inside a symlinked folder, so restart it to pick up new or changed widgets.
  # It ignores a scripted quit, so stop the process itself.
  pkill -f 'Contents/MacOS/.*bersicht$' || true
  sleep 2
  open -a "Übersicht"

  echo "→ HUD hotkey (Control-Option-Command-H)"
  swiftc -O -o "$CONF/hud-hotkey" "$ROOT/desktop/hud-hotkey.swift"
  mkdir -p "$(dirname "$HOTKEY_PLIST")"
  cat > "$HOTKEY_PLIST" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$HOTKEY_LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$CONF/hud-hotkey</string>
    <string>$ROOT/desktop/hud.sh</string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><dict><key>SuccessfulExit</key><false/></dict>
  <key>LimitLoadToSessionType</key><string>Aqua</string>
</dict>
</plist>
PLIST
  launchctl bootout "gui/$(id -u)/$HOTKEY_LABEL" 2>/dev/null || true
  launchctl bootstrap "gui/$(id -u)" "$HOTKEY_PLIST"
fi

echo
echo "Done. Quit and reopen iTerm2 so new windows open with the Hearth profile."
print -r -- "To switch this tab now:  printf '\e]1337;SetProfile=Hearth\a' && exec zsh"
