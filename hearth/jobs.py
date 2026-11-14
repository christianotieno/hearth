"""Jobs: the hiring processes in flight, each with where it stands and its next step (personal, /control only).

The page, the CLI and the weekly review all read the status from here.
"""

from datetime import date, timedelta

STALE = 14  # days without a move, and no date ahead, before a process needs a look
ORDER = {"offer": 0, "over": 1, "due": 2, "soon": 3, "stale": 4, "ok": 5, "closed": 6}


def short(day: date) -> str:
    return f"{day.day} {day.strftime('%b')}"


def job_status(job: dict, today: date) -> dict:
    if job["state"] == "closed":
        return {"state": "closed", "label": "Closed"}
    if job["state"] == "offer":
        return {"state": "offer", "label": "Offer"}
    if job["next_day"]:
        day = date.fromisoformat(job["next_day"])
        left = (day - today).days
        if left < 0:
            return {"state": "over", "label": f"Was {short(day)}: update it"}
        if left == 0:
            return {"state": "due", "label": "Today"}
        if left == 1:
            return {"state": "due", "label": "Tomorrow"}
        return {"state": "soon" if left <= 7 else "ok", "label": f"In {left} days" if left <= 7 else short(day)}
    quiet = (today - date.fromisoformat(job["touched"])).days
    if quiet >= STALE:
        return {"state": "stale", "label": f"Quiet {quiet} days"}
    return {"state": "ok", "label": "Waiting"}


def label(job: dict) -> str:
    return f"{job['company']} ({job['role']})" if job["role"] else job["company"]


def week_start(today: date) -> date:
    return today - timedelta(days=today.weekday())


def snapshot(store, today: date) -> dict:
    rows = [{**j, "label": label(j), "status": job_status(j, today)} for j in store.jobs()]
    rows.sort(key=lambda j: (ORDER[j["status"]["state"]], j["next_day"] or "9999", j["at"]))
    monday = week_start(today).isoformat()
    return {"today": today.isoformat(), "jobs": rows,
            "applied_this_week": sum(1 for j in rows if j["applied"] >= monday)}
