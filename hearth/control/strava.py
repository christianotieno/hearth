"""Strava for the personal control room: this week and the last 12 weeks, year-to-date and all-time
totals, and recent activities with their route shapes. Garmin watches that sync to Strava show up here.

Uses Strava's official API through your own Strava app (client ID and secret in .env). You connect once
from the control room; the tokens are kept in Hearth's database and refreshed before they expire.
"""

import secrets
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx

SITE = "https://www.strava.com"
API = "https://www.strava.com/api/v3"
SCOPE = "read,activity:read_all"
WEEKS = 12

SETUP = ("Make a Strava app at strava.com/settings/api: any name and website, and set Authorization Callback Domain to "
         "localhost. Add its Client ID and Client Secret to .env as HEARTH_STRAVA_CLIENT_ID and HEARTH_STRAVA_CLIENT_SECRET, "
         "restart Hearth, then press Connect Strava here.")


class Strava:
    def __init__(self, store, client_id: str, client_secret: str, transport: httpx.AsyncBaseTransport | None = None):
        self.store = store
        self.client_id = client_id
        self.client_secret = client_secret
        self.transport = transport
        self._states: dict[str, float] = {}  # OAuth state values handed out in the last 10 minutes

    @property
    def configured(self) -> bool:
        return bool(self.client_id and self.client_secret)

    def authorize_url(self, redirect_uri: str) -> str:
        state = secrets.token_urlsafe(16)
        now = time.time()
        self._states = {s: t for s, t in self._states.items() if now - t < 600}
        self._states[state] = now
        return f"{SITE}/oauth/authorize?" + urlencode({"client_id": self.client_id, "redirect_uri": redirect_uri, "response_type": "code",
                                                       "approval_prompt": "auto", "scope": SCOPE, "state": state})

    async def _token(self, params: dict) -> dict:
        async with httpx.AsyncClient(transport=self.transport, timeout=15) as client:
            res = await client.post(f"{SITE}/oauth/token", data={"client_id": self.client_id, "client_secret": self.client_secret, **params})
        res.raise_for_status()
        tok = res.json()
        saved = {"access": tok["access_token"], "refresh": tok["refresh_token"], "expires": tok["expires_at"]}
        if tok.get("athlete"):
            saved["athlete"] = tok["athlete"]["id"]
        old = self.store.get_pref("strava") or {}
        self.store.set_pref("strava", {**old, **saved})
        return saved

    async def finish(self, code: str, state: str, scope: str) -> None:
        """The OAuth callback: check the state, then swap the code for tokens."""
        if self._states.pop(state, None) is None:
            raise ValueError("This sign-in link expired. Press Connect Strava again.")
        if "activity:read" not in scope:
            raise ValueError("Strava needs permission to read your activities. Press Connect Strava again and leave that box ticked.")
        await self._token({"code": code, "grant_type": "authorization_code"})

    def disconnect(self) -> None:
        self.store.set_pref("strava", None)

    async def _access(self) -> str | None:
        tok = self.store.get_pref("strava")
        if not tok:
            return None
        if tok["expires"] - time.time() < 300:  # access tokens last six hours
            tok = await self._token({"refresh_token": tok["refresh"], "grant_type": "refresh_token"})
        return tok["access"]

    async def fetch(self) -> dict:
        if not self.configured:
            return {"status": "setup", "setup": SETUP, "connect": False}
        access = await self._access()
        if not access:
            return {"status": "setup", "setup": "Press Connect Strava and approve Hearth on Strava's page. Hearth only reads.", "connect": True}
        since = datetime.now(timezone.utc) - timedelta(weeks=WEEKS + 1)
        async with httpx.AsyncClient(base_url=API, headers={"Authorization": f"Bearer {access}"}, transport=self.transport, timeout=20) as api:
            me = await api.get("/athlete")
            if me.status_code == 401:
                self.disconnect()
                return {"status": "setup", "setup": "Strava access was removed. Press Connect Strava to connect again.", "connect": True}
            if me.status_code == 429:
                return {"status": "error", "error": "Strava's rate limit is reached. It tries again in 15 minutes."}
            me.raise_for_status()
            athlete = me.json()
            stats = (await api.get(f"/athletes/{athlete['id']}/stats")).json()
            acts, page = [], 1
            while page <= 4:  # up to 400 activities in 13 weeks is plenty
                batch = (await api.get("/athlete/activities", params={"after": int(since.timestamp()), "per_page": 100, "page": page})).json()
                acts += batch
                if len(batch) < 100:
                    break
                page += 1
        acts.sort(key=lambda a: a["start_date"], reverse=True)
        return {"status": "ok", "name": f"{athlete.get('firstname', '')} {athlete.get('lastname', '')}".strip(),
                "url": f"{SITE}/athletes/{athlete['id']}",
                "totals": {kind: {span: _total(stats.get(f"{span}_{kind}_totals")) for span in ("recent", "ytd", "all")}
                           for kind in ("run", "ride", "swim")},
                "weeks": weekly(acts),
                "recent": [{"name": a["name"], "type": a.get("sport_type") or a["type"], "at": a["start_date_local"],
                            "url": f"{SITE}/activities/{a['id']}", "km": a["distance"] / 1000, "secs": a["moving_time"],
                            "climb": a.get("total_elevation_gain") or 0, "hr": a.get("average_heartrate"),
                            "kudos": a.get("kudos_count", 0), "route": (a.get("map") or {}).get("summary_polyline") or ""} for a in acts[:8]]}


def _total(t: dict | None) -> dict:
    t = t or {}
    return {"count": t.get("count", 0), "km": (t.get("distance") or 0) / 1000, "secs": t.get("moving_time", 0), "climb": t.get("elevation_gain", 0)}


def weekly(acts: list[dict], today: datetime | None = None) -> list[dict]:
    """Distance and time per week (Monday to Sunday) for the last 12 weeks, oldest first, split by sport."""
    today = (today or datetime.now()).date()
    monday = today - timedelta(days=today.weekday())
    weeks = [{"start": (monday - timedelta(weeks=i)).isoformat(), "km": 0.0, "secs": 0, "count": 0, "by": {}} for i in range(WEEKS - 1, -1, -1)]
    index = {w["start"]: w for w in weeks}
    for a in acts:
        d = datetime.fromisoformat(a["start_date_local"].replace("Z", "")).date()
        w = index.get((d - timedelta(days=d.weekday())).isoformat())
        if not w:
            continue
        kind = a.get("sport_type") or a["type"]
        w["km"] += a["distance"] / 1000
        w["secs"] += a["moving_time"]
        w["count"] += 1
        w["by"][kind] = w["by"].get(kind, 0) + a["distance"] / 1000
    return weeks
