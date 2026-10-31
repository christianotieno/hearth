"""Travel times and turn-by-turn directions from home, from a Valhalla route planner running on this Mac.

Valhalla runs in the media server's Docker stack (~/server, port 8002) with OpenStreetMap roads for
Portugal, so trips never leave the house.
"""

import math
import time
from datetime import datetime, timedelta

import httpx

COSTING = {"drive": "auto", "walk": "pedestrian"}
WALK_UP_TO_KM = 2.0     # Hearth walks shorter trips and drives longer ones unless told otherwise
BUFFER = {"drive": timedelta(minutes=10), "walk": timedelta(minutes=5)}  # parking, finding the door
CACHE_SECONDS = 6 * 3600


def straight_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    (lat1, lon1), (lat2, lon2) = (map(math.radians, p) for p in (a, b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def pick_mode(home: tuple[float, float], dest: tuple[float, float], chosen: str | None) -> str:
    if chosen in COSTING:
        return chosen
    return "walk" if straight_km(home, dest) <= WALK_UP_TO_KM else "drive"


def decode_polyline6(encoded: str) -> list[list[float]]:
    """Valhalla's shape format: Google's polyline encoding with six decimal places. Returns [lon, lat] pairs."""
    coords, index, lat, lon = [], 0, 0, 0
    while index < len(encoded):
        for axis in (0, 1):
            shift = result = 0
            while True:
                b = ord(encoded[index]) - 63
                index += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            delta = ~(result >> 1) if result & 1 else result >> 1
            if axis == 0:
                lat += delta
            else:
                lon += delta
        coords.append([lon / 1e6, lat / 1e6])
    return coords


def leave_by(start: datetime, seconds: float, mode: str) -> datetime:
    """Round down to the minute, so 'leave 08:37' never means 08:37:40."""
    return (start - timedelta(seconds=seconds) - BUFFER[mode]).replace(second=0, microsecond=0)


class Router:
    def __init__(self, url: str, home: tuple[float, float], transport: httpx.AsyncBaseTransport | None = None):
        self.url = url.rstrip("/")
        self.home = home
        self.transport = transport
        self._cache: dict[tuple, tuple[float, dict]] = {}

    async def route(self, dest: tuple[float, float], mode: str) -> dict | None:
        """The trip from home, with steps and the path for the map. None if Valhalla is down or finds no way."""
        body = {
            "locations": [{"lat": self.home[0], "lon": self.home[1]}, {"lat": dest[0], "lon": dest[1]}],
            "costing": COSTING[mode],
            "directions_options": {"units": "kilometers", "language": "en-GB"},
        }
        try:
            async with httpx.AsyncClient(transport=self.transport) as client:
                res = await client.post(f"{self.url}/route", json=body, timeout=15)
            if res.status_code != 200:
                return None
            leg = res.json()["trip"]["legs"][0]
        except (httpx.HTTPError, KeyError, IndexError, ValueError):
            return None
        steps = [{"text": m["instruction"], "meters": round(m.get("length", 0) * 1000), "seconds": round(m.get("time", 0)),
                  "type": m.get("type", 0)} for m in leg["maneuvers"]]
        trip = {"mode": mode, "seconds": round(leg["summary"]["time"]), "meters": round(leg["summary"]["length"] * 1000),
                "path": decode_polyline6(leg["shape"]), "steps": steps}
        self._cache[(round(dest[0], 5), round(dest[1], 5), mode)] = (time.time(), trip)
        return trip

    def move_home(self, home: tuple[float, float]) -> None:
        self.home = home
        self._cache.clear()  # every trip started from the old home

    async def summary(self, dest: tuple[float, float], mode: str) -> dict | None:
        hit = self._cache.get((round(dest[0], 5), round(dest[1], 5), mode))
        if hit and time.time() - hit[0] < CACHE_SECONDS:
            trip = hit[1]
        else:
            trip = await self.route(dest, mode)
        return trip and {"mode": mode, "seconds": trip["seconds"], "meters": trip["meters"]}

    async def ready(self) -> bool:
        try:
            async with httpx.AsyncClient(transport=self.transport) as client:
                return (await client.get(f"{self.url}/status", timeout=3)).status_code == 200
        except httpx.HTTPError:
            return False
