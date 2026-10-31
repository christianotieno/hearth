"""Reads Google Calendar "secret address in iCal format" feeds and returns the coming weeks' events."""

import asyncio
import re
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import icalendar
import recurring_ical_events

from .config import Calendar

MEET_RE = re.compile(r"https://(?:meet\.google\.com|[\w.-]*zoom\.us|teams\.microsoft\.com)/[^\s<>\"']+")
CACHE_SECONDS = 300
DAYS_AHEAD = 60  # the page shows the first week in full and the rest under "Later"


def _as_local(value, tz: ZoneInfo):
    if isinstance(value, datetime):
        return value.replace(tzinfo=tz) if value.tzinfo is None else value.astimezone(tz)
    return value


def parse_events(ics: bytes | str, label: str, tz: ZoneInfo, now: datetime, days: int = DAYS_AHEAD) -> list[dict]:
    cal = icalendar.Calendar.from_ical(ics)
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=days + 1)
    events = []
    for ev in recurring_ical_events.of(cal).between(start, end):
        if str(ev.get("STATUS", "")).upper() == "CANCELLED":
            continue
        dt_start = _as_local(ev.get("DTSTART").dt, tz)
        dt_end_prop = ev.get("DTEND")
        if dt_end_prop is not None:
            dt_end = _as_local(dt_end_prop.dt, tz)
        elif isinstance(dt_start, datetime):
            dt_end = dt_start + (ev.get("DURATION").dt if ev.get("DURATION") else timedelta(0))
        else:
            dt_end = dt_start + timedelta(days=1)
        all_day = not isinstance(dt_start, datetime)

        text = " ".join(str(ev.get(k, "")) for k in ("X-GOOGLE-CONFERENCE", "LOCATION", "DESCRIPTION", "URL"))
        join = MEET_RE.search(text)
        location = str(ev.get("LOCATION", "") or "")
        if MEET_RE.search(location) or "google meet" in location.lower():
            location = ""

        events.append({
            "id": f"{ev.get('UID', '')}@{dt_start.isoformat()}",
            "uid": str(ev.get("UID", "")),
            "title": str(ev.get("SUMMARY", "") or "(No title)"),
            "start": dt_start.isoformat(),
            "end": dt_end.isoformat(),
            "allDay": all_day,
            "where": location,
            "join": join.group(0) if join else "",
            "calendar": label,
        })

    def sort_key(e):
        d = e["start"]
        return (d[:10], 0 if e["allDay"] else 1, d)

    return sorted(events, key=sort_key)


# Municipal holidays aren't in Google's national holiday calendars.
LOCAL_HOLIDAYS = {"Porto": [(6, 24, "São João (Porto holiday)")], "Lisbon": [(6, 13, "Santo António (Lisbon holiday)")]}


def local_holidays(place: str, tz: ZoneInfo, now: datetime, days: int = DAYS_AHEAD) -> list[dict]:
    first = now.date()
    out = []
    for month, day, title in LOCAL_HOLIDAYS.get(place, []):
        for year in (first.year, first.year + 1):
            d = datetime(year, month, day, tzinfo=tz).date()
            if first <= d <= first + timedelta(days=days):
                out.append({"id": f"local-{place}-{d.isoformat()}", "uid": f"local-{place}-{month}-{day}", "title": title,
                            "start": d.isoformat(), "end": (d + timedelta(days=1)).isoformat(), "allDay": True,
                            "where": "", "join": "", "calendar": "Portugal"})
    return out


INVITE_RE = re.compile(r"^Invitation:\s*(.*?)\s*@ .*$")


def dedupe(events: list[dict]) -> list[dict]:
    """One row per real event. The same event in several calendars (a Family event you're invited to
    is also in yours, or Christmas in two countries' holiday calendars) shows once with both calendar
    names, and an "Invitation: X @ date" copy made
    from the invitation email is dropped when X itself is there at the same time."""
    out, by_key = [], {}
    for e in events:
        key = ("day", e["title"].strip().lower(), e["start"]) if e["allDay"] else (e["uid"], e["start"])
        if key in by_key:
            first = by_key[key]
            if e["calendar"] not in first["calendar"].split(" · "):
                first["calendar"] += f" · {e['calendar']}"
            first["where"] = first["where"] or e["where"]
            first["join"] = first["join"] or e["join"]
            continue
        by_key[key] = e
        out.append(e)
    titles = {(e["title"].strip(), e["start"]) for e in out}
    return [e for e in out if not ((m := INVITE_RE.match(e["title"])) and (m.group(1).strip(), e["start"]) in titles)]


class CalendarFeed:
    def __init__(self, calendars: list[Calendar], tz: ZoneInfo, place: str = ""):
        self.calendars = calendars
        self.tz = tz
        self.place = place
        self._cache: dict | None = None
        self._lock = asyncio.Lock()

    async def _fetch_one(self, client: httpx.AsyncClient, cal: Calendar, now: datetime) -> tuple[list[dict], str | None]:
        try:
            res = await client.get(cal.url, timeout=15, follow_redirects=True)
            res.raise_for_status()
            return parse_events(res.content, cal.label, self.tz, now), None
        except Exception as exc:  # one broken feed shouldn't hide the others
            return [], f"{cal.label}: {type(exc).__name__}"

    async def events(self, force: bool = False) -> dict:
        if not self.calendars:
            return {"configured": False, "events": [], "errors": [], "fetchedAt": None}
        async with self._lock:
            if not force and self._cache and time.time() - self._cache["_t"] < CACHE_SECONDS:
                return {k: v for k, v in self._cache.items() if k != "_t"}
            now = datetime.now(self.tz)
            async with httpx.AsyncClient() as client:
                results = await asyncio.gather(*(self._fetch_one(client, c, now) for c in self.calendars))
            events = dedupe(sorted([*(e for evs, _ in results for e in evs), *local_holidays(self.place, self.tz, now)], key=lambda e: (e["start"][:10], not e["allDay"], e["start"])))
            errors = [err for _, err in results if err]
            if errors and not events and self._cache:
                # Keep showing the last good week if every feed failed this time.
                return {**{k: v for k, v in self._cache.items() if k != "_t"}, "errors": errors, "stale": True}
            self._cache = {"configured": True, "events": events, "errors": errors,
                           "fetchedAt": now.isoformat(), "_t": time.time()}
            return {k: v for k, v in self._cache.items() if k != "_t"}
