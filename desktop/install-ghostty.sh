#!/bin/zsh
# Gives Ghostty the Hearth theme: installs Ghostty and its fonts, then links desktop/ghostty into
# ~/.config/ghostty. A config that's already there is kept beside it as *.hearth-backup.
# Usage: install-ghostty.sh [--uninstall]
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SOURCE="$ROOT/desktop/ghostty"
TARGET="$HOME/.config/ghostty"
FILES=(config themes/hearth)

if [[ "${1:-}" == "--uninstall" ]]; then
  for file in $FILES; do
    [[ -L "$TARGET/$file" ]] && rm "$TARGET/$file"
    [[ -e "$TARGET/$file.hearth-backup" ]] && mv "$TARGET/$file.hearth-backup" "$TARGET/$file"
  done
  exit 0
fi

export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
for cask in ghostty font-share-tech-mono; do
  brew list --cask "$cask" &>/dev/null || brew install --cask "$cask"
done
# Brew refuses to replace font files, and these are often already there from setting up p10k.
if [[ ! -f "$HOME/Library/Fonts/MesloLGS NF Regular.ttf" && ! -f "/Library/Fonts/MesloLGS NF Regular.ttf" ]]; then
  brew install --cask font-meslo-for-powerlevel10k
fi

mkdir -p "$TARGET/themes"
for file in $FILES; do
  [[ -e "$TARGET/$file" && ! -L "$TARGET/$file" ]] && mv -f "$TARGET/$file" "$TARGET/$file.hearth-backup"
  ln -sfn "$SOURCE/$file" "$TARGET/$file"
done
