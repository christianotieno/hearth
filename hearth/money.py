"""Money: what comes in, what goes out, and how the month is doing against the budget (personal, /control only).

Amounts are whole cents, negative for money out. Bank exports come in as CSV (Millennium BCP / ActivoBank lay-out,
read loosely so a column shuffle doesn't break it) and sort themselves by rules learnt from what you've sorted before.
"""

import calendar
import csv
import io
import re
import statistics
import unicodedata
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

AHEAD = 0.10        # a category is ahead of pace when its share of the limit runs this far past the month's share
RECUR_SPREAD = 0.15  # payments to one payee count as the same bill when they stay within this of their median


class BadFile(ValueError):
    pass


# ---------- Reading amounts and bank files ----------

def cents(text: str) -> int:
    """'1.234,56' / '-12,50 €' / '12.5' / '2400' → cents. Portuguese style first: a lone dot before 3 digits is thousands."""
    s = re.sub(r"[€\s ]|EUR", "", str(text)).strip()
    if not s:
        raise ValueError("no amount")
    neg = s.startswith("-") or (s.startswith("(") and s.endswith(")"))
    s = s.strip("-+()")
    if "," in s and "." in s:
        dec = "," if s.rfind(",") > s.rfind(".") else "."
        s = s.replace("." if dec == "," else ",", "").replace(dec, ".")
    elif "," in s:
        s = s.replace(",", ".") if s.count(",") == 1 else s.replace(",", "")
    elif "." in s and (s.count(".") > 1 or len(s) - s.rfind(".") - 1 == 3):
        s = s.replace(".", "")
    try:
        value = int((Decimal(s) * 100).quantize(Decimal(1)))
    except InvalidOperation:
        raise ValueError(f"not an amount: {text!r}") from None
    return -value if neg else value


def euros(c: int, sign: bool = False) -> str:
    s = f"€{abs(c) / 100:,.2f}"
    return ("-" if c < 0 else "+" if sign and c > 0 else "") + s


def _plain(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", s).strip()


def _day(s: str) -> str:
    s = s.strip()
    for pat, order in ((r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", "dmy"), (r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", "ymd")):
        m = re.fullmatch(pat, s)
        if m:
            a, b, c = (int(x) for x in m.groups())
            return (date(c, b, a) if order == "dmy" else date(a, b, c)).isoformat()
    raise ValueError(f"not a date: {s!r}")


def _pick(cols: list[str], *names: str) -> int | None:
    for name in names:  # earlier names win, so 'data lancamento' beats 'data valor'
        for i, c in enumerate(cols):
            if c.startswith(name):
                return i
    return None


def parse_bank(raw: bytes | str) -> list[dict]:
    """A bank CSV export → [{day, amount_cents, text, fp}], oldest first. Skips the preamble above the header row."""
    if isinstance(raw, bytes):
        for enc in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                raw = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
    lines = raw.splitlines()
    for at, line in enumerate(lines):
        delim = max(";,\t", key=line.count)
        cols = [_plain(c) for c in next(csv.reader([line], delimiter=delim))]
        when = _pick(cols, "data lanc", "data mov", "data operac", "data", "date")
        what = _pick(cols, "descri", "movimento", "description", "detalhe")
        amount = _pick(cols, "montante", "valor", "importancia", "amount")
        debit, credit = _pick(cols, "debito", "debit"), _pick(cols, "credito", "credit")
        kind = _pick(cols, "tipo", "type")
        if when is not None and what is not None and (amount is not None or debit is not None):
            break
    else:
        raise BadFile("Couldn't find the header row (Data / Descrição / Montante or Débito / Crédito)")

    out, seen = [], defaultdict(int)
    for row in csv.reader(lines[at + 1:], delimiter=delim):
        if len(row) <= max(i for i in (when, what, amount, debit, credit) if i is not None):
            continue
        try:
            day = _day(row[when])
        except ValueError:
            continue  # totals and footers
        if amount is not None and row[amount].strip():
            c = cents(row[amount])
            if kind is not None and c > 0 and _plain(row[kind]).startswith("d"):
                c = -c  # unsigned amount with a separate Débito/Crédito marker
        else:
            d = row[debit].strip() if debit is not None else ""
            k = row[credit].strip() if credit is not None else ""
            if not d and not k:
                continue
            c = -abs(cents(d)) if d else abs(cents(k))
        text = re.sub(r"\s+", " ", row[what]).strip()
        key = f"{day}|{c}|{text}"
        seen[key] += 1
        out.append({"day": day, "amount_cents": c, "text": text, "fp": f"{key}|{seen[key]}"})
    out.sort(key=lambda r: r["day"])
    return out


# ---------- Sorting ----------

def categorise(text: str, rules: list[dict]) -> str | None:
    up = text.upper()
    hits = [r for r in rules if r["match"] in up]
    return max(hits, key=lambda r: len(r["match"]))["cat"] if hits else None


NOISE = {"COMPRA", "PAGAMENTO", "PAG", "PAG.", "DD", "TRF", "TRF.", "TRANSF", "MB", "WAY", "CARTAO", "DEB", "DEB."}


def payee(text: str) -> str:
    """The stable part of a bank description: the first run of words without card numbers, dates or references.
    It stays a piece of the original text, so it can be used as a rule."""
    run, best = [], []
    for w in text.upper().split():
        if re.search(r"\d", w) or w in NOISE:
            if run:
                best = run if not best else best
                run = []
            continue
        run.append(w)
    best = best or run
    return " ".join(best[:4]) or text.upper().strip()


# ---------- The month at a glance ----------

def month_bounds(month: str) -> tuple[date, date]:
    y, m = (int(x) for x in month.split("-"))
    first = date(y, m, 1)
    return first, first + timedelta(days=calendar.monthrange(y, m)[1])


def shift(month: str, n: int) -> str:
    y, m = (int(x) for x in month.split("-"))
    m += n
    return f"{y + (m - 1) // 12:04d}-{(m - 1) % 12 + 1:02d}"


def gone(month: str, today: date) -> float:
    """How much of the month has passed, 0..1."""
    first, end = month_bounds(month)
    if today >= end:
        return 1.0
    if today < first:
        return 0.0
    return today.day / (end - first).days


def pace(spent: int, limit: int | None, share: float) -> dict:
    if not limit:
        return {"state": "none", "label": ""}
    left = limit - spent
    if spent > limit:
        return {"state": "over", "label": f"{euros(-left)} over"}
    if spent / limit > share + AHEAD:
        return {"state": "ahead", "label": f"{euros(left)} left, spending fast"}
    return {"state": "ok", "label": f"{euros(left)} left"}


def summary(cats: list[dict], txs: list[dict], month: str, today: date) -> dict:
    """txs: the month's rows. Transfers between your own accounts stay out of in/out."""
    kinds = {c["id"]: c["kind"] for c in cats}
    share = gone(month, today)
    real = [t for t in txs if kinds.get(t["cat"]) != "move"]
    by_cat = defaultdict(int)
    for t in txs:
        by_cat[t["cat"]] += t["amount_cents"]
    rows = []
    for c in cats:
        total = by_cat.get(c["id"], 0)
        spent = -total if c["kind"] == "out" else total
        rows.append({**c, "total": spent, "pace": pace(spent, c["limit_cents"], share) if c["kind"] == "out"
                     else {"state": "none", "label": ""}})
    income = sum(t["amount_cents"] for t in real if t["amount_cents"] > 0)
    spending = -sum(t["amount_cents"] for t in real if t["amount_cents"] < 0)
    budget = sum(c["limit_cents"] or 0 for c in cats if c["kind"] == "out")
    budgeted = -sum(by_cat.get(c["id"], 0) for c in cats if c["kind"] == "out" and c["limit_cents"])
    unsorted = [t for t in txs if t["cat"] is None]
    biggest = sorted((t for t in real if t["amount_cents"] < 0), key=lambda t: t["amount_cents"])[:5]
    return {"month": month, "share": round(share, 3), "in": income, "out": spending, "net": income - spending,
            "budget": budget, "budget_spent": budgeted, "unsorted_out": -sum(t["amount_cents"] for t in unsorted if t["amount_cents"] < 0),
            "cats": rows, "unsorted": unsorted, "biggest": biggest}


def recurring(txs: list[dict], cats: list[dict], today: date) -> list[dict]:
    """Payments to the same payee, of about the same amount, in two or more months: bills and subscriptions."""
    names = {c["id"]: c["name"] for c in cats}
    groups = defaultdict(list)
    for t in txs:
        if t["amount_cents"] < 0:
            groups[payee(t["text"])].append(t)
    found = []
    for key, rows in groups.items():
        rows.sort(key=lambda t: t["day"])
        mid = statistics.median(-t["amount_cents"] for t in rows)
        rows = [t for t in rows if abs(-t["amount_cents"] - mid) <= mid * RECUR_SPREAD]
        months = {t["day"][:7] for t in rows}
        if len(months) < 2:
            continue
        days = [date.fromisoformat(t["day"]) for t in rows]
        gaps = [(b - a).days for a, b in zip(days, days[1:]) if (b - a).days > 3]
        gap = statistics.median(gaps) if gaps else 30
        nxt = days[-1] + timedelta(days=round(gap))
        last = rows[-1]
        found.append({"payee": key, "text": last["text"], "amount_cents": last["amount_cents"], "last": last["day"],
                      "every": round(gap), "next": nxt.isoformat(), "times": len(rows),
                      "cat": names.get(last["cat"], ""), "stopped": (today - days[-1]).days > gap * 1.5 + 7})
    found.sort(key=lambda r: (r["stopped"], r["next"]))
    return found


# ---------- What the pages and the review read ----------

STALE_IMPORT = 10  # days since the last bank import before the review nudges


def snapshot(store, month: str | None, today: date) -> dict:
    month = month or today.isoformat()[:7]
    first, end = month_bounds(month)
    cats = store.money_cats()
    txs = store.money_tx(first.isoformat(), end.isoformat())
    back = store.money_tx(shift(month, -6) + "-01", end.isoformat())  # six months back to spot bills
    return {"today": today.isoformat(), **summary(cats, txs, month, today), "tx": txs,
            "recurring": recurring(back, cats, today), "rules": store.money_rules(),
            "last_import": store.last_import(), "unsorted_all": sum(1 for t in store.money_tx() if t["cat"] is None)}


def review(store, today: date) -> dict:
    s = snapshot(store, None, today)
    last = s["last_import"]
    return {"over": [{"name": c["name"], "label": c["pace"]["label"]} for c in s["cats"] if c["pace"]["state"] == "over"],
            "ahead": [{"name": c["name"], "label": c["pace"]["label"]} for c in s["cats"] if c["pace"]["state"] == "ahead"],
            "unsorted": s["unsorted_all"], "in": s["in"], "out": s["out"], "net": s["net"],
            "import_due": last is None or (today - date.fromisoformat(last)).days > STALE_IMPORT, "last_import": last}
