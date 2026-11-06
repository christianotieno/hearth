"""Launch: personal goals with a target and a deadline, measured against a steady pace, and go/no-go gates.

The page and the CLI both read the status from here, so they never disagree about what "behind" means.
"""

import math
from datetime import date, timedelta

BEHIND = 0.9  # under 90% of where a steady pace would be today counts as behind


def amount(n: float) -> str:
    return f"{n:,.0f}" if float(n).is_integer() or abs(n) >= 10 else f"{n:,.1f}"


def goal_status(goal: dict, progress: float, today: date) -> dict:
    target = goal["target"]
    start, due = date.fromisoformat(goal["start"]), date.fromisoformat(goal["due"])
    left = max(0.0, target - progress)
    if progress >= target:
        return {"state": "done", "expected": target, "per_week": 0, "label": "Done"}
    span = max(1, (due - start).days)
    if today < start:  # not begun: the rate it will need across its own window
        rate = target / max(1.0, span / 7)
        rate = math.ceil(rate) if rate >= 1 else round(rate, 1)
        return {"state": "ok", "expected": 0, "per_week": rate,
                "label": f"Starts {start.day} {start.strftime('%b')}: {amount(rate)}/week"}
    elapsed = min(span, max(0, (today - start).days))
    expected = target * elapsed / span
    days_left = (due - today).days
    if days_left < 0:
        return {"state": "over", "expected": target, "per_week": left,
                "label": f"Past due: {amount(left)} {goal['unit']} to go"}
    per_week = left / max(1.0, days_left / 7)
    per_week = math.ceil(per_week) if per_week >= 1 else round(per_week, 1)
    if progress < expected * BEHIND:
        return {"state": "behind", "expected": expected, "per_week": per_week,
                "label": f"Behind: {amount(per_week)}/week to catch up"}
    return {"state": "ok", "expected": expected, "per_week": per_week, "label": f"On pace: {amount(per_week)}/week"}


def gate_status(gate: dict, today: date) -> str:
    if gate["done"]:
        return "done"
    if gate["due"] and date.fromisoformat(gate["due"]) < today:
        return "over"
    return "open"


def week_start(today: date) -> date:
    return today - timedelta(days=today.weekday())


def snapshot(store, today: date) -> dict:
    totals = store.goal_totals(week_start(today).isoformat())
    goals = []
    for g in store.goals():
        t = totals.get(g["id"], {})
        progress = t.get("total") or 0
        goals.append({**g, "progress": progress, "week": t.get("recent") or 0, "last": t.get("last"),
                      "status": goal_status(g, progress, today)})
    gates = [{**g, "state": gate_status(g, today)}
             for g in store.gates()]
    return {"today": today.isoformat(), "goals": goals, "gates": gates}
