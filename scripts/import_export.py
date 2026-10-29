"""Imports chores and supply items from a JSON export (e.g. data/claude-export.json) into Hearth's database.

Usage: uv run python scripts/import_export.py data/claude-export.json
Existing rows with the same id are replaced, so running it twice is safe.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hearth.config import load_settings  # noqa: E402
from hearth.db import Store  # noqa: E402


def main(path: str) -> None:
    data = json.loads(Path(path).read_text())
    store = Store(load_settings().db_path)
    for r in data.get("rhythms", []):
        store.add_rhythm(r["name"], int(r["every"]), r.get("last"), row_id=r["id"])
    for i in data.get("items", []):
        store.add_item(i["text"], done=bool(i.get("done")), at=i.get("at"), row_id=i["id"])
    print(f"Imported {len(data.get('rhythms', []))} standing orders and {len(data.get('items', []))} supply items.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
