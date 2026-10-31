#!/bin/zsh
# Lists which parts of the Hearth desktop setup this Mac has. It only reads; nothing is changed.
# The desktop panels are opt-in, so they never count as missing, and a Mac's own panels aren't detected.
# Usage: ./desktop/check-setup.sh
# From another Mac, with nothing copied over first:  ssh <host> zsh < desktop/check-setup.sh

UBERSICHT="$HOME/Library/Application Support/Übersicht/widgets/hearth.widget"
STORE="$HOME/Library/Application Support/com.apple.wallpaper/Store/Index.plist"
missing=0
optional=0

check() {
  local label="$1"; shift
  if "$@" &>/dev/null; then
    print "  have     $label"
  elif (( optional )); then
    print "  absent   $label"
  else
    print "  MISSING  $label"
    (( missing += 1 ))
  fi
}
font() { find "$HOME/Library/Fonts" /Library/Fonts -maxdepth 2 -iname "$1*" 2>/dev/null | grep -q .; }
in_file() { grep -q "$1" "$2"; }
dark() { [[ "$(defaults read -g AppleInterfaceStyle)" == Dark ]]; }
accent() { [[ "$(defaults read -g AppleAccentColor)" == 1 ]]; }

print "Ghostty"
check "Ghostty app" test -d /Applications/Ghostty.app
check "Hearth config" in_file "theme = hearth" "$HOME/.config/ghostty/config"
check "Hearth theme" test -f "$HOME/.config/ghostty/themes/hearth"
check "Share Tech Mono font" font "ShareTechMono"
check "MesloLGS NF font" font "MesloLGS NF"

print "Look"
check "Dark mode" dark
check "Copper accent" accent
check "Hearth wallpaper" in_file ".config/hearth/wallpaper" "$STORE"
check "Hearth screen saver" in_file "Hearth.saver" "$STORE"
check "Michroma font" font "Michroma"
check "Barlow font" font "Barlow-"
check "Barlow Semi Condensed font" font "BarlowSemiCondensed"

print "Terminal"
check "iTerm2 Hearth profile" test -e "$HOME/Library/Application Support/iTerm2/DynamicProfiles/hearth.json"
check "Shell colours" in_file "# hearth-desktop" "$HOME/.zshrc"

print "Desktop panels (opt-in, --panels)"
optional=1
check "Übersicht app" test -d "/Applications/Übersicht.app"
for panel in home weather clock timeline system network power media; do
  check "$panel panel" test -f "$UBERSICHT/$panel.jsx"
done
check "Hide/show shortcut" test -f "$HOME/Library/LaunchAgents/com.hearth.hud-hotkey.plist"

print
if (( missing )); then print "$missing missing"; else print "Nothing missing"; fi
