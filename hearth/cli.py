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
    review                      the Sunday review: chases, orders, jobs and goals that need a look, the week ahead
                                (this Mac only)
    jobs [--all]                job processes in flight, ones needing action first (--all: closed ones too)
    apply COMPANY [--role R] [--stage S] [--next N] [--on D] [--day D]   start tracking a process
    job COMPANY [--stage S] [--next N] [--on D|none] [--note N]   it moved: new stage, next step and date
                                (no options: you checked in, so it isn't stale)
    offer COMPANY               an offer came
    closed COMPANY [--note WHY] the process ended
    money [--month YYYY-MM]     the month: in, out, net, each category against its budget (this Mac only)
    import FILE                 read a bank CSV export (Millennium BCP / ActivoBank); lines already in are skipped
    sort                        what's waiting to be sorted, grouped by payee
    sort PAYEE --as CATEGORY    sort everything from that payee, now and in every future import
    spent AMOUNT CATEGORY [--note N] [--day D]   money out by hand (cash, MB WAY to a friend)
    earned AMOUNT CATEGORY [--note N] [--day D]  money in by hand
    budget CATEGORY AMOUNT|none set a category's monthly limit (or add the category: --new [--kind in|out|move])
    bills                       recurring payments Hearth has spotted: bills and subscriptions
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
from .money import cents, euros, payee
from .status import events_between, order_status, sorted_orders, sorted_waits, wait_status  # noqa: F401 (re-exported)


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

    def jobs(self) -> dict:
        return self.call("GET", "/api/jobs")

    def find_job(self, name: str, open_only: bool = True) -> dict:
        rows = [j for j in self.jobs()["jobs"] if not open_only or j["state"] != "closed"]
        return find(rows, name, "label", "job")

    def apply(self, company: str, role: str, stage: str, next: str, on: str | None, day: str | None) -> dict:
        return self.call("POST", "/api/jobs", {"company": company, "role": role, "stage": stage, "next": next,
                                               "next_day": on, "applied": day or self.today.isoformat()})

    def move_job(self, name: str, fields: dict) -> dict:
        j = self.find_job(name)
        return self.call("PATCH", f"/api/jobs/{j['id']}", fields)

    def review(self) -> dict:
        return self.call("GET", "/api/review")

    def money(self, month: str | None = None) -> dict:
        return self.call("GET", "/api/money" + (f"?month={month}" if month else ""))

    def import_csv(self, raw: bytes) -> dict:
        try:
            res = self.http.post("/api/money/import", content=raw, headers={"content-type": "text/csv"})
        except httpx.ConnectError:
            raise Oops(f"Hearth isn't answering at {self.http.base_url}. Is it running?") from None
        if res.status_code >= 400:
            raise Oops(f"Hearth couldn't read that file: {res.json().get('detail', res.text[:200])}")
        return res.json()

    def cat(self, name: str) -> dict:
        return find(self.money()["cats"], name, "name", "category")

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


def show_jobs(st: dict, everything: bool) -> list[str]:
    rows = [j for j in st["jobs"] if everything or j["state"] != "closed"]
    lines = []
    for j in rows:
        nxt = f" → {j['next']}" if j["next"] else ""
        when = f" ({j['next_day']})" if j["next_day"] and j["status"]["state"] not in ("ok",) else ""
        lines.append(f"  {j['status']['label']:<20} {j['label']}: {j['stage']}{nxt}{when}")
    lines = lines or ["  none"]
    return lines + ["", f"Applied this week: {st['applied_this_week']}"]


def short_day(iso: str) -> str:
    d = date.fromisoformat(iso[:10])
    return d.strftime("%a %d %b")


def show_review(r: dict) -> list[str]:
    def section(title: str, rows: list[str], empty: str) -> list[str]:
        return ["", title, *(rows or [f"  {empty}"])]

    monday = date.fromisoformat(r["week_start"])
    n = r["needs"]
    j = r["jobs"]
    lines = [f"Week of {monday.day} {monday.strftime('%B')}: "
             + (f"{n} thing{'s' if n != 1 else ''} need{'s' if n == 1 else ''} a look" if n else "nothing needs a look")]
    lines += section("Chase", [f"  {c['label']:<16} {c['who']}: {c['text']} · {c['days']}d" for c in r["chase"]], "nothing overdue")
    lines += section("Standing orders behind", [f"  {o['label']:<14} {o['name']} · every {o['every']}d" for o in r["orders"]], "all on time")
    lines += section("Jobs", [
        *([f"  Applied this week ({len(j['applied'])}): " + ", ".join(j["applied"])] if j["applied"] else ["  No applications this week"]),
        *[f"  Moved: {m['label']}, now {m['stage']}" for m in j["moved"]],
        *([f"  Closed: {', '.join(j['closed'])}"] if j["closed"] else []),
        *[f"  Update: {u['label']} ({u['stage']}) · {u['status']}" for u in j["update"]],
        *[f"  Next: {short_day(a['day'])}  {a['label']}: {a['next'] or 'next step'}" for a in j["ahead"]],
    ], "")
    lines += section("Launch goals", [f"  {g['name']}: {g['label']}" + ("" if g["week"] else " · nothing logged this week")
                                      for g in r["goals"]], "all on pace")
    lines += section("Gates", [f"  {'Overdue' if g['late'] else 'By'} {g['due']}  {g['name']}" for g in r["gates"]], "none due in 30 days")
    mo = r.get("money")
    if mo:
        lines += section("Money", [
            f"  This month so far: in {euros(mo['in'])}, out {euros(mo['out'])}, net {euros(mo['net'], True)}",
            *[f"  Over: {c['name']} · {c['label']}" for c in mo["over"]],
            *[f"  Fast: {c['name']} · {c['label']}" for c in mo["ahead"]],
            *([f"  {mo['unsorted']} to sort"] if mo["unsorted"] else []),
            *([f"  Import the bank export (last: {mo['last_import'] or 'never'})"] if mo["import_due"] else []),
        ], "")
    if r["care"]:
        lines += section("Check-ups and vaccines", [f"  {c['label']:<14} {c['child']}: {c['name']}" for c in r["care"]], "")
    lines += section("The week ahead", [
        f"  {short_day(e['start'])}{'' if e['allDay'] else ' ' + e['start'][11:16]}  {e['title']}" for e in r["ahead"]],
        "nothing on the calendar")
    return lines


def show_money(m: dict) -> list[str]:
    first = date.fromisoformat(m["month"] + "-01")
    lines = [f"{first.strftime('%B %Y')}: in {euros(m['in'])}, out {euros(m['out'])}, net {euros(m['net'], True)}"]
    if m["budget"]:
        lines.append(f"Budget: {euros(m['budget_spent'])} of {euros(m['budget'])} spent, "
                     f"{round(m['share'] * 100)}% of the month gone")
    for kind, title in (("out", "Spending"), ("in", "Coming in")):
        rows = [c for c in m["cats"] if c["kind"] == kind and (c["total"] or c["limit_cents"])]
        lines += ["", title]
        for c in rows:
            limit = f" of {euros(c['limit_cents'])}" if c["limit_cents"] else ""
            note = f" · {c['pace']['label']}" if c["pace"]["label"] else ""
            flag = "!" if c["pace"]["state"] == "over" else "~" if c["pace"]["state"] == "ahead" else " "
            lines.append(f" {flag}{c['name']:<16} {euros(c['total'])}{limit}{note}")
        if not rows:
            lines.append("  nothing yet")
    if m["unsorted"]:
        lines += ["", f"To sort ({len(m['unsorted'])}): run `sort`"]
    if m["biggest"]:
        lines += ["", "Biggest", *[f"  {short_day(t['day'])}  {euros(t['amount_cents']):>10}  {t['text']}" for t in m["biggest"]]]
    lines += ["", f"Last bank import: {m['last_import'] or 'never'}"]
    return lines


def show_unsorted(m: dict, everything: list[dict]) -> list[str]:
    groups: dict[str, list[dict]] = {}
    for t in everything:
        if t["cat"] is None:
            groups.setdefault(payee(t["text"]), []).append(t)
    if not groups:
        return ["Everything is sorted."]
    lines = [f"{sum(len(g) for g in groups.values())} to sort. `sort PAYEE --as CATEGORY` sorts each group for good:", ""]
    for key, rows in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        total = sum(t["amount_cents"] for t in rows)
        lines.append(f"  {key:<28} {len(rows):>3}×  {euros(total):>11}   e.g. {rows[0]['text']}")
    names = ", ".join(c["name"] for c in m["cats"])
    return lines + ["", f"Categories: {names}"]


def show_bills(rows: list[dict]) -> list[str]:
    live = [r for r in rows if not r["stopped"]]
    if not live:
        return ["No recurring payments spotted yet (they show once a payee appears in two months)."]
    total = sum(r["amount_cents"] * 30 / r["every"] for r in live if r["every"])
    lines = [f"About {euros(round(-total))} a month in recurring payments:", ""]
    for r in live:
        lines.append(f"  next {short_day(r['next'])}  {euros(r['amount_cents']):>10}  every ~{r['every']}d  "
                     f"{r['payee']}" + (f" ({r['cat']})" if r["cat"] else ""))
    stopped = [r for r in rows if r["stopped"]]
    if stopped:
        lines += ["", "Seem to have stopped: " + ", ".join(r["payee"] for r in stopped)]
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
    if args.cmd == "review":
        r = h.review()
        return json.dumps(r, indent=2) if args.json else "\n".join(show_review(r))
    if args.cmd == "jobs":
        st = h.jobs()
        return json.dumps(st, indent=2) if args.json else "\n".join(show_jobs(st, args.all))
    if args.cmd == "apply":
        j = h.apply(" ".join(args.company), args.role or "", args.stage, args.next or "", args.on, args.day)
        return f"Tracking {j['company']}: {j['stage']}" + (f", next {j['next']}" if j["next"] else "") + \
            (f" on {j['next_day']}" if j["next_day"] else "")
    if args.cmd == "job":
        fields = {k: v for k, v in (("stage", args.stage), ("next", args.next), ("note", args.note)) if v is not None}
        if args.on is not None:
            fields["next_day"] = None if args.on.lower() == "none" else args.on
        j = h.move_job(" ".join(args.company), fields)
        if not fields:
            return f"Checked in: {j['company']}"
        return f"{j['company']}: {j['stage']}" + (f", next {j['next']}" if j["next"] else "") + \
            (f" on {j['next_day']}" if j["next_day"] else "")
    if args.cmd == "offer":
        j = h.move_job(" ".join(args.company), {"state": "offer", "stage": "Offer"})
        return f"Offer from {j['company']}!"
    if args.cmd == "closed":
        fields = {"state": "closed", **({"note": args.note} if args.note else {})}
        j = h.move_job(" ".join(args.company), fields)
        return f"Closed: {j['company']}"
    if args.cmd == "money":
        m = h.money(args.month)
        return json.dumps(m, indent=2) if args.json else "\n".join(show_money(m))
    if args.cmd == "import":
        path = os.path.expanduser(args.file)
        try:
            with open(path, "rb") as f:
                raw = f.read()
        except OSError as e:
            raise Oops(f"Can't read {path}: {e.strerror}") from None
        r = h.import_csv(raw)
        span = f" ({r['from']} to {r['to']})" if r["from"] else ""
        return (f"Read {r['read']} lines{span}: added {r['added']}, skipped {r['skipped']} already in"
                + (f", {r['unsorted']} to sort" if r["unsorted"] else ""))
    if args.cmd == "sort":
        m = h.money()
        if not args.payee:
            every = h.call("GET", "/api/money/unsorted")
            return "\n".join(show_unsorted(m, every))
        if not args.cat:
            raise Oops("Say where it goes: sort PAYEE --as CATEGORY")
        c = find(m["cats"], args.cat, "name", "category")
        before = m["unsorted_all"]
        rule = h.call("POST", "/api/money/rules", {"match": " ".join(args.payee), "cat": c["id"]})
        n = before - h.money()["unsorted_all"]
        return f"{rule['match']} → {c['name']}: sorted {n}, and future imports will be too"
    if args.cmd in ("spent", "earned"):
        try:
            amount = abs(cents(args.amount))
        except ValueError as e:
            raise Oops(str(e)) from None
        c = h.cat(" ".join(args.cat))
        sign = -1 if args.cmd == "spent" else 1
        t = h.call("POST", "/api/money/tx", {"amount_cents": sign * amount, "text": args.note or c["name"],
                                              "cat": c["id"], "note": args.note or "", "day": args.day})
        return f"{'Spent' if sign < 0 else 'Earned'} {euros(amount)} · {c['name']} ({t['day']})"
    if args.cmd == "budget":
        name = " ".join(args.cat)
        limit = None if args.amount.lower() == "none" else abs(cents(args.amount))
        if args.new:
            c = h.call("POST", "/api/money/cats", {"name": name, "kind": args.kind, "limit_cents": limit})
        else:
            c = h.call("PATCH", f"/api/money/cats/{h.cat(name)['id']}", {"limit_cents": limit})
        return f"{c['name']}: " + (f"{euros(c['limit_cents'])} a month" if c["limit_cents"] else "no limit")
    if args.cmd == "bills":
        rows = h.money()["recurring"]
        return json.dumps(rows, indent=2) if args.json else "\n".join(show_bills(rows))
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
    for name in ("brief", "orders", "supply", "waiting", "launch", "kids", "review"):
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
    jobs = sub.add_parser("jobs")
    jobs.add_argument("--all", action="store_true", help="closed processes too")
    jobs.add_argument("--json", action="store_true")
    apply = sub.add_parser("apply")
    apply.add_argument("company", nargs="+")
    apply.add_argument("--role")
    apply.add_argument("--stage", default="Applied")
    apply.add_argument("--next", help="the next step")
    apply.add_argument("--on", help="YYYY-MM-DD of the next step")
    apply.add_argument("--day", help="YYYY-MM-DD you applied (default today)")
    job = sub.add_parser("job")
    job.add_argument("company", nargs="+")
    job.add_argument("--stage")
    job.add_argument("--next", help="the next step")
    job.add_argument("--on", help="YYYY-MM-DD of the next step, or 'none'")
    job.add_argument("--note")
    sub.add_parser("offer").add_argument("company", nargs="+")
    closed = sub.add_parser("closed")
    closed.add_argument("company", nargs="+")
    closed.add_argument("--note", help="why it ended")
    mo = sub.add_parser("money")
    mo.add_argument("--month", help="YYYY-MM (default this month)")
    mo.add_argument("--json", action="store_true")
    sub.add_parser("import").add_argument("file")
    srt = sub.add_parser("sort")
    srt.add_argument("payee", nargs="*")
    srt.add_argument("--as", dest="cat")
    for name in ("spent", "earned"):
        mv = sub.add_parser(name)
        mv.add_argument("amount")
        mv.add_argument("cat", nargs="+")
        mv.add_argument("--note")
        mv.add_argument("--day", help="YYYY-MM-DD (default today)")
    bud = sub.add_parser("budget")
    bud.add_argument("cat", nargs="+")
    bud.add_argument("amount", help="euros a month, or 'none'")
    bud.add_argument("--new", action="store_true", help="add it as a new category")
    bud.add_argument("--kind", choices=("out", "in", "move"), default="out")
    sub.add_parser("bills").add_argument("--json", action="store_true")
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
