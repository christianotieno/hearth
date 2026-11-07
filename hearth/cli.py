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
    launch                      launch goals against their pace, and the gates (this Mac only)
    log GOAL [AMOUNT] [--note N]     log progress on a goal (default 1; negative to correct)
    goal NAME --target N --unit U --due YYYY-MM-DD   add a launch goal
    gate NAME [--due YYYY-MM-DD]     add a go/no-go gate
    passed GATE                 mark a gate passed today
    kids                        the children: growth percentiles, check-ups and vaccines due, firsts
    kid NAME --born YYYY-MM-DD --sex boy|girl   add a child
    measure [--weight KG] [--length CM] [--head CM] [--day D] [--kid K]   log a measurement
    had ITEM [--day D] [--kid K] [--extra]   a check-up or vaccine was done ("2-month vaccines");
                                --extra adds something outside the schedule ("RSV antibody")
    first TEXT [--day D] [--kid K]   log a first ("First smile")
    seen MILESTONE [--day D] [--kid K] [--was FIRST]   tick a milestone on the checklist ("head up");
                                --was turns a first already logged into that milestone, keeping its day
    forget FIRST [--kid K]      remove a first (or untick a milestone) logged by mistake
    ask QUESTION [--kid K]      a question to bring to the next check-up
    prep [--kid K]              what to bring to the next check-up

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

    def launch(self) -> dict:
        return self.call("GET", "/api/launch")

    def log(self, goal: str, amount: float, note: str) -> tuple[dict, dict]:
        g = find(self.launch()["goals"], goal, "name", "goal")
        return g, self.call("POST", f"/api/launch/goals/{g['id']}/log", {"amount": amount, "note": note})

    def add_goal(self, name: str, target: float, unit: str, due: str, start: str | None) -> dict:
        return self.call("POST", "/api/launch/goals", {"name": name, "target": target, "unit": unit, "due": due,
                                                       "start": start or self.today.isoformat()})

    def add_gate(self, name: str, due: str | None) -> dict:
        return self.call("POST", "/api/launch/gates", {"name": name, "due": due})

    def passed(self, gate: str) -> dict:
        g = find([x for x in self.launch()["gates"] if not x["done"]], gate, "name", "open gate")
        return self.call("PATCH", f"/api/launch/gates/{g['id']}", {"done": self.today.isoformat()})

    def kids(self) -> dict:
        return self.call("GET", "/api/kids")

    def kid(self, name: str | None) -> dict:
        kids = self.kids()["kids"]
        if name:
            return find(kids, name, "name", "child")
        if len(kids) == 1:
            return kids[0]
        raise Oops("Which child? Add --kid NAME." if kids else "No children yet. Add one with: kid NAME --born YYYY-MM-DD --sex boy|girl")

    def add_kid(self, name: str, born: str, sex: str) -> dict:
        return self.call("POST", "/api/kids", {"name": name, "born": born, "sex": sex})

    def measure(self, kid: str | None, day: str | None, weight: float | None, length: float | None,
                head: float | None, note: str) -> tuple[dict, dict]:
        k = self.kid(kid)
        row = self.call("POST", f"/api/kids/{k['id']}/growth", {"day": day, "weight": weight, "length": length,
                                                                 "head": head, "note": note})
        return k, row

    def had(self, kid: str | None, item: str, day: str | None, extra: bool) -> tuple[dict, dict]:
        k = self.kid(kid)
        if extra:
            return k, self.call("POST", f"/api/kids/{k['id']}/care", {"name": item, "day": day})
        listed = [c for c in k["care"] if c["code"]]
        starts = [c for c in listed if c["name"].lower().startswith(item.lower())]  # "2-month" isn't "12-month"
        c = starts[0] if len(starts) == 1 else find(listed, item, "name", "check-up or vaccine")
        body = {"day": day} if day else {}
        return k, {**self.call("PUT", f"/api/kids/{k['id']}/care/{c['code']}", body), "name": c["name"]}

    def first(self, kid: str | None, text: str, day: str | None) -> tuple[dict, dict]:
        k = self.kid(kid)
        return k, self.call("POST", f"/api/kids/{k['id']}/firsts", {"text": text, "day": day})

    def seen(self, kid: str | None, text: str, day: str | None, was: str | None = None) -> tuple[dict, dict]:
        k = self.kid(kid)
        items = [i for c in k["milestones"]["checkpoints"] for i in c["items"]]
        m = find(items, text, "text", "milestone")
        if was:
            f = find([f for f in k["firsts"] if not f["code"]], was, "text", "first")
            return k, self.call("PATCH", f"/api/firsts/{f['id']}", {"code": m["code"], **({"day": day} if day else {})})
        return k, self.call("POST", f"/api/kids/{k['id']}/firsts", {"code": m["code"], "day": day})

    def forget(self, kid: str | None, text: str) -> tuple[dict, dict]:
        k = self.kid(kid)
        f = find(k["firsts"], text, "text", "first")
        self.call("DELETE", f"/api/firsts/{f['id']}")
        return k, f

    def ask(self, kid: str | None, text: str) -> tuple[dict, dict]:
        k = self.kid(kid)
        return k, self.call("POST", f"/api/kids/{k['id']}/questions", {"text": text})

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


def num(n: float) -> str:
    return f"{n:,.0f}" if float(n).is_integer() or abs(n) >= 10 else f"{n:,.1f}"


def show_launch(st: dict) -> list[str]:
    lines = ["Goals"]
    for g in st["goals"]:
        week = f" · +{num(g['week'])} this week" if g["week"] else ""
        lines.append(f"  {g['status']['label']:<28} {g['name']}: {num(g['progress'])} / {num(g['target'])} {g['unit']}"
                     f" · by {g['due']}{week}")
    if not st["goals"]:
        lines.append("  none")
    lines += ["", "Gates"]
    for g in st["gates"]:
        mark = "x" if g["done"] else "!" if g["state"] == "over" else " "
        when = f" · passed {g['done']}" if g["done"] else f" · by {g['due']}" if g["due"] else ""
        lines.append(f"  [{mark}] {g['name']}{when}")
    if not st["gates"]:
        lines.append("  none")
    return lines


def care_due(k: dict) -> list[dict]:
    return [c for c in k["care"] if c["state"] in ("over", "due", "soon")]


def show_kids(st: dict) -> list[str]:
    lines = []
    for k in st["kids"]:
        lines += [f"{k['name']}, {k['age_text']} (born {k['born']})", "  Growth"]
        for m, g in k["growth"].items():
            p = g["latest"]
            lines.append(f"    {m.capitalize():<7} {num(p['value'])} {g['unit']:<3} {p['label']} · {p['day']}" if p
                         else f"    {m.capitalize():<7} not measured yet")
            lines += [f"    ! {n}" for n in g["notes"]]
        due = care_due(k)
        later = [c for c in k["care"] if c["state"] == "later"][:2]
        asking = [c for c in k["care"] if c["state"] == "check"]
        lines.append("  Check-ups and vaccines")
        lines += [f"    {c['label']:<14} {c['name']} ({c['due']})" for c in due + later]
        if asking:
            lines.append(f"    {len(asking)} earlier ones not ticked yet: {', '.join(c['name'] for c in asking)}")
        cps = k["milestones"]["checkpoints"]
        focus = next(c for c in cps if c["months"] == k["milestones"]["focus"])
        lines.append(f"  Milestones: {focus['seen']} of {focus['total']} seen for {focus['label']}"
                     + "".join(f", {c['seen']}/{c['total']} for {c['label']}" for c in cps if c["reached"] and c is not focus))
        lines.append("  Firsts")
        lines += [f"    {f['day']}  {f['text']} (at {f['age_text']})" for f in k["firsts"][:5]] or ["    none yet"]
        lines.append("")
    return lines[:-1] or ["No children yet. Add one with: kid NAME --born YYYY-MM-DD --sex boy|girl"]


def show_prep(k: dict) -> list[str]:
    p = k["prep"]
    if not p:
        return [f"{k['name']}: no check-ups left on the schedule."]
    lines = [f"{k['name']}: {p['visit']} ({p['label'].lower()}, due {p['due']})", "", "Growth"]
    lines += [f"  {g}" for g in p["growth"]] or ["  nothing measured yet"]
    lines += ["", f"New since {p['since']}"]
    lines += [f"  {f['day']}  {f['text']}" for f in p["seen"]] or ["  nothing logged"]
    lines += ["", "Not seen yet (worth mentioning if you haven't noticed them)"]
    lines += [f"  by {m['months']} months: {m['text']}" for m in p["not_seen"]] or ["  none"]
    lines += ["", "Questions"]
    lines += [f"  {q['text']}" for q in p["questions"]] or ["  none yet"]
    return lines


def run(h: Hearth, args) -> str:
    today = h.today
    if args.cmd == "brief":
        st = h.state()
        members = {m["id"]: m["name"] for m in st["members"]}
        events = h.events(2)
        orders = [r for r in sorted_orders(st["rhythms"], today) if r["status"]["state"] != "ok"]
        items = [i["text"] for i in st["items"] if not i["done"]]
        waits = sorted_waits(st.get("waits", []), today)
        care = [{"child": k["name"], **c} for k in h.kids()["kids"] for c in care_due(k)]
        if args.json:
            return json.dumps({"today": today.isoformat(), "events": events, "orders": orders, "supply": items,
                               "waiting": waits, "care": care}, indent=2)
        kids = ["", "Check-ups and vaccines", *[f"  {c['label']:<14} {c['child']}: {c['name']}" for c in care]] if care else []
        return "\n".join([
            f"{today.strftime('%A %d %B')}, {st['place']}",
            "", "Today and tomorrow", *show_events(events, today),
            "", "Orders due", *show_orders(orders, members),
            "", "Supply run", *([f"  {t}" for t in items] or ["  empty"]),
            "", "Waiting on", *show_waits(waits, today),
            *kids,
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
    if args.cmd == "launch":
        st = h.launch()
        return json.dumps(st, indent=2) if args.json else "\n".join(show_launch(st))
    if args.cmd == "log":
        words = list(args.goal)
        amount = 1.0
        if len(words) > 1:
            try:
                amount = float(words[-1])
                words = words[:-1]
            except ValueError:
                pass
        g, row = h.log(" ".join(words), amount, args.note or "")
        return f"Logged {'+' if amount > 0 else ''}{num(amount)} {g['unit']}: {g['name']}"
    if args.cmd == "goal":
        g = h.add_goal(" ".join(args.name), args.target, args.unit, args.due, args.start)
        return f"Goal: {g['name']}, {num(g['target'])} {g['unit']} by {g['due']}"
    if args.cmd == "gate":
        g = h.add_gate(" ".join(args.name), args.due)
        return f"Gate: {g['name']}" + (f" by {g['due']}" if g["due"] else "")
    if args.cmd == "passed":
        g = h.passed(" ".join(args.name))
        return f"Passed: {g['name']} ({g['done']})"
    if args.cmd == "kids":
        st = h.kids()
        return json.dumps(st, indent=2) if args.json else "\n".join(show_kids(st))
    if args.cmd == "kid":
        k = h.add_kid(" ".join(args.name), args.born, args.sex)
        return f"Welcome, {k['name']} (born {k['born']})"
    if args.cmd == "measure":
        k, row = h.measure(args.kid, args.day, args.weight, args.length, args.head, args.note or "")
        pts = h.kid(k["name"])["growth"]
        got = [f"{m} {num(row[m])} {pts[m]['unit']} ({next(p['label'] for p in pts[m]['points'] if p['id'] == row['id'])})"
               for m in ("weight", "length", "head") if row[m] is not None]
        return f"{k['name']}, {row['day']}: " + ", ".join(got)
    if args.cmd == "had":
        k, c = h.had(args.kid, " ".join(args.item), args.day, args.extra)
        return f"{k['name']}: {c['name']} done" + (f" {c['day']}" if c["day"] else "")
    if args.cmd == "seen":
        k, f = h.seen(args.kid, " ".join(args.text), args.day, args.was)
        return f"{k['name']}: {f['text']} ({f['day']})"
    if args.cmd == "forget":
        k, f = h.forget(args.kid, " ".join(args.text))
        return f"{k['name']}: removed {f['text']} ({f['day']})"
    if args.cmd == "ask":
        k, q = h.ask(args.kid, " ".join(args.text))
        return f"For {k['name']}'s next check-up: {q['text']}"
    if args.cmd == "prep":
        return "\n".join(show_prep(h.kid(args.kid)))
    if args.cmd == "first":
        k, f = h.first(args.kid, " ".join(args.text), args.day)
        return f"{k['name']}: {f['text']} ({f['day']})"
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
    for name in ("brief", "orders", "supply", "waiting", "launch", "kids"):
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
    log = sub.add_parser("log")
    log.add_argument("goal", nargs="+", help="goal name, then optionally the amount")
    log.add_argument("--note")
    goal = sub.add_parser("goal")
    goal.add_argument("name", nargs="+")
    goal.add_argument("--target", type=float, required=True)
    goal.add_argument("--unit", required=True)
    goal.add_argument("--due", required=True)
    goal.add_argument("--start", help="when the pace is measured from (default today)")
    gate = sub.add_parser("gate")
    gate.add_argument("name", nargs="+")
    gate.add_argument("--due")
    sub.add_parser("passed").add_argument("name", nargs="+")
    kid = sub.add_parser("kid")
    kid.add_argument("name", nargs="+")
    kid.add_argument("--born", required=True, help="YYYY-MM-DD")
    kid.add_argument("--sex", required=True, choices=("boy", "girl"), help="picks the WHO growth curves")
    measure = sub.add_parser("measure")
    measure.add_argument("--weight", type=float, help="kg")
    measure.add_argument("--length", type=float, help="cm")
    measure.add_argument("--head", type=float, help="cm, head circumference")
    measure.add_argument("--day", help="YYYY-MM-DD (default today)")
    measure.add_argument("--note")
    measure.add_argument("--kid")
    had = sub.add_parser("had")
    had.add_argument("item", nargs="+")
    had.add_argument("--day", help="YYYY-MM-DD (default today)")
    had.add_argument("--kid")
    had.add_argument("--extra", action="store_true", help="something outside the schedule")
    first = sub.add_parser("first")
    first.add_argument("text", nargs="+")
    first.add_argument("--day", help="YYYY-MM-DD (default today)")
    first.add_argument("--kid")
    seen = sub.add_parser("seen")
    seen.add_argument("text", nargs="+")
    seen.add_argument("--day", help="YYYY-MM-DD (default today)")
    seen.add_argument("--kid")
    seen.add_argument("--was", help="a first already logged that is this milestone")
    forget = sub.add_parser("forget")
    forget.add_argument("text", nargs="+")
    forget.add_argument("--kid")
    ask = sub.add_parser("ask")
    ask.add_argument("text", nargs="+")
    ask.add_argument("--kid")
    sub.add_parser("prep").add_argument("--kid")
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
