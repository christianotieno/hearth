"""Hearth from the terminal, for people and for Claude: `uv run python -m hearth.cli [command]`.

Talks to the running Hearth over its API (not the database), so every open page updates live,
just as if someone had tapped the button. Point it elsewhere with HEARTH_URL.

    brief                       today: events, orders due, the supply run (the default)
    events [--days N]           what's on, from today
    orders                      standing orders, most urgent first
    done NAME [--by WHO]        mark an order done today
    order NAME --every N [--owner WHO]   add a standing order
    supply                      what's on the supply run
    buy TEXT [TEXT...]          add to the supply run
    got TEXT [TEXT...]          tick off the supply run
    waiting                     replies and papers we're waiting on, ones to chase first
    wait TEXT --on WHO [--chase N]   add something we're waiting for (chase in N days, default 7)
    nudged TEXT                 you chased it: check again in a week
    heard TEXT                  it came: take it off the list

Names match case-insensitively, by a unique part of the name ("bed" finds "Change the bedsheets").
Add --json to any read command for machine-readable output.
"""

import argparse
import json
import os
import sys
from datetime import date, datetime, timedelta

import httpx

from .config import load_settings


class Oops(Exception):
    """A problem worth one line on stderr, not a traceback."""


# ---------- matching and status ----------

def find(rows: list[dict], query: str, key: str, what: str) -> dict:
    q = query.strip().lower()
    exact = [r for r in rows if r[key].lower() == q]
    if exact:
        return exact[0]
    hits = [r for r in rows if q in r[key].lower()]
    if len(hits) == 1:
        return hits[0]
    if not hits:
        raise Oops(f'No {what} matches "{query}".')
    raise Oops(f'"{query}" matches several {what}s: ' + ", ".join(r[key] for r in hits))


def order_status(r: dict, today: date) -> dict:
    """Same rules as the page (rhythmStatus in hearth.js)."""
    if not r["last"]:
        return {"state": "new", "left": None, "label": "not done yet"}
    left = r["every"] - (today - date.fromisoformat(r["last"])).days
    label = (f"{-left} day{'s' if left != -1 else ''} over" if left < 0 else "due today" if left == 0
             else "due tomorrow" if left == 1 else f"in {left} days")
    state = "over" if left < 0 else "soon" if left <= max(1, round(r["every"] * 0.2)) else "ok"
    return {"state": state, "left": left, "label": label}


RANK = {"over": 0, "new": 1, "soon": 2, "ok": 3}


def wait_status(w: dict, today: date) -> dict:
    """Same rules as the page (waitStatus in hearth.js)."""
    if not w["chase"]:
        return {"state": "ok", "left": None, "label": "no chase date"}
    left = (date.fromisoformat(w["chase"]) - today).days
    label = ("chase now" if left < 0 else "chase today" if left == 0 else "chase tomorrow" if left == 1
             else f"chase in {left} days")
    return {"state": "over" if left <= 0 else "soon" if left <= 2 else "ok", "left": left, "label": label}


def sorted_waits(waits: list[dict], today: date) -> list[dict]:
    out = [{**w, "status": wait_status(w, today)} for w in waits]
    return sorted(out, key=lambda w: ({"over": 0, "soon": 1, "ok": 2}[w["status"]["state"]], w["since"]))


def sorted_orders(rhythms: list[dict], today: date) -> list[dict]:
    out = [{**r, "status": order_status(r, today)} for r in rhythms]
    return sorted(out, key=lambda r: (RANK[r["status"]["state"]], r["status"]["left"] or 0))


def events_between(events: list[dict], first: date, last: date) -> list[dict]:
    """Events that touch any day from first to last, inclusive (all-day ends are exclusive)."""
    out = []
    for e in events:
        start = date.fromisoformat(e["start"][:10])
        end = date.fromisoformat(e["end"][:10])
        if e["allDay"]:
            end -= timedelta(days=1)
        if start <= last and end >= first:
            out.append(e)
    return out


def when(e: dict, today: date) -> str:
    start = date.fromisoformat(e["start"][:10])
    day = "today" if start == today else "tomorrow" if start == today + timedelta(days=1) else start.strftime("%a %d %b")
    if e["allDay"]:
        return f"{day}, all day"
    return f"{day} {e['start'][11:16]}–{e['end'][11:16]}"


# ---------- the client ----------

class Hearth:
    def __init__(self, http: httpx.Client, today: date):
        self.http = http
        self.today = today

    def call(self, method: str, path: str, body: dict | None = None):
        try:
            res = self.http.request(method, path, json=body)
        except httpx.ConnectError:
            raise Oops(f"Hearth isn't answering at {self.http.base_url}. Is it running?") from None
        if res.status_code >= 400:
            raise Oops(f"Hearth said {res.status_code}: {res.text[:200]}")
        return res.json()

    def state(self) -> dict:
        return self.call("GET", "/api/state")

    def events(self, days: int) -> list[dict]:
        cal = self.call("GET", "/api/calendar")
        return events_between(cal["events"], self.today, self.today + timedelta(days=days - 1))

    def member(self, members: list[dict], who: str | None) -> str | None:
        if who:
            return find(members, who, "name", "person")["id"]
        return members[0]["id"] if len(members) == 1 else None  # one person: it was them

    def done(self, name: str, by: str | None) -> dict:
        st = self.state()
        r = find(st["rhythms"], name, "name", "order")
        return self.call("PATCH", f"/api/rhythms/{r['id']}",
                         {"last": self.today.isoformat(), "last_by": self.member(st["members"], by)})

    def add_order(self, name: str, every: int, owner: str | None) -> dict:
        owner_id = find(self.state()["members"], owner, "name", "person")["id"] if owner else None
        return self.call("POST", "/api/rhythms", {"name": name, "every": every, "owner": owner_id})

    def buy(self, text: str, by: str | None) -> dict:
        return self.call("POST", "/api/items", {"text": text, "by": self.member(self.state()["members"], by)})

    def find_wait(self, text: str) -> dict:
        waits = [{**w, "label": f"{w['who']}: {w['text']}"} for w in self.state()["waits"]]
        return find(waits, text, "label", "waiting item")

    def wait(self, text: str, who: str, chase_days: int, by: str | None) -> dict:
        chase = (self.today + timedelta(days=chase_days)).isoformat() if chase_days > 0 else None
        return self.call("POST", "/api/waits", {"text": text, "who": who, "since": self.today.isoformat(),
                                                "chase": chase, "by": self.member(self.state()["members"], by)})

    def nudged(self, text: str) -> dict:
        w = self.find_wait(text)
        return self.call("PATCH", f"/api/waits/{w['id']}", {"chase": (self.today + timedelta(days=7)).isoformat()})

    def heard(self, text: str) -> dict:
        w = self.find_wait(text)
        self.call("DELETE", f"/api/waits/{w['id']}")
        return w

    def got(self, text: str) -> dict:
        open_items = [i for i in self.state()["items"] if not i["done"]]
        item = find(open_items, text, "text", "supply item")
        return self.call("PATCH", f"/api/items/{item['id']}", {"done": True})


# ---------- output ----------

def show_orders(orders: list[dict], members: dict[str, str]) -> list[str]:
    lines = []
    for r in orders:
        owner = f" ({members.get(r['owner'], '?')})" if r["owner"] else ""
        lines.append(f"  {r['status']['label']:<14} {r['name']}{owner} · every {r['every']}d")
    return lines or ["  none"]


def show_events(events: list[dict], today: date) -> list[str]:
    lines = []
    for e in events:
        where = f" @ {e['where']}" if e["where"] else ""
        lines.append(f"  {when(e, today):<24} {e['title']}{where}  [{e['calendar']}]")
    return lines or ["  nothing on"]


def show_waits(waits: list[dict], today: date) -> list[str]:
    lines = []
    for w in waits:
        days = (today - date.fromisoformat(w["since"])).days
        lines.append(f"  {w['status']['label']:<16} {w['who']}: {w['text']} · {days}d")
    return lines or ["  nothing pending"]


def run(h: Hearth, args) -> str:
    today = h.today
    if args.cmd == "brief":
        st = h.state()
        members = {m["id"]: m["name"] for m in st["members"]}
        events = h.events(2)
        orders = [r for r in sorted_orders(st["rhythms"], today) if r["status"]["state"] != "ok"]
        items = [i["text"] for i in st["items"] if not i["done"]]
        waits = sorted_waits(st.get("waits", []), today)
        if args.json:
            return json.dumps({"today": today.isoformat(), "events": events, "orders": orders, "supply": items,
                               "waiting": waits}, indent=2)
        return "\n".join([
            f"{today.strftime('%A %d %B')}, {st['place']}",
            "", "Today and tomorrow", *show_events(events, today),
            "", "Orders due", *show_orders(orders, members),
            "", "Supply run", *([f"  {t}" for t in items] or ["  empty"]),
            "", "Waiting on", *show_waits(waits, today),
        ])
    if args.cmd == "events":
        events = h.events(args.days)
        return json.dumps(events, indent=2) if args.json else "\n".join(show_events(events, today))
    if args.cmd == "orders":
        st = h.state()
        orders = sorted_orders(st["rhythms"], today)
        if args.json:
            return json.dumps(orders, indent=2)
        return "\n".join(show_orders(orders, {m["id"]: m["name"] for m in st["members"]}))
    if args.cmd == "supply":
        items = [i for i in h.state()["items"] if not i["done"]]
        return json.dumps(items, indent=2) if args.json else "\n".join(f"  {i['text']}" for i in items) or "  empty"
    if args.cmd == "waiting":
        waits = sorted_waits(h.state()["waits"], today)
        return json.dumps(waits, indent=2) if args.json else "\n".join(show_waits(waits, today))
    if args.cmd == "wait":
        w = h.wait(" ".join(args.text), args.on, args.chase, args.by)
        return f"Waiting on {w['who']}: {w['text']}" + (f" (chase {w['chase']})" if w["chase"] else "")
    if args.cmd == "nudged":
        w = h.nudged(" ".join(args.text))
        return f"Nudged {w['who']}: checking again {w['chase']}"
    if args.cmd == "heard":
        w = h.heard(" ".join(args.text))
        return f"Heard back: {w['who']}: {w['text']}"
    if args.cmd == "done":
        r = h.done(" ".join(args.name), args.by)
        return f"Done: {r['name']} (next in {r['every']} days)"
    if args.cmd == "order":
        r = h.add_order(" ".join(args.name), args.every, args.owner)
        return f"Added: {r['name']}, every {r['every']} days"
    if args.cmd == "buy":
        return "\n".join(f"Added: {h.buy(t, args.by)['text']}" for t in args.text)
    if args.cmd == "got":
        return "\n".join(f"Got: {h.got(t)['text']}" for t in args.text)
    raise Oops(f"Unknown command {args.cmd}")


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="hearth", description="Hearth from the terminal.")
    sub = p.add_subparsers(dest="cmd")
    for name in ("brief", "orders", "supply", "waiting"):
        sub.add_parser(name).add_argument("--json", action="store_true")
    ev = sub.add_parser("events")
    ev.add_argument("--days", type=int, default=7)
    ev.add_argument("--json", action="store_true")
    done = sub.add_parser("done")
    done.add_argument("name", nargs="+")
    done.add_argument("--by")
    order = sub.add_parser("order")
    order.add_argument("name", nargs="+")
    order.add_argument("--every", type=int, required=True)
    order.add_argument("--owner")
    buy = sub.add_parser("buy")
    buy.add_argument("text", nargs="+")
    buy.add_argument("--by")
    sub.add_parser("got").add_argument("text", nargs="+")
    wait = sub.add_parser("wait")
    wait.add_argument("text", nargs="+")
    wait.add_argument("--on", required=True, help="who it's with")
    wait.add_argument("--chase", type=int, default=7, help="days until you'd chase them (0 = no date)")
    wait.add_argument("--by")
    sub.add_parser("nudged").add_argument("text", nargs="+")
    sub.add_parser("heard").add_argument("text", nargs="+")
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if not args.cmd:
        args = parser().parse_args(["brief", *(argv or sys.argv[1:])])
    settings = load_settings()
    url = os.environ.get("HEARTH_URL", f"http://localhost:{settings.port}")
    try:
        with httpx.Client(base_url=url, timeout=30) as http:
            print(run(Hearth(http, datetime.now(settings.tz).date()), args))
    except Oops as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
