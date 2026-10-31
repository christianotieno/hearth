"""Points every Space and display at one wallpaper image. Stdlib only.

macOS keeps a wallpaper per Space in its wallpaper store, and the public API (NSWorkspace) only reaches
the Space that's showing. This rewrites the store's desktop choices, keeps a backup next to it, and
restarts WallpaperAgent so the change shows. Screen-saver (Idle) settings are left alone.

Usage: set-wallpaper.py IMAGE.png
"""

import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

STORE = Path.home() / "Library/Application Support/com.apple.wallpaper/Store/Index.plist"


def desktops(store: dict):
    """Every per-scope wallpaper entry; each may hold a Desktop or a Linked choice."""
    for key in ("AllSpacesAndDisplays", "SystemDefault"):
        if isinstance(store.get(key), dict):
            yield store[key]
    yield from (store.get("Displays") or {}).values()
    for space in (store.get("Spaces") or {}).values():
        if isinstance(space.get("Default"), dict):
            yield space["Default"]
        yield from (space.get("Displays") or {}).values()


def main(image: Path) -> None:
    config = plistlib.dumps({"type": "imageFile", "url": {"relative": image.resolve().as_uri()}}, fmt=plistlib.FMT_BINARY)
    choice = {"Provider": "com.apple.wallpaper.choice.image", "Files": [], "Configuration": config}
    store = plistlib.loads(STORE.read_bytes())
    count = 0
    for entry in desktops(store):
        for slot in ("Desktop", "Linked"):  # Linked: the desktop and lock screen share one choice
            if slot in entry:
                entry[slot]["Content"]["Choices"] = [dict(choice)]
                entry[slot]["Content"]["Shuffle"] = "$null"
                count += 1
    backup = STORE.with_suffix(".plist.hearth-backup")  # the store as it was before Hearth, kept on reruns
    if not backup.exists():
        shutil.copy2(STORE, backup)
    STORE.write_bytes(plistlib.dumps(store, fmt=plistlib.FMT_BINARY))
    subprocess.run(["killall", "WallpaperAgent"], check=False, capture_output=True)
    print(f"wallpaper set on {count} spaces/displays")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
