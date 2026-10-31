"""The colours in the repo match theme.json, and text stays readable on the surfaces it sits on."""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COLOURS = json.loads((ROOT / "theme.json").read_text())["colours"]


def channels(name):
    h = COLOURS[name].lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)]


def contrast(fg, bg):
    def luminance(rgb):
        linear = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in (c / 255 for c in rgb)]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    hi, lo = sorted((luminance(fg), luminance(bg)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_files_match_theme():
    result = subprocess.run([sys.executable, str(ROOT / "scripts/make_theme.py"), "--check"], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


def test_text_colours_meet_contrast_on_cards():
    bg = channels("bg")
    card = [round(s * 0.82 + b * 0.18) for s, b in zip(channels("shade"), bg)]  # --card over --bg
    for name in ("ink", "dim", "faint", "copper", "amber", "red"):
        assert contrast(channels(name), card) >= 4.5, name
