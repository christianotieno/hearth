"""The forecast for each event's time and place, from Open-Meteo (free, no key).

Coordinates are rounded to about 1 km before they leave the house, and each spot's hourly forecast
is fetched at most every 30 minutes.
"""

import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

FORECAST = "https://api.open-meteo.com/v1/forecast"
CACHE_SECONDS = 1800
LONGEST = timedelta(hours=6)  # rain chance is the worst hour of the first six of an event
UMBRELLA_AT = 50              # % chance of rain


def kind(code: int) -> str:
    """WMO weather code, grouped as the desktop weather widget groups them."""
    if code == 0:
        return "clear"
    if code <= 2:
        return "partly"
    if code == 3:
        return "cloud"
    if code <= 48:
        return "fog"
    if code <= 67 or 80 <= code <= 82:
        return "rain"
    if code <= 77 or code in (85, 86):
        return "snow"
    return "storm"


class Forecasts:
    def __init__(self, tz: ZoneInfo, transport: httpx.AsyncBaseTransport | None = None):
        self.tz = tz
        self.transport = transport
        self._cache: dict[tuple[float, float], tuple[float, dict]] = {}

    async def _spot(self, client: httpx.AsyncClient, lat: float, lon: float) -> dict | None:
        key = (round(lat, 2), round(lon, 2))
        hit = self._cache.get(key)
        if hit and time.time() - hit[0] < CACHE_SECONDS:
            return hit[1]
        params = {"latitude": key[0], "longitude": key[1], "timezone": self.tz.key, "forecast_days": 9,
                  "hourly": "temperature_2m,precipitation_probability,weather_code,is_day",
                  "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"}
        try:
            res = await client.get(FORECAST, params=params, timeout=10)
            res.raise_for_status()
            data = res.json()
        except (httpx.HTTPError, ValueError):
            return hit and hit[1]  # an old forecast beats none
        self._cache[key] = (time.time(), data)
        return data

    def _timed(self, data: dict, start: datetime, end: datetime) -> dict | None:
        hours = data["hourly"]
        first = start.astimezone(self.tz).strftime("%Y-%m-%dT%H:00")
        last = min(end, start + LONGEST).astimezone(self.tz).strftime("%Y-%m-%dT%H:00")
        idx = [i for i, t in enumerate(hours["time"]) if first <= t <= last]
        if not idx:
            return None
        i = idx[0]
        rain = max((hours["precipitation_probability"][j] or 0) for j in idx)
        return {"kind": kind(hours["weather_code"][i]), "temp": round(hours["temperature_2m"][i]),
                "rain": rain, "day": bool(hours["is_day"][i])}

    def _all_day(self, data: dict, day: date) -> dict | None:
        days = data["daily"]
        if day.isoformat() not in days["time"]:
            return None
        i = days["time"].index(day.isoformat())
        return {"kind": kind(days["weather_code"][i]), "temp": round(days["temperature_2m_max"][i]),
                "low": round(days["temperature_2m_min"][i]), "rain": days["precipitation_probability_max"][i] or 0, "day": True}

    async def for_events(self, events: list[tuple[dict, tuple[float, float]]]) -> dict[str, dict]:
        """Forecast per event id, for (event, (lat, lon)) pairs. Events past the forecast range are left out."""
        out = {}
        async with httpx.AsyncClient(transport=self.transport) as client:
            for e, (lat, lon) in events:
                data = await self._spot(client, lat, lon)
                if not data:
                    continue
                if e["allDay"]:
                    w = self._all_day(data, date.fromisoformat(e["start"][:10]))
                else:
                    w = self._timed(data, datetime.fromisoformat(e["start"]), datetime.fromisoformat(e["end"]))
                if w:
                    out[e["id"]] = {**w, "umbrella": w["rain"] >= UMBRELLA_AT}
        return out
