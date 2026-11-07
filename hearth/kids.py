"""The children of the house: growth against the WHO standards, check-ups and vaccines, milestones and firsts.

Growth uses the WHO Child Growth Standards (birth to 5 years) through their LMS values: for a child's
sex and age in days, L, M and S turn a measurement into a z-score and a percentile, and back again
to draw the percentile curves. The care schedule follows Portugal's child health programme (PNSIJ)
for check-ups and the national vaccination plan (PNV) for vaccines. The page and the CLI both read
everything from here, so they never disagree.
"""

import json
import math
from datetime import date, timedelta
from pathlib import Path

from .milestones import ALL, AREAS, CHECKPOINTS, PLAY, words

WHO = json.loads((Path(__file__).parent / "who_growth.json").read_text())["measures"]
LAST_DAY = WHO["weight"]["boy"][-1][0]  # the standards end at 5 years
UNITS = {"weight": "kg", "length": "cm", "head": "cm"}
LINES = {3: -1.881, 15: -1.036, 50: 0.0, 85: 1.036, 97: 1.881}  # percentile curves drawn on the chart
DROP = 1.34    # a fall of about two percentile lines, in z-score
SETTLE = 14    # babies lose weight after birth and regain it by about two weeks: no drop checks before
CHECK = 14     # schedule items more than this many days old when the child was added: ask, don't nag

# (code, kind, months, days, name, detail). Due at that age: months on the calendar, then days.
SCHEDULE = [
    ("hepb-birth", "shot", 0, 0, "Hepatitis B at birth", "VHB, usually in the maternity ward"),
    ("heel-prick", "test", 0, 3, "Heel-prick test", "Teste do pezinho, between day 3 and day 6"),
    ("visit-1w", "visit", 0, 7, "First-week check-up", "At the health centre (USF), in the first week"),
    ("visit-1m", "visit", 1, 0, "1-month check-up", "Weight, length, head and a chat with the nurse and doctor"),
    ("visit-2m", "visit", 2, 0, "2-month check-up", "Usually on the same day as the 2-month vaccines"),
    ("shots-2m", "shot", 2, 0, "2-month vaccines", "Hexavalent (DTPaHibVIPVHB), pneumococcal (Pn13) and MenB"),
    ("visit-4m", "visit", 4, 0, "4-month check-up", "Usually on the same day as the 4-month vaccines"),
    ("shots-4m", "shot", 4, 0, "4-month vaccines", "Hexavalent (DTPaHibVIPVHB), pneumococcal (Pn13) and MenB"),
    ("visit-6m", "visit", 6, 0, "6-month check-up", "A good time to talk about starting solid food"),
    ("shots-6m", "shot", 6, 0, "6-month vaccine", "Hexavalent (DTPaHibVIPVHB), third dose"),
    ("visit-9m", "visit", 9, 0, "9-month check-up", ""),
    ("visit-12m", "visit", 12, 0, "12-month check-up", ""),
    ("shots-12m", "shot", 12, 0, "12-month vaccines", "MMR (VASPR), MenC, pneumococcal (Pn13) and MenB"),
    ("visit-15m", "visit", 15, 0, "15-month check-up", ""),
    ("visit-18m", "visit", 18, 0, "18-month check-up", ""),
    ("shots-18m", "shot", 18, 0, "18-month vaccine", "Pentavalent booster (DTPaHibVIP)"),
    ("visit-2y", "visit", 24, 0, "2-year check-up", ""),
    ("visit-3y", "visit", 36, 0, "3-year check-up", ""),
    ("visit-4y", "visit", 48, 0, "4-year check-up", ""),
    ("visit-5y", "visit", 60, 0, "5-year check-up", "Before starting school"),
    ("shots-5y", "shot", 60, 0, "5-year vaccines", "DTPaVIP booster and MMR (VASPR), second dose"),
]
CODES = {s[0] for s in SCHEDULE}

# ---------- dates and ages ----------

def add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    y, m = d.year + y, m + 1
    last = (date(y + m // 12, m % 12 + 1, 1) - timedelta(days=1)).day
    return date(y, m, min(d.day, last))


def months_old(born: date, on: date) -> int:
    n = (on.year - born.year) * 12 + on.month - born.month
    return n - 1 if add_months(born, n) > on else n


def age_text(born: date, on: date) -> str:
    """'10 days', '6 weeks', '2 months, 1 week', '14 months', '2 years, 3 months'."""
    days = (on - born).days
    if days < 0:
        return "not born yet"
    if days < 14:
        return f"{days} day{'s' * (days != 1)}"
    months = months_old(born, on)
    if months < 2:
        return f"{days // 7} weeks"
    if months < 24:
        weeks = (on - add_months(born, months)).days // 7 if months < 6 else 0
        return f"{months} months" + (f", {weeks} week{'s' * (weeks != 1)}" if weeks else "")
    years, rest = divmod(months, 12)
    return f"{years} years" + (f", {rest} month{'s' * (rest != 1)}" if rest else "")


def ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


# ---------- WHO growth standards ----------

def lms(measure: str, sex: str, day: float) -> tuple[float, float, float]:
    rows = WHO[measure][sex]
    day = min(max(day, 0), rows[-1][0])
    lo, hi = 0, len(rows) - 1
    while hi - lo > 1:  # the two rows either side of this age
        mid = (lo + hi) // 2
        if rows[mid][0] <= day:
            lo = mid
        else:
            hi = mid
    a, b = rows[lo], rows[hi]
    t = 0.0 if b[0] == a[0] else (day - a[0]) / (b[0] - a[0])
    return tuple(a[i] + (b[i] - a[i]) * t for i in (1, 2, 3))


def at_z(l: float, m: float, s: float, z: float) -> float:
    return m * math.exp(s * z) if l == 0 else m * (1 + l * s * z) ** (1 / l)


def zscore(measure: str, sex: str, day: float, value: float) -> float:
    """WHO's method, including its restricted extension beyond ±3 SD for skewed measures like weight."""
    l, m, s = lms(measure, sex, day)
    z = math.log(value / m) / s if l == 0 else ((value / m) ** l - 1) / (l * s)
    if abs(z) <= 3 or l == 1:
        return z
    sd3, sd2 = at_z(l, m, s, 3 if z > 0 else -3), at_z(l, m, s, 2 if z > 0 else -2)
    step = abs(sd3 - sd2)
    return 3 + (value - sd3) / step if z > 0 else -3 + (value - sd3) / step


def percentile(z: float) -> float:
    return 50 * (1 + math.erf(z / math.sqrt(2)))


def pct_label(z: float) -> str:
    p = percentile(z)
    if p < 1:
        return "below the 1st percentile"
    if p > 99:
        return "above the 99th percentile"
    return f"{ordinal(round(p))} percentile"


def curves(measure: str, sex: str, last_day: int) -> dict:
    """The percentile curves from birth to last_day, about 80 points each, for the chart."""
    step = max(1, last_day // 80)
    days = list(range(0, last_day, step)) + [last_day]
    out = {}
    for p, z in LINES.items():
        out[str(p)] = [[d, round(at_z(*lms(measure, sex, d), z), 3)] for d in days]
    return out


def chart_end(age_days: int) -> int:
    """How far the chart reaches: at least six months, and a little past today."""
    return min(LAST_DAY, max(183, int(age_days * 1.25) + 30))


# ---------- growth points and notes ----------

def points(kid: dict, rows: list[dict]) -> dict[str, list[dict]]:
    born = date.fromisoformat(kid["born"])
    out: dict[str, list[dict]] = {m: [] for m in UNITS}
    for r in sorted(rows, key=lambda r: (r["day"], r["at"])):
        day = (date.fromisoformat(r["day"]) - born).days
        for m in UNITS:
            if r[m] is None or day < 0 or day > LAST_DAY:
                continue
            z = zscore(m, kid["sex"], day, r[m])
            out[m].append({"id": r["id"], "day": r["day"], "age": day, "value": r[m], "z": round(z, 3),
                           "pct": round(percentile(z), 1), "label": pct_label(z), "note": r["note"]})
    return out


def notes(measure: str, pts: list[dict]) -> list[str]:
    """Gentle flags worth raising at the next check-up. One measurement is never the whole story."""
    if not pts:
        return []
    last, out = pts[-1], []
    name = {"weight": "Weight", "length": "Length", "head": "Head size"}[measure]
    if last["pct"] < 3 or last["pct"] > 97:
        out.append(f"{name} is {last['label'].replace(' percentile', '')}, outside the usual range. Worth asking about at the next check-up.")
    earlier = [p for p in pts[:-1] if p["age"] >= SETTLE and last["age"] - p["age"] >= 28]
    if last["age"] >= SETTLE and earlier and earlier[-1]["z"] - last["z"] >= DROP:
        out.append(f"{name} has dropped about two percentile lines since {earlier[-1]['day']}. Worth mentioning at the next check-up.")
    return out


# ---------- care: check-ups and vaccines ----------

def care_status(due: date, done: dict | None, today: date, added: date) -> dict:
    if done:
        return {"state": "done", "label": f"Done {done['day']}" if done["day"] else "Done"}
    days = (due - today).days
    if days > 14:
        return {"state": "later", "label": f"Around {due.day} {due.strftime('%b')}"}
    if days > 0:
        return {"state": "soon", "label": "Tomorrow" if days == 1 else f"In {days} days"}
    if days >= -30:
        return {"state": "due", "label": "Due now"}
    if (added - due).days > CHECK:
        return {"state": "check", "label": "Done? Tick it"}
    return {"state": "over", "label": "Late: book it"}


def care(kid: dict, rows: list[dict], today: date) -> list[dict]:
    born = date.fromisoformat(kid["born"])
    added = min(today, date.fromtimestamp(kid["at"] / 1000))
    done = {r["code"]: r for r in rows if r["code"]}
    out = []
    for code, kind, months, days, name, detail in SCHEDULE:
        due = add_months(born, months) + timedelta(days=days)
        row = done.get(code)
        out.append({"code": code, "kind": kind, "name": name, "detail": detail, "due": due.isoformat(),
                    "id": row and row["id"], "day": row and row["day"], **care_status(due, row, today, added)})
    for r in rows:  # extras: a flu jab, the RSV antibody, a hearing test
        if not r["code"]:
            out.append({"code": None, "kind": "extra", "name": r["name"], "detail": "", "due": r["day"] or "",
                        "id": r["id"], "day": r["day"], "state": "done", "label": f"Done {r['day']}" if r["day"] else "Done"})
    return sorted(out, key=lambda c: c["due"])


# ---------- milestones, firsts and check-up prep ----------

def checkpoint_label(months: int) -> str:
    return f"{months // 12} years" if months >= 24 and months % 12 == 0 else f"{months} months"


def milestones(kid: dict, firsts: list[dict], today: date) -> dict:
    """The checklists by age, each milestone with the day it was first seen, and play ideas towards each."""
    born = date.fromisoformat(kid["born"])
    months = months_old(born, today)
    seen = {f["code"]: f for f in firsts if f.get("code")}
    out = []
    for c in CHECKPOINTS:
        items = []
        for m in (m for m in ALL if m["months"] == c):
            f = seen.get(m["code"])
            items.append({"code": m["code"], "area": m["area"], "text": words(m["text"], kid["sex"]),
                          "seen": f and {"id": f["id"], "day": f["day"], "age": (date.fromisoformat(f["day"]) - born).days}})
        out.append({"months": c, "label": checkpoint_label(c), "reached": c <= months, "items": items,
                    "seen": sum(1 for i in items if i["seen"]), "total": len(items),
                    "play": [words(t, kid["sex"]) for t in PLAY[c]]})
    focus = next((c for c in CHECKPOINTS if c >= months), CHECKPOINTS[-1])
    return {"focus": focus, "areas": AREAS, "checkpoints": out}


def prep(kid: dict, care_list: list[dict], firsts: list[dict], questions: list[dict], growth: dict,
         marks: dict, today: date) -> dict | None:
    """What to bring to the next check-up: what's new since the last one, milestones not seen yet
    whose age has come, the latest growth, and the household's own questions."""
    visits = [c for c in care_list if c["kind"] == "visit"]
    after = max((c["due"] for c in visits if c["state"] == "done"), default="")  # a missed early visit isn't "next"
    nxt = next((c for c in visits if c["state"] in ("over", "due", "soon", "later") and c["due"] > after), None)
    if not nxt:
        return None
    since = max((c["day"] for c in visits if c["state"] == "done" and c["day"]), default=kid["born"])
    names = {"weight": "Weight", "length": "Length", "head": "Head"}
    return {"visit": nxt["name"], "code": nxt["code"], "state": nxt["state"], "label": nxt["label"], "due": nxt["due"],
            "since": since,
            "seen": [f for f in sorted(firsts, key=lambda f: f["day"]) if f["day"] >= since],
            "not_seen": [{"code": i["code"], "text": i["text"], "months": c["months"]}
                         for c in marks["checkpoints"] if c["reached"] for i in c["items"] if not i["seen"]],
            "growth": [f"{names[m]} {g['latest']['value']:g} {g['unit']}, {g['latest']['label']} ({g['latest']['day']})"
                       for m, g in growth.items() if g["latest"]],
            "questions": [q for q in questions if not q["asked"]]}


# ---------- everything for one child ----------

def snapshot(kid: dict, growth_rows: list[dict], care_rows: list[dict], firsts: list[dict], questions: list[dict],
             today: date) -> dict:
    born = date.fromisoformat(kid["born"])
    age = (today - born).days
    pts = points(kid, growth_rows)
    end = chart_end(max(age, max((p["age"] for ps in pts.values() for p in ps), default=0)))
    growth = {}
    for m, ps in pts.items():
        growth[m] = {"unit": UNITS[m], "points": ps, "latest": ps[-1] if ps else None, "notes": notes(m, ps),
                     "curves": curves(m, kid["sex"], end)}
    care_list = care(kid, care_rows, today)
    firsts = [{**f, "age": (date.fromisoformat(f["day"]) - born).days, "age_text": age_text(born, date.fromisoformat(f["day"]))}
              for f in sorted(firsts, key=lambda f: (f["day"], f["at"]), reverse=True)]
    marks = milestones(kid, firsts, today)
    return {**kid, "age": age, "age_text": age_text(born, today), "months": months_old(born, today) if age >= 0 else 0,
            "chart_end": end, "growth": growth, "measurements": sorted(growth_rows, key=lambda r: (r["day"], r["at"]), reverse=True),
            "care": care_list, "firsts": firsts, "milestones": marks,
            "prep": prep(kid, care_list, firsts, questions, growth, marks, today),
            "questions": sorted(questions, key=lambda q: (q["asked"] is not None, q["at"]))}
