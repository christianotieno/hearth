"""SQLite storage for household members, standing orders (rhythms), the supply list, things the house is waiting on, job processes, money, the children's growth and care, event checklists, found places and venues."""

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
CREATE TABLE IF NOT EXISTS jobs (
    id       TEXT PRIMARY KEY,
    company  TEXT NOT NULL,
    role     TEXT NOT NULL DEFAULT '',
    stage    TEXT NOT NULL,     -- where it stands, in your words: 'Applied', 'Recruiter call', 'Code review'
    state    TEXT NOT NULL DEFAULT 'open' CHECK (state IN ('open', 'offer', 'closed')),
    next     TEXT NOT NULL DEFAULT '',  -- the next step: 'Python code review', 'Wait for feedback'
    next_day TEXT,              -- YYYY-MM-DD of the next step; NULL = no date
    applied  TEXT NOT NULL,     -- YYYY-MM-DD the process started
    touched  TEXT NOT NULL,     -- YYYY-MM-DD it last moved: a quiet process goes stale from here
    note     TEXT NOT NULL DEFAULT '',
    at       INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS money_cats (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    kind        TEXT NOT NULL DEFAULT 'out' CHECK (kind IN ('out', 'in', 'move')),  -- move = between own accounts
    limit_cents INTEGER,        -- monthly budget; NULL = no limit
    at          INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS money_rules (
    id    TEXT PRIMARY KEY,
    match TEXT NOT NULL UNIQUE, -- upper-case piece of the bank description, e.g. 'CONTINENTE'
    cat   TEXT NOT NULL,
    at    INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS money_tx (
    id           TEXT PRIMARY KEY,
    day          TEXT NOT NULL,     -- YYYY-MM-DD
    amount_cents INTEGER NOT NULL,  -- negative = money out
    text         TEXT NOT NULL,     -- the bank's description, or what you typed
    cat          TEXT,              -- money_cats.id; NULL = not sorted yet
    note         TEXT NOT NULL DEFAULT '',
    source       TEXT NOT NULL DEFAULT 'manual',  -- 'csv' or 'manual'
    fp           TEXT UNIQUE,       -- day|amount|text|n for imports: the same line never comes in twice
    at           INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS money_tx_day ON money_tx (day);
CREATE TABLE IF NOT EXISTS kids (
    id    TEXT PRIMARY KEY,
    name  TEXT NOT NULL,
    born  TEXT NOT NULL,        -- YYYY-MM-DD
    sex   TEXT NOT NULL CHECK (sex IN ('boy', 'girl')),  -- picks the WHO growth curves
    at    INTEGER NOT NULL      -- ms since epoch the child was added to Hearth
);
CREATE TABLE IF NOT EXISTS growth (
    id     TEXT PRIMARY KEY,
    kid    TEXT NOT NULL,       -- kids.id
    day    TEXT NOT NULL,       -- YYYY-MM-DD measured
    weight REAL,                -- kg; NULL = not measured that day
    length REAL,                -- cm, lying down (standing height from 2 years)
    head   REAL,                -- cm, head circumference
    note   TEXT NOT NULL DEFAULT '',
    at     INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS care (
    id    TEXT PRIMARY KEY,
    kid   TEXT NOT NULL,        -- kids.id
    code  TEXT,                 -- a check-up or vaccine in kids.SCHEDULE; NULL = something extra
    name  TEXT NOT NULL DEFAULT '',  -- for extras: 'Flu vaccine', 'RSV antibody'
    day   TEXT,                 -- YYYY-MM-DD it was done; NULL = done, date not noted
    at    INTEGER NOT NULL,
    UNIQUE (kid, code)
);
CREATE TABLE IF NOT EXISTS firsts (
    id    TEXT PRIMARY KEY,
    kid   TEXT NOT NULL,        -- kids.id
    day   TEXT NOT NULL,        -- YYYY-MM-DD
    text  TEXT NOT NULL,        -- 'First smile', 'Rolled over'
    code  TEXT,                 -- a milestone in milestones.ALL; NULL = the household's own first
    at    INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS questions (
    id    TEXT PRIMARY KEY,
    kid   TEXT NOT NULL,        -- kids.id
    text  TEXT NOT NULL,        -- something to ask at the next check-up
    asked TEXT,                 -- YYYY-MM-DD it was asked; NULL = still to ask
    at    INTEGER NOT NULL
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
    "jobs": ("company", "role", "stage", "state", "next", "next_day", "applied", "touched", "note"),
    "money_cats": ("name", "kind", "limit_cents"),
    "money_rules": ("match", "cat"),
    "money_tx": ("day", "amount_cents", "text", "cat", "note"),
    "kids": ("name", "born", "sex"),
    "firsts": ("day", "text", "code"),
    "questions": ("text", "asked"),
}


MONEY_CATS = [("Rent", "out"), ("Groceries", "out"), ("Baby", "out"), ("Utilities", "out"), ("Transport", "out"),
              ("Eating out", "out"), ("Health", "out"), ("Subscriptions", "out"), ("Other", "out"),
              ("Salary", "in"), ("Other income", "in"), ("Transfers", "move")]


def new_id() -> str:
    return secrets.token_urlsafe(9)


_last_ms = 0
_ms_lock = threading.Lock()


def now_ms() -> int:
    """Milliseconds since epoch, never the same twice: lists ordered by `at` keep the order things were added."""
    global _last_ms
    with _ms_lock:
        _last_ms = max(int(time.time() * 1000), _last_ms + 1)
        return _last_ms


class Store:
    def __init__(self, path: Path | str):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(SCHEMA)
        self._migrate()
        self._lock = threading.Lock()

    def _migrate(self) -> None:
        """Columns added after a table first shipped."""
        have = {r[1] for r in self._conn.execute("PRAGMA table_info(firsts)")}
        if "code" not in have:
            self._conn.execute("ALTER TABLE firsts ADD COLUMN code TEXT")
        if not self._conn.execute("SELECT 1 FROM money_cats LIMIT 1").fetchone():
            for name, kind in MONEY_CATS:
                self._conn.execute("INSERT INTO money_cats (id, name, kind, limit_cents, at) VALUES (?, ?, ?, NULL, ?)",
                                   (new_id(), name, kind, now_ms()))
        self._conn.commit()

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

    # ---------- Jobs: the hiring processes in flight (personal, /control only) ----------

    def jobs(self) -> list[dict]:
        return self._rows("SELECT * FROM jobs ORDER BY at")

    def add_job(self, company: str, role: str, stage: str, applied: str, next: str = "", next_day: str | None = None,
                note: str = "", row_id: str | None = None) -> dict:
        row = {"id": row_id or new_id(), "company": company, "role": role, "stage": stage, "state": "open",
               "next": next, "next_day": next_day, "applied": applied, "touched": applied, "note": note, "at": now_ms()}
        self._write("INSERT OR REPLACE INTO jobs (id, company, role, stage, state, next, next_day, applied, touched, note, at) "
                    "VALUES (:id, :company, :role, :stage, :state, :next, :next_day, :applied, :touched, :note, :at)", row)
        return row

    # ---------- Money: what comes in and goes out, against a monthly budget (personal, /control only) ----------

    def money_cats(self) -> list[dict]:
        return self._rows("SELECT * FROM money_cats ORDER BY kind DESC, at")

    def add_money_cat(self, name: str, kind: str = "out", limit_cents: int | None = None) -> dict:
        row = {"id": new_id(), "name": name, "kind": kind, "limit_cents": limit_cents, "at": now_ms()}
        self._write("INSERT INTO money_cats (id, name, kind, limit_cents, at) VALUES (:id, :name, :kind, :limit_cents, :at)", row)
        return row

    def money_rules(self) -> list[dict]:
        return self._rows("SELECT * FROM money_rules ORDER BY match")

    def set_money_rule(self, match: str, cat: str) -> dict:
        row = {"id": new_id(), "match": match.upper(), "cat": cat, "at": now_ms()}
        self._write("INSERT INTO money_rules (id, match, cat, at) VALUES (:id, :match, :cat, :at) "
                    "ON CONFLICT (match) DO UPDATE SET cat = excluded.cat", row)
        return self._rows("SELECT * FROM money_rules WHERE match = ?", (row["match"],))[0]

    def money_tx(self, since: str = "0000-00-00", until: str = "9999-99-99") -> list[dict]:
        """Rows with since <= day < until, newest first."""
        return self._rows("SELECT * FROM money_tx WHERE day >= ? AND day < ? ORDER BY day DESC, at DESC", (since, until))

    def add_tx(self, day: str, amount_cents: int, text: str, cat: str | None = None, note: str = "",
               source: str = "manual", fp: str | None = None) -> dict | None:
        """Adds one movement; None when an imported line with this fingerprint is already in."""
        row = {"id": new_id(), "day": day, "amount_cents": amount_cents, "text": text, "cat": cat, "note": note,
               "source": source, "fp": fp, "at": now_ms()}
        added = self._write("INSERT OR IGNORE INTO money_tx (id, day, amount_cents, text, cat, note, source, fp, at) "
                            "VALUES (:id, :day, :amount_cents, :text, :cat, :note, :source, :fp, :at)", row)
        return row if added else None

    def last_import(self) -> str | None:
        rows = self._rows("SELECT MAX(at) AS at FROM money_tx WHERE source = 'csv'")
        return time.strftime("%Y-%m-%d", time.localtime(rows[0]["at"] / 1000)) if rows[0]["at"] else None

    # ---------- Children: growth, check-ups and vaccines, firsts (shared with the household) ----------

    def kids(self) -> list[dict]:
        return self._rows("SELECT * FROM kids ORDER BY born, at")

    def add_kid(self, name: str, born: str, sex: str) -> dict:
        row = {"id": new_id(), "name": name, "born": born, "sex": sex, "at": now_ms()}
        self._write("INSERT INTO kids (id, name, born, sex, at) VALUES (:id, :name, :born, :sex, :at)", row)
        return row

    def kid_rows(self, table: str, kid: str) -> list[dict]:
        return self._rows(f"SELECT * FROM {table} WHERE kid = ? ORDER BY at", (kid,))

    def add_growth(self, kid: str, day: str, weight: float | None, length: float | None, head: float | None,
                   note: str = "", row_id: str | None = None) -> dict:
        row = {"id": row_id or new_id(), "kid": kid, "day": day, "weight": weight, "length": length, "head": head,
               "note": note, "at": now_ms()}
        self._write("INSERT OR REPLACE INTO growth (id, kid, day, weight, length, head, note, at) "
                    "VALUES (:id, :kid, :day, :weight, :length, :head, :note, :at)", row)
        return row

    def set_care(self, kid: str, code: str | None, day: str | None, name: str = "") -> dict:
        """Marks a scheduled check-up or vaccine done (again, if it was: the new date wins), or adds an extra."""
        row = {"id": new_id(), "kid": kid, "code": code, "name": name, "day": day, "at": now_ms()}
        self._write("INSERT INTO care (id, kid, code, name, day, at) VALUES (:id, :kid, :code, :name, :day, :at) "
                    "ON CONFLICT (kid, code) DO UPDATE SET day = excluded.day", row)
        if code:
            return self._rows("SELECT * FROM care WHERE kid = ? AND code = ?", (kid, code))[0]
        return row

    def add_first(self, kid: str, day: str, text: str, code: str | None = None, row_id: str | None = None) -> dict:
        """Logs a first. A milestone is logged once: logging it again moves its day."""
        if code:
            old = self._rows("SELECT * FROM firsts WHERE kid = ? AND code = ?", (kid, code))
            if old:
                return self.update("firsts", old[0]["id"], {"day": day})
        row = {"id": row_id or new_id(), "kid": kid, "day": day, "text": text, "code": code, "at": now_ms()}
        self._write("INSERT OR REPLACE INTO firsts (id, kid, day, text, code, at) VALUES (:id, :kid, :day, :text, :code, :at)", row)
        return row

    def add_question(self, kid: str, text: str, row_id: str | None = None) -> dict:
        row = {"id": row_id or new_id(), "kid": kid, "text": text, "asked": None, "at": now_ms()}
        self._write("INSERT OR REPLACE INTO questions (id, kid, text, asked, at) VALUES (:id, :kid, :text, :asked, :at)", row)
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
        if table == "money_cats":
            self._write("UPDATE money_tx SET cat = NULL WHERE cat = ?", (row_id,))
            self._write("DELETE FROM money_rules WHERE cat = ?", (row_id,))
        if table == "kids":
            for child in ("growth", "care", "firsts", "questions"):
                self._write(f"DELETE FROM {child} WHERE kid = ?", (row_id,))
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
