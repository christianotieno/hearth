"""Finds coordinates for calendar event locations with OpenStreetMap's Nominatim, cached in SQLite.

Only the location text leaves the house (never titles or times), each address is looked up once,
and requests stay at one per second as Nominatim's usage policy asks.
"""

import asyncio
import re
import time

import httpx

from .db import Store

NOMINATIM = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "Hearth/0.1 (household dashboard; self-hosted)"
RETRY_MISS_SECONDS = 7 * 86400  # addresses that found nothing are tried again a week later
URL_RE = re.compile(r"^\w+://")


def place_key(where: str) -> str:
    return " ".join(where.split()).lower()


def queries(where: str) -> list[str]:
    """The full text first, then without the leading part, which is often a venue name Nominatim doesn't know."""
    text = " ".join(where.split())
    parts = [p.strip() for p in text.split(",") if p.strip()]
    out = [text]
    if len(parts) > 2:
        out.append(", ".join(parts[1:]))
    return out


class Geocoder:
    def __init__(self, store: Store, home: tuple[float, float], transport: httpx.AsyncBaseTransport | None = None):
        self.store = store
        self.home = home
        self.transport = transport
        self._lock = asyncio.Lock()
        self._last = 0.0

    async def _search(self, client: httpx.AsyncClient, q: str) -> dict | None:
        wait = 1.0 - (time.monotonic() - self._last)
        if wait > 0:
            await asyncio.sleep(wait)
        lat, lon = self.home
        # Prefer matches near home without excluding the rest of the world.
        params = {"q": q, "format": "jsonv2", "limit": 1, "bounded": 0,
                  "viewbox": f"{lon - .5},{lat + .5},{lon + .5},{lat - .5}"}
        try:
            res = await client.get(NOMINATIM, params=params, timeout=10)
            res.raise_for_status()
            hits = res.json()
        finally:
            self._last = time.monotonic()
        if not hits:
            return None
        return {"lat": float(hits[0]["lat"]), "lon": float(hits[0]["lon"])}

    async def lookup(self, wheres: list[str], budget: int = 4) -> dict:
        """Coordinates for each location, or None if not found. Looks up at most `budget` new ones per call."""
        found: dict[str, dict | None] = {}
        todo: list[str] = []
        now = time.time()
        for where in dict.fromkeys(w for w in wheres if w.strip() and not URL_RE.match(w.strip())):
            row = self.store.get_place(place_key(where))
            if row and (row["lat"] is not None or now - row["at"] < RETRY_MISS_SECONDS):
                found[where] = {"lat": row["lat"], "lon": row["lon"]} if row["lat"] is not None else None
            else:
                todo.append(where)

        async with self._lock:
            headers = {"User-Agent": USER_AGENT, "Accept-Language": "pt,en"}
            async with httpx.AsyncClient(headers=headers, transport=self.transport) as client:
                for where in todo[:budget]:
                    hit = None
                    try:
                        for q in queries(where):
                            hit = await self._search(client, q)
                            if hit:
                                break
                    except Exception:  # offline or rate-limited: leave it for the next call
                        continue
                    self.store.put_place(place_key(where), hit)
                    found[where] = hit

        return {"home": {"lat": self.home[0], "lon": self.home[1]}, "places": found,
                "pending": len([w for w in todo if w not in found])}
