"""The Sunday review: what needs a look before the week turns over (personal, /control only).

It gathers what Hearth already knows instead of asking you to re-read everything: chases that slipped,
standing orders behind, job processes that moved or went quiet, launch goals off pace, money over budget or unsorted, and what's ahead.
"""

from datetime import date, timedelta

from . import jobs, launch, money
from .status import events_between, order_status, wait_status

QUIET_WAIT = 30  # days with no chase date before a wait needs a look anyway
GATE_AHEAD = 30  # gates due within this many days show up


def build(store, events: list[dict], kids: list[dict], today: date) -> dict:
    monday = jobs.week_start(today)
    snap = store.snapshot()

    chase = []
    for w in snap["waits"]:
        st = wait_status(w, today)
        days = (today - date.fromisoformat(w["since"])).days
        if st["state"] == "over" or (not w["chase"] and days >= QUIET_WAIT):
            label = st["label"] if w["chase"] else f"no chase date, {days} days"
            chase.append({"who": w["who"], "text": w["text"], "days": days, "label": label})

    orders = []
    for r in snap["rhythms"]:
        st = order_status(r, today)
        if st["state"] in ("over", "new"):
            orders.append({"name": r["name"], "every": r["every"], "label": st["label"]})

    js = jobs.snapshot(store, today)["jobs"]
    week_end = today + timedelta(days=7)
    job_part = {
        "applied": [j["label"] for j in js if j["applied"] >= monday.isoformat()],
        "moved": [{"label": j["label"], "stage": j["stage"]} for j in js if j["state"] != "closed"
                  and j["touched"] >= monday.isoformat() and j["applied"] < monday.isoformat()],
        "closed": [j["label"] for j in js if j["state"] == "closed" and j["touched"] >= monday.isoformat()],
        "update": [{"label": j["label"], "stage": j["stage"], "status": j["status"]["label"]} for j in js
                   if j["status"]["state"] in ("over", "stale")],
        "ahead": [{"label": j["label"], "next": j["next"], "day": j["next_day"]} for j in js
                  if j["state"] == "open" and j["next_day"] and today.isoformat() <= j["next_day"] <= week_end.isoformat()],
    }

    la = launch.snapshot(store, today)
    goals = [{"name": g["name"], "label": g["status"]["label"], "week": g["week"], "unit": g["unit"]}
             for g in la["goals"] if g["status"]["state"] in ("behind", "over")
             or (g["status"]["state"] != "done" and not g["week"] and g["start"] <= today.isoformat())]
    gates = [{"name": g["name"], "due": g["due"], "late": g["state"] == "over"} for g in la["gates"]
             if g["state"] == "over" or (g["state"] == "open" and g["due"]
                                         and g["due"] <= (today + timedelta(days=GATE_AHEAD)).isoformat())]

    care = [{"child": k["name"], "name": c["name"], "label": c["label"]}
            for k in kids for c in k["care"] if c["state"] in ("over", "due", "soon")]

    ahead = [{"title": e["title"], "start": e["start"], "allDay": e["allDay"], "calendar": e.get("calendar", "")}
             for e in events_between(events, today + timedelta(days=1), week_end)]

    cash = money.review(store, today)

    needs = (len(chase) + len(orders) + len(job_part["update"]) + len(goals) + sum(g["late"] for g in gates)
             + len(cash["over"]) + (cash["unsorted"] > 0))
    return {"today": today.isoformat(), "week_start": monday.isoformat(), "needs": needs,
            "chase": chase, "orders": orders, "jobs": job_part, "goals": goals, "gates": gates, "money": cash,
            "care": care, "ahead": ahead}
