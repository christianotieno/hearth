"""Writes hearth/who_growth.json: the WHO Child Growth Standards (birth to 5 years) as LMS values.

Source: the WHO's own anthro package, which carries the standards as daily tables
(github.com/WorldHealthOrganization/anthro, data-raw/growthstandards). Hearth keeps every day for the
first 60 days, when babies change fastest, then one row a week; values in between are interpolated.
Stdlib only.

Usage: make_who_growth.py
"""

import csv
import io
import json
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = "https://raw.githubusercontent.com/WorldHealthOrganization/anthro/master/data-raw/growthstandards/"
FILES = {"weight": "weianthro.txt", "length": "lenanthro.txt", "head": "hcanthro.txt"}
SEX = {"1": "boy", "2": "girl"}


def keep(day: int, last: int) -> bool:
    return day <= 60 or day % 7 == 0 or day == last


def main() -> None:
    out = {"source": "WHO Child Growth Standards, via " + BASE, "measures": {}}
    for measure, name in FILES.items():
        text = urllib.request.urlopen(BASE + name, timeout=30).read().decode()
        rows = list(csv.DictReader(io.StringIO(text), delimiter="\t"))
        last = max(int(r["age"]) for r in rows)
        table: dict[str, list] = {"boy": [], "girl": []}
        for r in rows:
            day = int(r["age"])
            if keep(day, last):
                table[SEX[r["sex"]]].append([day, float(r["l"]), float(r["m"]), float(r["s"])])
        out["measures"][measure] = table
    path = ROOT / "hearth" / "who_growth.json"
    path.write_text(json.dumps(out, separators=(",", ":")) + "\n")
    print(f"Wrote {path.relative_to(ROOT)} ({path.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
