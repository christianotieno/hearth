"""SQLite storage for household members, standing orders (rhythms), the supply list, things the house is waiting on, event checklists, found places and venues."""

import json
import secrets
import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS members (
    id      TEXT PRIMARY KEY,
    name    TEXT NOT NULL,
    color   TEXT NOT NULL,
    created INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS rhythms (
    id      TEXT PRIMARY KEY,
    name    TEXT NOT NULL,
    every   INTEGER NOT NULL CHECK (every BETWEEN 1 AND 365),
    last    TEXT,               -- YYYY-MM-DD the job was last done
    owner   TEXT,               -- member id, NULL = anyone
    last_by TEXT,               -- member id who last did it
    created INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS items (
    id   TEXT PRIMARY KEY,
    text TEXT NOT NULL,
    done INTEGER NOT NULL DEFAULT 0,
    at   INTEGER NOT NULL,      -- ms since epoch, list order
    by   TEXT                   -- member id who added it
);
CREATE TABLE IF NOT EXISTS waits (
    id    TEXT PRIMARY KEY,
    text  TEXT NOT NULL,        -- what we're waiting for
    who   TEXT NOT NULL,        -- who it's with: a person, a bank, an office
    since TEXT NOT NULL,        -- YYYY-MM-DD the ball went to them
    chase TEXT,                 -- YYYY-MM-DD to nudge them if nothing has come; NULL = no date
    at    INTEGER NOT NULL,     -- ms since epoch
    by    TEXT                  -- member id who added it
);
CREATE TABLE IF NOT EXISTS goals (
    id     TEXT PRIMARY KEY,
    name   TEXT NOT NULL,
    unit   TEXT NOT NULL,       -- what's counted: 'chapters', 'problems', '€'
    target REAL NOT NULL,
    start  TEXT NOT NULL,       -- YYYY-MM-DD the pace is measured from
    due    TEXT NOT NULL,       -- YYYY-MM-DD
    at     INTEGER NOT NULL     -- ms since epoch, list order
);
CREATE TABLE IF NOT EXISTS goal_log (
    id     TEXT PRIMARY KEY,
    goal   TEXT NOT NULL,       -- goals.id
    day    TEXT NOT NULL,       -- YYYY-MM-DD
    amount REAL NOT NULL,       -- negative to correct a mistake
    note   TEXT NOT NULL DEFAULT '',
    at     INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS gates (
    id   TEXT PRIMARY KEY,
    name TEXT NOT NULL,         -- a go/no-go check, e.g. 'PR granted', 'Offer signed'
    due  TEXT,                  -- YYYY-MM-DD it should pass by; NULL = no date
    done TEXT,                  -- YYYY-MM-DD it passed; NULL = not yet
    at   INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS checks (
    id   TEXT PRIMARY KEY,
    uid  TEXT NOT NULL,         -- calendar event UID: a repeating event keeps one list
    text TEXT NOT NULL,
    at   INTEGER NOT NULL       -- ms since epoch, list order
);
CREATE TABLE IF NOT EXISTS checks_done (
    check_id TEXT NOT NULL,
    event    TEXT NOT NULL,     -- event id (UID + start): ticks start fresh on each repeat
    by       TEXT,              -- member id who ticked it
    PRIMARY KEY (check_id, event)
);
CREATE TABLE IF NOT EXISTS health (
    metric TEXT NOT NULL,       -- Apple Health name, e.g. 'resting_heart_rate', 'sleep_analysis'
    day    TEXT NOT NULL,       -- YYYY-MM-DD (for sleep: the morning you woke up)
    value  REAL NOT NULL,       -- in standard units: kcal, km, kg, hours, ms, count/min
    extra  TEXT NOT NULL DEFAULT '{}',  -- JSON: sleep stages, heart-rate min/max
    PRIMARY KEY (metric, day)
);
CREATE TABLE IF NOT EXISTS metrics (
    source TEXT NOT NULL,       -- 'github', 'x', 'instagram', 'linkedin'
    key    TEXT NOT NULL,       -- 'followers', 'stars', 'connections'
    day    TEXT NOT NULL,       -- YYYY-MM-DD; the day's last reading wins
    value  REAL NOT NULL,
    PRIMARY KEY (source, key, day)
);
CREATE TABLE IF NOT EXISTS prefs (
    key   TEXT PRIMARY KEY,     -- e.g. 'home'
    value TEXT NOT NULL         -- JSON
);
CREATE TABLE IF NOT EXISTS places (
    key TEXT PRIMARY KEY,       -- normalised event location text
    lat REAL,                   -- NULL = looked up, nothing found
    lon REAL,
    at  INTEGER NOT NULL        -- seconds since epoch of the lookup
);
CREATE TABLE IF NOT EXISTS venues (
    uid     TEXT PRIMARY KEY,   -- calendar event UID: covers every repeat of the event
    name    TEXT NOT NULL,
    address TEXT NOT NULL,
    lat     REAL NOT NULL,
    lon     REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS modes (
    uid  TEXT PRIMARY KEY,      -- calendar event UID
    mode TEXT NOT NULL          -- 'drive' or 'walk'; no row = Hearth picks by distance
);
"""

TABLES = {
    "members": ("name", "color"),
    "rhythms": ("name", "every", "last", "owner", "last_by"),
    "items": ("text", "done", "by"),
    "checks": ("text",),
    "waits": ("text", "who", "since", "chase"),
    "goals": ("name", "unit", "target", "start", "due"),
    "gates": ("name", "due", "done"),
}


def new_id() -> str:
    return secrets.token_urlsafe(9)


def now_ms() -> int:
    return int(time.time() * 1000)


class Store:
    def __init__(self, path: Path | str):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(SCHEMA)
        self._lock = threading.Lock()

    def _rows(self, sql: str, args=()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, args).fetchall()]

    def _write(self, sql: str, args=()) -> int:
        with self._lock, self._conn:
            return self._conn.execute(sql, args).rowcount

    def snapshot(self) -> dict:
        items = self._rows("SELECT * FROM items ORDER BY at")
        for item in items:
            item["done"] = bool(item["done"])
        checks = self._rows("SELECT * FROM checks ORDER BY at")
        done: dict[str, dict] = {}
        for row in self._rows("SELECT * FROM checks_done"):
            done.setdefault(row["check_id"], {})[row["event"]] = row["by"]
        for check in checks:
            check["done"] = done.get(check["id"], {})  # event id -> who ticked it
        return {
            "members": self._rows("SELECT * FROM members ORDER BY created"),
            "rhythms": self._rows("SELECT * FROM rhythms ORDER BY created"),
            "items": items,
            "waits": self._rows("SELECT * FROM waits ORDER BY since, at"),
            "checks": checks,
        }

    def get(self, table: str, row_id: str) -> dict | None:
        rows = self._rows(f"SELECT * FROM {table} WHERE id = ?", (row_id,))
        return rows[0] if rows else None

    def add_member(self, name: str, color: str, row_id: str | None = None) -> dict:
        row = {"id": row_id or new_id(), "name": name, "color": color, "created": now_ms()}
        self._write("INSERT INTO members (id, name, color, created) VALUES (:id, :name, :color, :created)", row)
        return row

    def add_rhythm(self, name: str, every: int, last: str | None = None, owner: str | None = None,
                   last_by: str | None = None, row_id: str | None = None) -> dict:
        row = {"id": row_id or new_id(), "name": name, "every": every, "last": last,
               "owner": owner, "last_by": last_by, "created": now_ms()}
        self._write(
            "INSERT OR REPLACE INTO rhythms (id, name, every, last, owner, last_by, created) "
            "VALUES (:id, :name, :every, :last, :owner, :last_by, :created)", row)
        return row

    def add_item(self, text: str, by: str | None = None, done: bool = False, at: int | None = None,
                 row_id: str | None = None) -> dict:
        row = {"id": row_id or new_id(), "text": text, "done": done, "at": at or now_ms(), "by": by}
        self._write("INSERT OR REPLACE INTO items (id, text, done, at, by) VALUES (:id, :text, :done, :at, :by)", row)
        return row

    def add_wait(self, text: str, who: str, since: str, chase: str | None = None, by: str | None = None,
                 row_id: str | None = None, at: int | None = None) -> dict:
        row = {"id": row_id or new_id(), "text": text, "who": who, "since": since, "chase": chase,
               "at": at or now_ms(), "by": by}
        self._write("INSERT OR REPLACE INTO waits (id, text, who, since, chase, at, by) "
                    "VALUES (:id, :text, :who, :since, :chase, :at, :by)", row)
        return row

    # ---------- Launch: goals with a target and a deadline, and go/no-go gates (personal, /control only) ----------

    def add_goal(self, name: str, unit: str, target: float, start: str, due: str, row_id: str | None = None) -> dict:
        row = {"id": row_id or new_id(), "name": name, "unit": unit, "target": target, "start": start, "due": due,
               "at": now_ms()}
        self._write("INSERT OR REPLACE INTO goals (id, name, unit, target, start, due, at) "
                    "VALUES (:id, :name, :unit, :target, :start, :due, :at)", row)
        return row

    def log_goal(self, goal: str, day: str, amount: float, note: str = "") -> dict | None:
        if not self.get("goals", goal):
            return None
        row = {"id": new_id(), "goal": goal, "day": day, "amount": amount, "note": note, "at": now_ms()}
        self._write("INSERT INTO goal_log (id, goal, day, amount, note, at) VALUES (:id, :goal, :day, :amount, :note, :at)", row)
        return row

    def goal_totals(self, since: str) -> dict[str, dict]:
        """Per goal: everything logged, what was logged since `since`, and the last day anything was."""
        rows = self._rows("SELECT goal, SUM(amount) AS total, SUM(CASE WHEN day >= ? THEN amount ELSE 0 END) AS recent, "
                          "MAX(day) AS last FROM goal_log GROUP BY goal", (since,))
        return {r["goal"]: r for r in rows}

    def goal_log(self, goal: str, limit: int = 20) -> list[dict]:
        return self._rows("SELECT * FROM goal_log WHERE goal = ? ORDER BY day DESC, at DESC LIMIT ?", (goal, limit))

    def goals(self) -> list[dict]:
        return self._rows("SELECT * FROM goals ORDER BY due, at")

    def gates(self) -> list[dict]:
        return self._rows("SELECT * FROM gates ORDER BY done IS NOT NULL, due IS NULL, due, at")

    def add_gate(self, name: str, due: str | None, row_id: str | None = None) -> dict:
        row = {"id": row_id or new_id(), "name": name, "due": due, "done": None, "at": now_ms()}
        self._write("INSERT OR REPLACE INTO gates (id, name, due, done, at) VALUES (:id, :name, :due, :done, :at)", row)
        return row

    def add_check(self, uid: str, text: str, row_id: str | None = None, at: int | None = None) -> dict:
        row = {"id": row_id or new_id(), "uid": uid, "text": text, "at": at or now_ms()}
        self._write("INSERT OR REPLACE INTO checks (id, uid, text, at) VALUES (:id, :uid, :text, :at)", row)
        return {**row, "done": {}}

    def tick(self, check_id: str, event: str, done: bool, by: str | None = None) -> bool:
        if not self.get("checks", check_id):
            return False
        if done:
            self._write("INSERT OR REPLACE INTO checks_done (check_id, event, by) VALUES (?, ?, ?)", (check_id, event, by))
        else:
            self._write("DELETE FROM checks_done WHERE check_id = ? AND event = ?", (check_id, event))
        return True

    def update(self, table: str, row_id: str, fields: dict) -> dict | None:
        fields = {k: v for k, v in fields.items() if k in TABLES[table]}
        if fields:
            sets = ", ".join(f"{k} = :{k}" for k in fields)
            if not self._write(f"UPDATE {table} SET {sets} WHERE id = :id", {**fields, "id": row_id}):
                return None
        return self.get(table, row_id)

    def delete(self, table: str, row_id: str) -> bool:
        if table == "members":
            # Chores and items keep working when someone is removed.
            self._write("UPDATE rhythms SET owner = NULL WHERE owner = ?", (row_id,))
            self._write("UPDATE rhythms SET last_by = NULL WHERE last_by = ?", (row_id,))
            self._write("UPDATE items SET by = NULL WHERE by = ?", (row_id,))
            self._write("UPDATE waits SET by = NULL WHERE by = ?", (row_id,))
            self._write("UPDATE checks_done SET by = NULL WHERE by = ?", (row_id,))
        if table == "checks":
            self._write("DELETE FROM checks_done WHERE check_id = ?", (row_id,))
        if table == "goals":
            self._write("DELETE FROM goal_log WHERE goal = ?", (row_id,))
        return self._write(f"DELETE FROM {table} WHERE id = ?", (row_id,)) > 0

    def clear_done_items(self) -> int:
        return self._write("DELETE FROM items WHERE done = 1")

    def get_pref(self, key: str):
        rows = self._rows("SELECT value FROM prefs WHERE key = ?", (key,))
        return json.loads(rows[0]["value"]) if rows else None

    def set_pref(self, key: str, value) -> None:
        if value is None:
            self._write("DELETE FROM prefs WHERE key = ?", (key,))
        else:
            self._write("INSERT OR REPLACE INTO prefs (key, value) VALUES (?, ?)", (key, json.dumps(value)))

    def record_metric(self, source: str, key: str, value: float, day: str | None = None) -> None:
        self._write("INSERT OR REPLACE INTO metrics (source, key, day, value) VALUES (?, ?, ?, ?)",
                    (source, key, day or time.strftime("%Y-%m-%d"), value))

    def add_metric(self, source: str, key: str, delta: float, day: str | None = None) -> None:
        """Adds to the day's running total (daily download and upload)."""
        self._write("INSERT INTO metrics (source, key, day, value) VALUES (?, ?, ?, ?) "
                    "ON CONFLICT (source, key, day) DO UPDATE SET value = value + excluded.value",
                    (source, key, day or time.strftime("%Y-%m-%d"), delta))

    def metric_series(self, source: str, key: str, since: str) -> list[list]:
        rows = self._rows("SELECT day, value FROM metrics WHERE source = ? AND key = ? AND day >= ? ORDER BY day", (source, key, since))
        return [[r["day"], r["value"]] for r in rows]

    def put_health(self, metric: str, day: str, value: float, extra: dict) -> None:
        self._write("INSERT OR REPLACE INTO health (metric, day, value, extra) VALUES (?, ?, ?, ?)",
                    (metric, day, value, json.dumps(extra, separators=(",", ":"))))

    def health_series(self, since: str) -> dict[str, list]:
        out: dict[str, list] = {}
        for r in self._rows("SELECT * FROM health WHERE day >= ? ORDER BY day", (since,)):
            out.setdefault(r["metric"], []).append([r["day"], r["value"], json.loads(r["extra"])])
        return out

    def get_place(self, key: str) -> dict | None:
        rows = self._rows("SELECT * FROM places WHERE key = ?", (key,))
        return rows[0] if rows else None

    def venues(self) -> dict[str, dict]:
        return {v["uid"]: v for v in self._rows("SELECT * FROM venues")}

    def set_venue(self, uid: str, name: str, address: str, lat: float, lon: float) -> dict:
        row = {"uid": uid, "name": name, "address": address, "lat": lat, "lon": lon}
        self._write("INSERT OR REPLACE INTO venues (uid, name, address, lat, lon) "
                    "VALUES (:uid, :name, :address, :lat, :lon)", row)
        return row

    def delete_venue(self, uid: str) -> bool:
        return self._write("DELETE FROM venues WHERE uid = ?", (uid,)) > 0

    def modes(self) -> dict[str, str]:
        return {r["uid"]: r["mode"] for r in self._rows("SELECT * FROM modes")}

    def set_mode(self, uid: str, mode: str | None) -> None:
        if mode is None:
            self._write("DELETE FROM modes WHERE uid = ?", (uid,))
        else:
            self._write("INSERT OR REPLACE INTO modes (uid, mode) VALUES (?, ?)", (uid, mode))

    def put_place(self, key: str, hit: dict | None) -> None:
        self._write("INSERT OR REPLACE INTO places (key, lat, lon, at) VALUES (?, ?, ?, ?)",
                    (key, hit and hit["lat"], hit and hit["lon"], int(time.time())))
