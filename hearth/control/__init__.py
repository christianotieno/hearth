"""The personal control room: GitHub, Advent of Code, Strava, the home network, social accounts and
messages, on a page only this Mac can open.

Each source is fetched on its own schedule and cached; a source that fails keeps showing its last good
answer, marked stale. Follower-type numbers are recorded once a day so the page can show trends.
"""

import asyncio
import time
from datetime import date, timedelta

from ..db import Store
from . import aoc, github, messages, social
from .health import Health
from .network import Network
from .strava import Strava

TTL = {"github": 600, "aoc": 900, "strava": 900, "x": 3600, "instagram": 3600, "gmail": 120, "imessage": 30, "whatsapp": 30}
TRACKED = [("github", "followers"), ("github", "stars"), ("x", "followers"), ("instagram", "followers"),
           ("linkedin", "followers"), ("linkedin", "connections")]


class ControlRoom:
    def __init__(self, settings, store: Store, transport=None):
        self.s = settings
        self.store = store
        self.transport = transport
        self._cache: dict[str, tuple[float, dict]] = {}
        self._locks: dict[str, asyncio.Lock] = {name: asyncio.Lock() for name in TTL}
        self.network = Network(store, transport)
        self.health = Health(store)
        self.phone_urls: list[str] = []  # where the iPhone can send health exports, set by the app
        self.strava = Strava(store, settings.strava_client_id, settings.strava_client_secret, transport)

    def _sources(self) -> dict:
        s, t = self.s, self.transport
        return {
            "github": lambda: github.fetch(s.github_token, t),
            "aoc": lambda: aoc.fetch(s.aoc_session, s.aoc_leaderboard, s.aoc_user, t),
            "strava": self.strava.fetch,
            "x": lambda: social.x(s.x_bearer, s.x_username, t),
            "instagram": lambda: social.instagram(s.instagram_token, s.instagram_id, t),
            "gmail": lambda: asyncio.to_thread(messages.gmail, s.gmail_user, s.gmail_password),
            "imessage": lambda: asyncio.to_thread(messages.imessage),
            "whatsapp": lambda: asyncio.to_thread(messages.whatsapp),
        }

    async def _get(self, name: str, make, refresh: bool) -> dict:
        async with self._locks[name]:
            hit = self._cache.get(name)
            if hit and not refresh and time.time() - hit[0] < TTL[name]:
                return hit[1]
            try:
                data = await make()
            except Exception as exc:  # one broken source shouldn't take down the page
                data = {"status": "error", "error": f"{type(exc).__name__}: {exc}"[:200]}
            if data.get("status") == "error" and hit and hit[1].get("status") == "ok":
                data = {**hit[1], "stale": True, "error": data["error"]}
            self._cache[name] = (time.time(), data)
            return data

    def history(self, days: int = 90) -> dict:
        since = (date.today() - timedelta(days=days)).isoformat()
        return {f"{src}.{key}": self.store.metric_series(src, key, since) for src, key in TRACKED}

    async def snapshot(self, refresh: bool = False) -> dict:
        names = list(TTL)
        results = dict(zip(names, await asyncio.gather(*(self._get(n, make, refresh) for n, make in self._sources().items()))))
        gh, x, ig = results["github"], results["x"], results["instagram"]
        if gh.get("status") == "ok" and not gh.get("stale"):
            self.store.record_metric("github", "followers", gh["followers"])
            self.store.record_metric("github", "stars", gh["stars"])
        for src, d in (("x", x), ("instagram", ig)):
            if d.get("status") == "ok" and not d.get("stale"):
                self.store.record_metric(src, "followers", d["followers"])
        return {
            "github": gh,
            "aoc": results["aoc"],
            "fitness": results["strava"],
            "health": self.health.snapshot(bool(self.s.health_key), self.phone_urls),
            "network": self.network.snapshot((date.today() - timedelta(days=30)).isoformat()),
            "social": {"x": x, "instagram": ig, "linkedin": social.linkedin(self.store.get_pref("linkedin"), results["gmail"])},
            "messages": {"gmail": results["gmail"], "imessage": results["imessage"], "whatsapp": results["whatsapp"]},
            "history": self.history(),
        }

    def forget(self, name: str) -> None:
        """Drop a cached answer, so the next load fetches it fresh (after connecting an account)."""
        self._cache.pop(name, None)

    def set_linkedin(self, followers: int | None, connections: int | None) -> dict:
        manual = {**(self.store.get_pref("linkedin") or {})}
        for key, value in (("followers", followers), ("connections", connections)):
            if value is not None:
                manual[key] = value
                self.store.record_metric("linkedin", key, value)
        manual["at"] = date.today().isoformat()
        self.store.set_pref("linkedin", manual)
        return manual
