"""Reads Google Calendar "secret address in iCal format" feeds and returns the coming week's events."""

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


def _as_local(value, tz: ZoneInfo):
    if isinstance(value, datetime):
        return value.replace(tzinfo=tz) if value.tzinfo is None else value.astimezone(tz)
    return value


def parse_events(ics: bytes | str, label: str, tz: ZoneInfo, now: datetime, days: int = 7) -> list[dict]:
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


class CalendarFeed:
    def __init__(self, calendars: list[Calendar], tz: ZoneInfo):
        self.calendars = calendars
        self.tz = tz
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
            events = sorted((e for evs, _ in results for e in evs), key=lambda e: (e["start"][:10], not e["allDay"], e["start"]))
            errors = [err for _, err in results if err]
            if errors and not events and self._cache:
                # Keep showing the last good week if every feed failed this time.
                return {**{k: v for k, v in self._cache.items() if k != "_t"}, "errors": errors, "stale": True}
            self._cache = {"configured": True, "events": events, "errors": errors,
                           "fetchedAt": now.isoformat(), "_t": time.time()}
            return {k: v for k, v in self._cache.items() if k != "_t"}
