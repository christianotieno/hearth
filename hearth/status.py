"""Status rules for standing orders and things we're waiting on, shared by the CLI and the weekly review.

They match the page (rhythmStatus and waitStatus in hearth.js).
"""

from datetime import date, timedelta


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
