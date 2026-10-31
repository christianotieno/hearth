"""Writes Hearth's colours from theme.json into every file that needs them. Stdlib only.

Usage: make_theme.py           rewrite the files
       make_theme.py --check   list files that have drifted and exit 1, changing nothing
"""

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
THEME = json.loads((ROOT / "theme.json").read_text())
COLOURS = THEME["colours"]


def hex_of(name: str) -> str:
    """A colour by name, or a hex value given directly (the ANSI list mixes both)."""
    return COLOURS.get(name, name)


def channels(name: str) -> tuple[int, int, int]:
    h = hex_of(name).lstrip("#")
    return int(h[:2], 16), int(h[2:4], 16), int(h[4:], 16)


def triplet(name: str) -> str:
    return " ".join(str(v) for v in channels(name))


def floats(name: str, places: int) -> list[str]:
    return [f"{v / 255:.{places}f}" for v in channels(name)]


def swift_hex(name: str) -> str:
    return "0x" + hex_of(name).lstrip("#")


def css_tokens() -> str:
    lines = ["  /* Generated from theme.json by scripts/make_theme.py. */"]
    lines += [f"  --{n}: {hex_of(n)};" for n in ("bg", "side", "ink", "dim", "faint", "copper", "amber", "red", "blue", "green")]
    lines += [f"  --{n}-rgb: {triplet(n)};" for n in ("bg", "shade", "raised", "hairline", "ink", "copper", "amber", "red")]
    return "\n".join(lines) + "\n"


def hud_colours() -> str:
    c = hex_of
    return (f'export const C = {{\n  ink: "{c("ink")}", dim: "{c("dim")}", faint: "{c("faint")}", hairline: "{triplet("hairline")}",\n'
            f'  copper: "{c("copper")}", amber: "{c("amber")}", red: "{c("red")}", blue: "{c("blue")}",\n}};')


def fzf_opts() -> str:
    c = hex_of
    return (f'export FZF_DEFAULT_OPTS="--color=fg:{c("ink")},bg:{c("bg")},hl:{c("copper")},fg+:{c("ink")},bg+:{c("raised")},hl+:{c("copper")} \\\n'
            f'--color=info:{c("dim")},prompt:{c("copper")},pointer:{c("copper")},marker:{c("amber")},spinner:{c("copper")},header:{c("faint")} \\\n'
            f'--color=border:{c("rule")},gutter:{c("bg")},separator:{c("rule")},scrollbar:{c("faint")}"')


def cg(name: str, alpha: str) -> str:
    r, g, b = floats(name, 3)
    return f"CGColor(srgbRed: {r}, green: {g}, blue: {b}, alpha: {alpha})"


def ghostty() -> str:
    c = hex_of
    head = ["# Hearth: dark copper theme, ported from the iTerm2 Hearth dynamic profile",
            f"background = {c('bg')}", f"foreground = {c('ink')}",
            f"cursor-color = {c('copper')}", f"cursor-text = {c('bg')}",
            f"selection-background = {c('copper')}", f"selection-foreground = {c('bg')}", ""]
    return "\n".join(head + [f"palette = {i}={hex_of(n)}" for i, n in enumerate(THEME["ansi"])]) + "\n"


def iterm() -> str:
    def colour(name: str) -> dict:
        r, g, b = [round(v / 255, 6) for v in channels(name)]
        return {"Red Component": r, "Green Component": g, "Blue Component": b, "Alpha Component": 1, "Color Space": "sRGB"}

    data = json.loads((ROOT / "desktop/iterm-hearth.json").read_text())
    profile = data["Profiles"][0]
    names = {"Background Color": "bg", "Foreground Color": "ink", "Bold Color": "ink", "Cursor Color": "copper",
             "Cursor Text Color": "bg", "Cursor Guide Color": "raised", "Selection Color": "copper",
             "Selected Text Color": "bg", "Link Color": "copper", "Badge Color": "copper", "Tab Color": "side"}
    profile.update({key: colour(name) for key, name in names.items()})
    profile.update({f"Ansi {i} Color": colour(name) for i, name in enumerate(THEME["ansi"])})
    return json.dumps(data, indent=1)


WHOLE_FILES = {"desktop/ghostty/themes/hearth": ghostty, "desktop/iterm-hearth.json": iterm}

# (file, pattern, what replaces it). Each pattern must match: a line renamed by hand fails here rather than drifting.
c = hex_of
RULES = [
    ("hearth/static/hearth.css", r"(?s)  /\* Generated from theme\.json.*?(?=  --card:)", css_tokens()),
    ("hearth/static/hearth.js", r"const PALETTE = \[.*?\];", "const PALETTE = " + json.dumps([c(n) for n in THEME["members"]]) + ";"),
    ("hearth/static/hearth.js", r'id: "route-casing", \.\.\.line, paint: \{ "line-color": "#[0-9a-f]{6}"', f'id: "route-casing", ...line, paint: {{ "line-color": "{c("bg")}"'),
    ("hearth/static/hearth.js", r'id: "route", \.\.\.line, paint: \{ "line-color": "#[0-9a-f]{6}"', f'id: "route", ...line, paint: {{ "line-color": "{c("copper")}"'),
    ("hearth/static/index.html", r'name="theme-color" content="#[0-9a-f]{6}"', f'name="theme-color" content="{c("bg")}"'),
    ("hearth/static/control.html", r'name="theme-color" content="#[0-9a-f]{6}"', f'name="theme-color" content="{c("bg")}"'),
    ("hearth/static/manifest.webmanifest", r'"background_color": "#[0-9a-f]{6}"', f'"background_color": "{c("bg")}"'),
    ("hearth/static/manifest.webmanifest", r'"theme_color": "#[0-9a-f]{6}"', f'"theme_color": "{c("bg")}"'),
    ("hearth/static/icon.svg", r'(?<=height="64" fill=")#[0-9a-f]{6}', c("bg")),
    ("hearth/static/icon.svg", r'(?<=width="14" height="3" fill=")#[0-9a-f]{6}', c("copper")),
    ("hearth/static/icon.svg", r'(?<=width="3" height="10" fill=")#[0-9a-f]{6}', c("copper")),
    ("hearth/static/icon.svg", r'(?<=width="6" height="28" fill=")#[0-9a-f]{6}', c("ink")),
    ("hearth/static/icon.svg", r'(?<=width="16" height="6" fill=")#[0-9a-f]{6}', c("ink")),
    ("hearth/app.py", r'(?<=color: str = Field\(default=")#[0-9a-f]{6}', c("copper")),
    ("scripts/make_icons.py", r"BG, INK, COPPER = .*", "BG, INK, COPPER = " + ", ".join(
        "(" + ", ".join(f"0x{v:02X}" for v in channels(n)) + ")" for n in ("bg", "ink", "copper"))),
    ("scripts/install-desktop.sh", r'AppleHighlightColor -string "[0-9. ]+ Other"', f'AppleHighlightColor -string "{" ".join(floats("copper", 6))} Other"'),
    ("desktop/hearth.widget/lib/hud.jsx", r"(?s)export const C = \{.*?\n\};", hud_colours()),
    ("desktop/hearth.zsh", r'(?s)export FZF_DEFAULT_OPTS=".*?[^\\]"$', fzf_opts()),
    ("desktop/wallpaper.swift", r"let BG = rgb\(.*", f'let BG = rgb({swift_hex("bg")}), INK = {swift_hex("ink")} as UInt32, DIM = {swift_hex("dim")} as UInt32, '
                                                       f'COPPER = {swift_hex("copper")} as UInt32, AMBER = {swift_hex("amber")} as UInt32'),
    ("desktop/hearth-saver.swift", r"root\.backgroundColor = CGColor\(.*", "root.backgroundColor = " + cg("bg", "1")),
    ("desktop/hearth-saver.swift", r"ember\.colors = \[.*", f'ember.colors = [{cg("copper", "0.2")}, {cg("copper", "0")}]'),
]


def rendered() -> dict[str, str]:
    """Each file's text as theme.json says it should read."""
    out = {path: make() for path, make in WHOLE_FILES.items()}
    for path, pattern, value in RULES:
        text = out.get(path, (ROOT / path).read_text())
        text, hits = re.subn(pattern, lambda _: value, text, flags=re.M)
        if not hits:
            raise SystemExit(f"{path}: nothing matches {pattern}")
        out[path] = text
    return out


def main() -> None:
    stale = {path: text for path, text in rendered().items() if (ROOT / path).read_text() != text}
    if "--check" in sys.argv:
        for path in stale:
            print(f"out of date: {path}")
        sys.exit(1 if stale else 0)
    for path, text in stale.items():
        (ROOT / path).write_text(text)
        print(f"wrote {path}")
    if "scripts/make_icons.py" in stale:
        subprocess.run([sys.executable, str(ROOT / "scripts/make_icons.py")], check=True)


if __name__ == "__main__":
    main()
