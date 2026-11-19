"""Hearth server: serves the control-room page, a small JSON API, a live update stream and the local map."""

import asyncio
import json
import secrets as tokens
import subprocess
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse
from urllib.parse import quote
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import jobs, kids, launch, milestones, money, review
from .calendar import CalendarFeed
from .config import Settings, load_settings
from .control import ControlRoom
from .db import Store
from .places import Geocoder, place_key
from .routes import Router, leave_by, pick_mode
from .weather import Forecasts

STATIC = Path(__file__).parent / "static"
DATE = r"^\d{4}-\d{2}-\d{2}$"
COLOR = r"^#[0-9a-fA-F]{6}$"
LOOPBACK = {"127.0.0.1", "::1"}


def phone_urls(port: int) -> list[str]:
    """Addresses an iPhone can reach this Mac at: its local name at home, its Tailscale name away."""
    urls = []
    try:
        name = subprocess.run(["/usr/sbin/scutil", "--get", "LocalHostName"], capture_output=True, text=True, timeout=3).stdout.strip()
        if name:
            urls.append(f"http://{name}.local:{port}/api/health/ingest")
    except (OSError, subprocess.TimeoutExpired):
        pass
    for cli in ("/usr/local/bin/tailscale", "/opt/homebrew/bin/tailscale", "/Applications/Tailscale.app/Contents/MacOS/Tailscale"):
        try:
            dns = json.loads(subprocess.run([cli, "status", "--json"], capture_output=True, text=True, timeout=3).stdout)["Self"]["DNSName"].rstrip(".")
            urls.append(f"http://{dns}:{port}/api/health/ingest")
            break
        except (OSError, subprocess.TimeoutExpired, ValueError, KeyError):
            continue
    return urls


def is_local(request: Request) -> bool:
    return bool(request.client) and request.client.host in LOOPBACK


def local_only(request: Request) -> None:
    """The personal control room answers only to the Mac Hearth runs on. Others get a plain 404."""
    if not is_local(request):
        raise HTTPException(404, "Not Found")
MAPS = ("region", "city")  # region: whole country, low detail; city: street detail around home


class MemberIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    color: str = Field(default="#e2773d", pattern=COLOR)


class MemberPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=40)
    color: str | None = Field(default=None, pattern=COLOR)


class RhythmIn(BaseModel):
    id: str | None = Field(default=None, max_length=40)  # set when restoring after undo
    name: str = Field(min_length=1, max_length=60)
    every: int = Field(ge=1, le=365)
    last: str | None = Field(default=None, pattern=DATE)
    owner: str | None = None
    last_by: str | None = None


class RhythmPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    every: int | None = Field(default=None, ge=1, le=365)
    last: str | None = Field(default=None, pattern=DATE)
    owner: str | None = None
    last_by: str | None = None


class ItemIn(BaseModel):
    text: str = Field(min_length=1, max_length=80)
    by: str | None = None


class ItemPatch(BaseModel):
    text: str | None = Field(default=None, min_length=1, max_length=80)
    done: bool | None = None


class WaitIn(BaseModel):
    id: str | None = Field(default=None, max_length=40)  # set when restoring after undo
    text: str = Field(min_length=1, max_length=100)
    who: str = Field(min_length=1, max_length=60)
    since: str | None = Field(default=None, pattern=DATE)  # default: today
    chase: str | None = Field(default=None, pattern=DATE)
    by: str | None = None
    at: int | None = None


class WaitPatch(BaseModel):
    text: str | None = Field(default=None, min_length=1, max_length=100)
    who: str | None = Field(default=None, min_length=1, max_length=60)
    since: str | None = Field(default=None, pattern=DATE)
    chase: str | None = Field(default=None, pattern=DATE)


class GoalIn(BaseModel):
    id: str | None = Field(default=None, max_length=40)
    name: str = Field(min_length=1, max_length=60)
    unit: str = Field(min_length=1, max_length=20)
    target: float = Field(gt=0, le=10_000_000)
    start: str | None = Field(default=None, pattern=DATE)  # default: today
    due: str = Field(pattern=DATE)


class GoalPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    unit: str | None = Field(default=None, min_length=1, max_length=20)
    target: float | None = Field(default=None, gt=0, le=10_000_000)
    start: str | None = Field(default=None, pattern=DATE)
    due: str | None = Field(default=None, pattern=DATE)


class LogIn(BaseModel):
    amount: float = Field(default=1, ge=-10_000_000, le=10_000_000)
    day: str | None = Field(default=None, pattern=DATE)  # default: today
    note: str = Field(default="", max_length=120)


class GateIn(BaseModel):
    id: str | None = Field(default=None, max_length=40)
    name: str = Field(min_length=1, max_length=80)
    due: str | None = Field(default=None, pattern=DATE)


class GatePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    due: str | None = Field(default=None, pattern=DATE)
    done: str | None = Field(default=None, pattern=DATE)


class CheckIn(BaseModel):
    id: str | None = Field(default=None, max_length=40)  # set when restoring after undo
    uid: str = Field(min_length=1, max_length=300)
    text: str = Field(min_length=1, max_length=80)
    at: int | None = None


class CheckPatch(BaseModel):
    text: str | None = Field(default=None, min_length=1, max_length=80)


class TickIn(BaseModel):
    event: str = Field(min_length=1, max_length=340)
    done: bool
    by: str | None = None


class KidIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    born: str = Field(pattern=DATE)
    sex: Literal["boy", "girl"]


class KidPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=40)
    born: str | None = Field(default=None, pattern=DATE)
    sex: Literal["boy", "girl"] | None = None


class GrowthIn(BaseModel):
    id: str | None = Field(default=None, max_length=40)  # set when restoring after undo
    day: str | None = Field(default=None, pattern=DATE)  # default: today
    weight: float | None = Field(default=None, ge=0.5, le=40)    # kg
    length: float | None = Field(default=None, ge=30, le=130)    # cm
    head: float | None = Field(default=None, ge=20, le=60)       # cm
    note: str = Field(default="", max_length=120)


class CareIn(BaseModel):
    day: str | None = Field(default=None, pattern=DATE)  # left out: today; null: done, date not noted


class ExtraIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    day: str | None = Field(default=None, pattern=DATE)


class FirstIn(BaseModel):
    id: str | None = Field(default=None, max_length=40)
    text: str = Field(default="", max_length=80)  # may be left out for a milestone
    code: str | None = Field(default=None, max_length=80)  # a milestone from the checklists
    day: str | None = Field(default=None, pattern=DATE)


class FirstPatch(BaseModel):
    text: str | None = Field(default=None, min_length=1, max_length=80)
    day: str | None = Field(default=None, pattern=DATE)
    code: str | None = Field(default=None, max_length=80)  # link a first to a milestone on the checklist


class QuestionIn(BaseModel):
    id: str | None = Field(default=None, max_length=40)
    text: str = Field(min_length=1, max_length=200)


class QuestionPatch(BaseModel):
    text: str | None = Field(default=None, min_length=1, max_length=200)
    asked: str | None = Field(default=None, pattern=DATE)  # null: not asked yet


class VenueIn(BaseModel):
    uid: str = Field(min_length=1, max_length=300)
    name: str = Field(min_length=1, max_length=120)
    address: str = Field(default="", max_length=300)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class LinkedInIn(BaseModel):
    followers: int | None = Field(default=None, ge=0, le=100_000_000)
    connections: int | None = Field(default=None, ge=0, le=100_000)


class HomeIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    address: str = Field(default="", max_length=300)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class JobIn(BaseModel):
    id: str | None = Field(default=None, max_length=40)
    company: str = Field(min_length=1, max_length=60)
    role: str = Field(default="", max_length=80)
    stage: str = Field(default="Applied", min_length=1, max_length=60)
    next: str = Field(default="", max_length=100)
    next_day: str | None = Field(default=None, pattern=DATE)
    applied: str | None = Field(default=None, pattern=DATE)  # default: today
    note: str = Field(default="", max_length=200)


class JobPatch(BaseModel):
    company: str | None = Field(default=None, min_length=1, max_length=60)
    role: str | None = Field(default=None, max_length=80)
    stage: str | None = Field(default=None, min_length=1, max_length=60)
    state: Literal["open", "offer", "closed"] | None = None
    next: str | None = Field(default=None, max_length=100)
    next_day: str | None = Field(default=None, pattern=DATE)
    applied: str | None = Field(default=None, pattern=DATE)
    note: str | None = Field(default=None, max_length=200)


MONTH = r"^\d{4}-\d{2}$"


class TxIn(BaseModel):
    amount_cents: int  # negative = money out
    text: str = Field(min_length=1, max_length=120)
    cat: str | None = Field(default=None, max_length=40)
    note: str = Field(default="", max_length=200)
    day: str | None = Field(default=None, pattern=DATE)  # default: today


class TxPatch(BaseModel):
    cat: str | None = Field(default=None, max_length=40)
    note: str | None = Field(default=None, max_length=200)
    day: str | None = Field(default=None, pattern=DATE)
    amount_cents: int | None = None
    text: str | None = Field(default=None, min_length=1, max_length=120)
    learn: bool = False  # also sort every future line from this payee the same way


class CatIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    kind: Literal["out", "in", "move"] = "out"
    limit_cents: int | None = Field(default=None, ge=0)


class CatPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=40)
    kind: Literal["out", "in", "move"] | None = None
    limit_cents: int | None = Field(default=None, ge=0)


class RuleIn(BaseModel):
    match: str = Field(min_length=2, max_length=60)
    cat: str = Field(max_length=40)


class ModeIn(BaseModel):
    uid: str = Field(min_length=1, max_length=300)
    mode: Literal["drive", "walk"] | None = None  # None = Hearth picks by distance


class Hub:
    """Fans out 'something changed' notices to every open page."""

    def __init__(self):
        self.queues: set[asyncio.Queue] = set()

    def publish(self, kind: str) -> None:
        for q in list(self.queues):
            q.put_nowait(kind)


def create_app(settings: Settings | None = None, store: Store | None = None,
               feed: CalendarFeed | None = None, geocoder: Geocoder | None = None,
               router: Router | None = None, forecasts: Forecasts | None = None,
               control: ControlRoom | None = None) -> FastAPI:
    settings = settings or load_settings()
    store = store or Store(settings.db_path)
    feed = feed or CalendarFeed(settings.calendars, settings.tz, settings.place)
    # Home set in Hearth (Set home on the map) wins over HEARTH_HOME, which defaults to central Porto.
    saved = store.get_pref("home")
    here = {"home": (saved["lat"], saved["lon"]) if saved else settings.home}
    geocoder = geocoder or Geocoder(store, here["home"])
    router = router or Router(settings.valhalla, here["home"])
    geocoder.home = here["home"]
    router.move_home(here["home"])
    forecasts = forecasts or Forecasts(settings.tz)
    control = control or ControlRoom(settings, store)
    control.phone_urls = phone_urls(settings.port)
    hub = Hub()

    @asynccontextmanager
    async def lifespan(app):
        sampler = asyncio.create_task(control.network.run_forever())  # router readings every minute
        yield
        sampler.cancel()

    app = FastAPI(title="Hearth", docs_url="/api/docs", redoc_url=None, lifespan=lifespan)

    def changed(result, kind="state"):
        hub.publish(kind)
        return result

    def must(row, what: str):
        if row is None:
            raise HTTPException(404, f"No such {what}")
        return row

    def patch(table: str, row_id: str, body: BaseModel):
        # exclude_unset keeps explicit nulls (e.g. owner -> anyone) but skips fields not sent
        row = store.update(table, row_id, body.model_dump(exclude_unset=True))
        if row is None:
            raise HTTPException(404, f"No such {table[:-1]}")
        return changed(row)

    def remove(table: str, row_id: str):
        if not store.delete(table, row_id):
            raise HTTPException(404, f"No such {table[:-1]}")
        return changed({"ok": True})

    @app.get("/api/state")
    def state(request: Request):
        return {**store.snapshot(), "tz": settings.tz.key, "place": settings.place, "local": is_local(request)}

    @app.post("/api/members", status_code=201)
    def add_member(body: MemberIn):
        return changed(store.add_member(body.name.strip(), body.color))

    @app.patch("/api/members/{row_id}")
    def edit_member(row_id: str, body: MemberPatch):
        return patch("members", row_id, body)

    @app.delete("/api/members/{row_id}")
    def delete_member(row_id: str):
        return remove("members", row_id)

    @app.post("/api/rhythms", status_code=201)
    def add_rhythm(body: RhythmIn):
        return changed(store.add_rhythm(body.name.strip(), body.every, body.last, body.owner, body.last_by, body.id))

    @app.patch("/api/rhythms/{row_id}")
    def edit_rhythm(row_id: str, body: RhythmPatch):
        return patch("rhythms", row_id, body)

    @app.delete("/api/rhythms/{row_id}")
    def delete_rhythm(row_id: str):
        return remove("rhythms", row_id)

    @app.post("/api/items", status_code=201)
    def add_item(body: ItemIn):
        return changed(store.add_item(body.text.strip(), body.by))

    @app.patch("/api/items/{row_id}")
    def edit_item(row_id: str, body: ItemPatch):
        return patch("items", row_id, body)

    @app.delete("/api/items/{row_id}")
    def delete_item(row_id: str):
        return remove("items", row_id)

    @app.post("/api/waits", status_code=201)
    def add_wait(body: WaitIn):
        since = body.since or datetime.now(settings.tz).date().isoformat()
        return changed(store.add_wait(body.text.strip(), body.who.strip(), since, body.chase, body.by, body.id, body.at))

    @app.patch("/api/waits/{row_id}")
    def edit_wait(row_id: str, body: WaitPatch):
        return patch("waits", row_id, body)

    @app.delete("/api/waits/{row_id}")
    def delete_wait(row_id: str):
        return remove("waits", row_id)

    @app.post("/api/checks", status_code=201)
    def add_check(body: CheckIn):
        return changed(store.add_check(body.uid, body.text.strip(), body.id, body.at))

    @app.patch("/api/checks/{row_id}")
    def edit_check(row_id: str, body: CheckPatch):
        return patch("checks", row_id, body)

    @app.delete("/api/checks/{row_id}")
    def delete_check(row_id: str):
        return remove("checks", row_id)

    @app.put("/api/checks/{row_id}/done")
    def tick_check(row_id: str, body: TickIn):
        if not store.tick(row_id, body.event, body.done, body.by):
            raise HTTPException(404, "No such check")
        return changed({"ok": True})

    @app.post("/api/items/clear-done")
    def clear_done():
        return changed({"cleared": store.clear_done_items()})

    def venue_label(v: dict) -> str:
        return f"{v['name']}, {v['address']}" if v["address"] else v["name"]

    async def week(refresh: bool = False) -> dict:
        """The calendar, with venues set in Hearth filling in (or correcting) event locations."""
        cal = await feed.events(force=refresh)
        venues = store.venues()
        if venues:
            cal = {**cal, "events": [{**e, "where": venue_label(venues[e["uid"]]), "venue": True}
                                     if e.get("uid") in venues else e for e in cal["events"]]}
        return cal

    # ---------- Children: growth, check-ups and vaccines, firsts. Shared with everyone at home. ----------

    def kid(row_id: str) -> dict:
        row = store.get("kids", row_id)
        if row is None:
            raise HTTPException(404, "No such child")
        return row

    def kid_day(k: dict, day: str | None) -> str:
        day = day or datetime.now(settings.tz).date().isoformat()
        if day < k["born"]:
            raise HTTPException(422, f"That's before {k['name']} was born")
        if day > datetime.now(settings.tz).date().isoformat():
            raise HTTPException(422, "That date hasn't happened yet")
        return day

    @app.get("/api/kids")
    def all_kids():
        today = datetime.now(settings.tz).date()
        return {"today": today.isoformat(), "kids": [
            kids.snapshot(k, *(store.kid_rows(t, k["id"]) for t in ("growth", "care", "firsts", "questions")), today)
            for k in store.kids()]}

    @app.post("/api/kids", status_code=201)
    def add_kid(body: KidIn):
        return changed(store.add_kid(body.name.strip(), body.born, body.sex), "kids")

    @app.patch("/api/kids/{row_id}")
    def edit_kid(row_id: str, body: KidPatch):
        kid(row_id)
        return changed(store.update("kids", row_id, body.model_dump(exclude_unset=True, exclude_none=True)), "kids")

    @app.post("/api/kids/{row_id}/growth", status_code=201)
    def add_growth(row_id: str, body: GrowthIn):
        k = kid(row_id)
        if body.weight is None and body.length is None and body.head is None:
            raise HTTPException(422, "Add a weight, a length or a head size")
        return changed(store.add_growth(row_id, kid_day(k, body.day), body.weight, body.length, body.head,
                                        body.note.strip(), body.id), "kids")

    @app.delete("/api/growth/{row_id}")
    def delete_growth(row_id: str):
        must(store.delete("growth", row_id) or None, "measurement")
        return changed({"ok": True}, "kids")

    @app.put("/api/kids/{row_id}/care/{code}")
    def care_done(row_id: str, code: str, body: CareIn):
        k = kid(row_id)
        if code not in kids.CODES:
            raise HTTPException(404, "No such check-up or vaccine")
        day = kid_day(k, body.day) if "day" not in body.model_fields_set or body.day else None
        return changed(store.set_care(row_id, code, day), "kids")

    @app.post("/api/kids/{row_id}/care/catch-up")
    def care_catch_up(row_id: str):
        """Marks done everything from before the child was added to Hearth that's still asking."""
        k = kid(row_id)
        today = datetime.now(settings.tz).date()
        asking = [c["code"] for c in kids.care(k, store.kid_rows("care", row_id), today) if c["state"] == "check"]
        for code in asking:
            store.set_care(row_id, code, None)
        return changed({"done": asking}, "kids")

    @app.post("/api/kids/{row_id}/care", status_code=201)
    def care_extra(row_id: str, body: ExtraIn):
        k = kid(row_id)
        return changed(store.set_care(row_id, None, kid_day(k, body.day), body.name.strip()), "kids")

    @app.delete("/api/care/{row_id}")
    def care_undo(row_id: str):
        must(store.delete("care", row_id) or None, "care entry")
        return changed({"ok": True}, "kids")

    @app.post("/api/kids/{row_id}/firsts", status_code=201)
    def add_first(row_id: str, body: FirstIn):
        k = kid(row_id)
        text, code = body.text.strip(), body.code
        if code:
            if code not in milestones.BY_CODE:
                raise HTTPException(404, "No such milestone")
            text = milestones.words(milestones.BY_CODE[code]["text"], k["sex"])
        elif text:  # typed in by hand, but it's on the checklist: tick it there too
            match = [m for m in milestones.ALL if milestones.words(m["text"], k["sex"]).lower() == text.lower()]
            if match:
                code, text = match[0]["code"], milestones.words(match[0]["text"], k["sex"])
        else:
            raise HTTPException(422, "Say what happened")
        return changed(store.add_first(row_id, kid_day(k, body.day), text, code, body.id), "kids")

    @app.patch("/api/firsts/{row_id}")
    def edit_first(row_id: str, body: FirstPatch):
        f = must(store.get("firsts", row_id), "first")
        fields = body.model_dump(exclude_unset=True, exclude_none=True)
        k = kid(f["kid"])
        if "day" in fields:
            fields["day"] = kid_day(k, fields["day"])
        if "code" in fields:
            if fields["code"] not in milestones.BY_CODE:
                raise HTTPException(404, "No such milestone")
            if any(x["code"] == fields["code"] and x["id"] != row_id for x in store.kid_rows("firsts", k["id"])):
                raise HTTPException(409, "That milestone is already ticked")
            fields["text"] = milestones.words(milestones.BY_CODE[fields["code"]]["text"], k["sex"])
        return changed(store.update("firsts", row_id, fields), "kids")

    @app.delete("/api/firsts/{row_id}")
    def delete_first(row_id: str):
        must(store.delete("firsts", row_id) or None, "first")
        return changed({"ok": True}, "kids")

    @app.post("/api/kids/{row_id}/questions", status_code=201)
    def add_question(row_id: str, body: QuestionIn):
        kid(row_id)
        return changed(store.add_question(row_id, body.text.strip(), body.id), "kids")

    @app.patch("/api/questions/{row_id}")
    def edit_question(row_id: str, body: QuestionPatch):
        return changed(must(store.update("questions", row_id, body.model_dump(exclude_unset=True)), "question"), "kids")

    @app.delete("/api/questions/{row_id}")
    def delete_question(row_id: str):
        must(store.delete("questions", row_id) or None, "question")
        return changed({"ok": True}, "kids")

    @app.get("/api/calendar")
    async def calendar(refresh: bool = False):
        return await week(refresh)

    @app.get("/api/venues/search")
    async def venue_search(q: str):
        q = q.strip()[:200]
        if len(q) < 3:
            return []
        try:
            return await geocoder.search(q)
        except Exception:
            raise HTTPException(503, "Venue search is unavailable. Check the internet connection.")

    @app.put("/api/venues")
    def set_venue(body: VenueIn):
        v = store.set_venue(body.uid, body.name.strip(), body.address.strip(), body.lat, body.lon)
        store.put_place(place_key(venue_label(v)), {"lat": v["lat"], "lon": v["lon"]})  # no lookup needed
        return changed(v, "calendar")

    @app.delete("/api/venues")
    def clear_venue(uid: str):
        if not store.delete_venue(uid):
            raise HTTPException(404, "No venue set for that event")
        return changed({"ok": True}, "calendar")

    @app.put("/api/modes")
    def set_mode(body: ModeIn):
        store.set_mode(body.uid, body.mode)
        return changed({"uid": body.uid, "mode": body.mode}, "calendar")

    async def located(cal: dict) -> list[tuple[dict, tuple[float, float]]]:
        """Upcoming timed events whose place is known, with coordinates. Looks nothing new up."""
        found = await geocoder.lookup([e["where"] for e in cal["events"] if e["where"]], budget=0)
        now = datetime.now(settings.tz)
        out = []
        for e in cal["events"]:
            at = found["places"].get(e["where"]) if e["where"] else None
            if at and not e["allDay"] and datetime.fromisoformat(e["start"]) > now:
                out.append((e, (at["lat"], at["lon"])))
        return out

    def trip_info(e: dict, trip: dict, chosen: str | None) -> dict:
        leave = leave_by(datetime.fromisoformat(e["start"]), trip["seconds"], trip["mode"])
        return {**{k: trip[k] for k in ("mode", "seconds", "meters")}, "chosen": chosen, "leave": leave.isoformat()}

    @app.get("/api/trips")
    async def trips():
        """How long each upcoming located event takes to reach from home, and when to leave."""
        if not await router.ready():
            return {"ready": False, "trips": {}}
        modes, out = store.modes(), {}
        for e, dest in await located(await week()):
            chosen = modes.get(e["uid"])
            trip = await router.summary(dest, pick_mode(here["home"], dest, chosen))
            if trip:
                out[e["id"]] = trip_info(e, trip, chosen)
        return {"ready": True, "trips": out}

    def move_home(home: tuple[float, float]) -> None:
        here["home"] = geocoder.home = home
        router.move_home(home)

    @app.get("/api/home")
    def get_home():
        saved = store.get_pref("home")
        return {**(saved or {"name": "Central Porto", "address": "", "lat": settings.home[0], "lon": settings.home[1]}),
                "set": bool(saved)}

    @app.put("/api/home")
    def set_home(body: HomeIn):
        home = {"name": body.name.strip(), "address": body.address.strip(), "lat": body.lat, "lon": body.lon}
        store.set_pref("home", home)
        move_home((body.lat, body.lon))
        return changed({**home, "set": True}, "calendar")

    @app.delete("/api/home")
    def clear_home():
        store.set_pref("home", None)
        move_home(settings.home)
        return changed(get_home(), "calendar")

    @app.get("/api/weather")
    async def weather():
        """The forecast for each upcoming event, at its place if known, otherwise at home."""
        cal = await week()
        found = await geocoder.lookup([e["where"] for e in cal["events"] if e["where"]], budget=0)
        now = datetime.now(settings.tz)
        events = []
        for e in cal["events"]:
            end = datetime.fromisoformat(e["end"]) if not e["allDay"] else None
            if end and end <= now:
                continue
            at = found["places"].get(e["where"]) if e["where"] else None
            events.append((e, (at["lat"], at["lon"]) if at else here["home"]))
        return await forecasts.for_events(events)

    @app.get("/api/route")
    async def route(event: str):
        """Turn-by-turn directions from home to one event, and the path to draw on the map."""
        match = next(((e, d) for e, d in await located(await week()) if e["id"] == event), None)
        if not match:
            raise HTTPException(404, "That event has no known place, or it has started")
        e, dest = match
        chosen = store.modes().get(e["uid"])
        trip = await router.route(dest, pick_mode(here["home"], dest, chosen))
        if not trip:
            raise HTTPException(503, "The route planner isn't answering yet")
        return {**trip, **trip_info(e, trip, chosen), "to": {"lat": dest[0], "lon": dest[1], "where": e["where"]}}

    @app.get("/api/places")
    async def places():
        cal = await week()
        found = await geocoder.lookup([e["where"] for e in cal["events"] if e["where"]])
        return {**found, "home": get_home(), "maps": [m for m in MAPS if (settings.map_dir / f"{m}.pmtiles").is_file()]}

    @app.get("/map/{name}.pmtiles")
    def map_tiles(name: str):
        if name not in MAPS or not (settings.map_dir / f"{name}.pmtiles").is_file():
            raise HTTPException(404, "No such map. Run scripts/fetch-map.sh")
        # The map reads byte ranges of this file; FileResponse answers Range requests.
        return FileResponse(settings.map_dir / f"{name}.pmtiles", media_type="application/octet-stream",
                            headers={"Cache-Control": "max-age=86400"})

    @app.get("/api/stream")
    async def stream():
        q: asyncio.Queue = asyncio.Queue()
        hub.queues.add(q)

        async def gen():
            try:
                yield "retry: 3000\n\n"
                while True:
                    try:
                        kind = await asyncio.wait_for(q.get(), timeout=20)
                        yield f"event: change\ndata: {json.dumps({'kind': kind})}\n\n"
                    except asyncio.TimeoutError:
                        yield ": keepalive\n\n"
            finally:
                hub.queues.discard(q)

        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/api/control", dependencies=[Depends(local_only)])
    async def control_room(refresh: bool = False):
        return await control.snapshot(refresh)

    @app.put("/api/control/linkedin", dependencies=[Depends(local_only)])
    def set_linkedin(body: LinkedInIn):
        return control.set_linkedin(body.followers, body.connections)

    # Strava sign-in. Strava sends people back to the "localhost" callback domain set in your Strava app.
    strava_callback = f"http://localhost:{settings.port}/control/strava/callback"

    @app.get("/control/strava/connect", dependencies=[Depends(local_only)])
    def strava_connect():
        if not control.strava.configured:
            raise HTTPException(400, "Add HEARTH_STRAVA_CLIENT_ID and HEARTH_STRAVA_CLIENT_SECRET to .env first")
        return RedirectResponse(control.strava.authorize_url(strava_callback))

    @app.get("/control/strava/callback", dependencies=[Depends(local_only)])
    async def strava_done(code: str = "", state: str = "", scope: str = "", error: str = ""):
        problem = "You cancelled on Strava's page." if error else ""
        if not problem:
            try:
                await control.strava.finish(code, state, scope)
            except ValueError as exc:
                problem = str(exc)
            except Exception:
                problem = "Strava didn't accept the sign-in. Check the client secret in .env."
        control.forget("strava")
        return RedirectResponse(f"/control?strava={quote(problem) if problem else 'connected'}#fitness")

    @app.post("/api/control/strava/disconnect", dependencies=[Depends(local_only)])
    def strava_disconnect():
        control.strava.disconnect()
        control.forget("strava")
        return {"ok": True}

    @app.post("/api/health/ingest")
    async def health_ingest(request: Request):
        """Health Auto Export on the iPhone posts here over Wi-Fi or Tailscale. The key is the only gate."""
        given = request.headers.get("x-hearth-key", "") or request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        if not settings.health_key or not tokens.compare_digest(given.encode(), settings.health_key.encode()):
            raise HTTPException(401, "Wrong or missing X-Hearth-Key")
        body = await request.body()
        if len(body) > 64 * 1024 * 1024:
            raise HTTPException(413, "Export too large; export fewer days at a time")
        try:
            payload = json.loads(body)
        except ValueError:
            raise HTTPException(400, "Expected Health Auto Export's JSON format")
        return control.health.ingest(payload)

    @app.get("/api/control/messages/{source}/{item}", dependencies=[Depends(local_only)])
    async def read_conversation(source: str, item: str):
        """One conversation or email, opened from the control room. Read-only: nothing is marked as read."""
        from .control import messages
        try:
            if source == "imessage" and item.isdigit():
                return await asyncio.to_thread(messages.imessage_thread, int(item))
            if source == "whatsapp" and item.isdigit():
                return await asyncio.to_thread(messages.whatsapp_thread, int(item))
            if source == "gmail" and settings.gmail_user:
                return await asyncio.to_thread(messages.gmail_message, settings.gmail_user, settings.gmail_password, item)
        except LookupError as exc:
            raise HTTPException(404, str(exc))
        raise HTTPException(404, "No such conversation")

    @app.get("/api/control/health/key", dependencies=[Depends(local_only)])
    def health_key():
        """Shown on request in the control room, to type into Health Auto Export."""
        return {"key": settings.health_key}

    # ---------- Launch: personal goals and gates. This Mac only, and no live notice to the shared pages. ----------

    def today() -> str:
        return datetime.now(settings.tz).date().isoformat()

    @app.get("/api/launch", dependencies=[Depends(local_only)])
    def launch_state():
        return launch.snapshot(store, datetime.now(settings.tz).date())

    @app.post("/api/launch/goals", status_code=201, dependencies=[Depends(local_only)])
    def add_goal(body: GoalIn):
        start = body.start or today()
        if body.due <= start:
            raise HTTPException(422, "The deadline must be after the start")
        return store.add_goal(body.name.strip(), body.unit.strip(), body.target, start, body.due, body.id)

    @app.patch("/api/launch/goals/{row_id}", dependencies=[Depends(local_only)])
    def edit_goal(row_id: str, body: GoalPatch):
        return must(store.update("goals", row_id, body.model_dump(exclude_unset=True)), "goal")

    @app.delete("/api/launch/goals/{row_id}", dependencies=[Depends(local_only)])
    def delete_goal(row_id: str):
        must(store.delete("goals", row_id) or None, "goal")
        return {"ok": True}

    @app.post("/api/launch/goals/{row_id}/log", status_code=201, dependencies=[Depends(local_only)])
    def log_goal(row_id: str, body: LogIn):
        if body.amount == 0:
            raise HTTPException(422, "Log something other than zero")
        return must(store.log_goal(row_id, body.day or today(), body.amount, body.note.strip()), "goal")

    @app.get("/api/launch/goals/{row_id}/log", dependencies=[Depends(local_only)])
    def goal_history(row_id: str):
        must(store.get("goals", row_id), "goal")
        return store.goal_log(row_id)

    @app.delete("/api/launch/log/{row_id}", dependencies=[Depends(local_only)])
    def undo_log(row_id: str):
        must(store.delete("goal_log", row_id) or None, "log entry")
        return {"ok": True}

    @app.post("/api/launch/gates", status_code=201, dependencies=[Depends(local_only)])
    def add_gate(body: GateIn):
        return store.add_gate(body.name.strip(), body.due, body.id)

    @app.patch("/api/launch/gates/{row_id}", dependencies=[Depends(local_only)])
    def edit_gate(row_id: str, body: GatePatch):
        return must(store.update("gates", row_id, body.model_dump(exclude_unset=True)), "gate")

    @app.delete("/api/launch/gates/{row_id}", dependencies=[Depends(local_only)])
    def delete_gate(row_id: str):
        must(store.delete("gates", row_id) or None, "gate")
        return {"ok": True}

    # ---------- Jobs: hiring processes. This Mac only, like Launch. ----------

    @app.get("/api/jobs", dependencies=[Depends(local_only)])
    def jobs_state():
        return jobs.snapshot(store, datetime.now(settings.tz).date())

    @app.post("/api/jobs", status_code=201, dependencies=[Depends(local_only)])
    def add_job(body: JobIn):
        return store.add_job(body.company.strip(), body.role.strip(), body.stage.strip(), body.applied or today(),
                             body.next.strip(), body.next_day, body.note.strip(), body.id)

    @app.patch("/api/jobs/{row_id}", dependencies=[Depends(local_only)])
    def edit_job(row_id: str, body: JobPatch):
        fields = body.model_dump(exclude_unset=True)
        fields = {k: v.strip() if isinstance(v, str) and k not in ("next_day", "applied") else v for k, v in fields.items()}
        if "state" in fields and fields["state"] != "open":
            fields.setdefault("next_day", None)  # an offer or a close has no next date to chase
        return must(store.update("jobs", row_id, {**fields, "touched": today()}), "job")

    @app.delete("/api/jobs/{row_id}", dependencies=[Depends(local_only)])
    def delete_job(row_id: str):
        must(store.delete("jobs", row_id) or None, "job")
        return {"ok": True}

    # ---------- Money: in, out and the monthly budget. This Mac only. ----------

    def known_cat(cat: str | None):
        if cat is not None and not store.get("money_cats", cat):
            raise HTTPException(422, "No such category")

    @app.get("/api/money", dependencies=[Depends(local_only)])
    def money_get(month: str | None = Query(default=None, pattern=MONTH)):
        return money.snapshot(store, month, datetime.now(settings.tz).date())

    @app.get("/api/money/unsorted", dependencies=[Depends(local_only)])
    def money_unsorted():
        return [t for t in store.money_tx() if t["cat"] is None]

    @app.post("/api/money/import", dependencies=[Depends(local_only)])
    async def money_import(request: Request):
        raw = await request.body()
        try:
            rows = money.parse_bank(raw)
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
        rules = store.money_rules()
        added = [store.add_tx(r["day"], r["amount_cents"], r["text"], money.categorise(r["text"], rules),
                              source="csv", fp=r["fp"]) for r in rows]
        added = [a for a in added if a]
        return {"read": len(rows), "added": len(added), "skipped": len(rows) - len(added),
                "unsorted": sum(1 for a in added if a["cat"] is None),
                "from": rows[0]["day"] if rows else None, "to": rows[-1]["day"] if rows else None}

    @app.post("/api/money/tx", status_code=201, dependencies=[Depends(local_only)])
    def money_add(body: TxIn):
        known_cat(body.cat)
        return store.add_tx(body.day or today(), body.amount_cents, body.text.strip(),
                            body.cat or money.categorise(body.text, store.money_rules()), body.note.strip())

    @app.patch("/api/money/tx/{row_id}", dependencies=[Depends(local_only)])
    def money_edit(row_id: str, body: TxPatch):
        fields = body.model_dump(exclude_unset=True)
        learn = fields.pop("learn", False)
        known_cat(fields.get("cat"))
        row = must(store.update("money_tx", row_id, fields), "transaction")
        if learn and row["cat"]:
            match = money.payee(row["text"])
            store.set_money_rule(match, row["cat"])
            for t in store.money_tx():  # sort what's already waiting from the same payee
                if t["cat"] is None and match in t["text"].upper():
                    store.update("money_tx", t["id"], {"cat": row["cat"]})
        return row

    @app.delete("/api/money/tx/{row_id}", dependencies=[Depends(local_only)])
    def money_delete(row_id: str):
        must(store.delete("money_tx", row_id) or None, "transaction")
        return {"ok": True}

    @app.post("/api/money/cats", status_code=201, dependencies=[Depends(local_only)])
    def money_cat_add(body: CatIn):
        return store.add_money_cat(body.name.strip(), body.kind, body.limit_cents)

    @app.patch("/api/money/cats/{row_id}", dependencies=[Depends(local_only)])
    def money_cat_edit(row_id: str, body: CatPatch):
        return must(store.update("money_cats", row_id, body.model_dump(exclude_unset=True)), "category")

    @app.delete("/api/money/cats/{row_id}", dependencies=[Depends(local_only)])
    def money_cat_delete(row_id: str):
        must(store.delete("money_cats", row_id) or None, "category")
        return {"ok": True}

    @app.post("/api/money/rules", status_code=201, dependencies=[Depends(local_only)])
    def money_rule_add(body: RuleIn):
        known_cat(body.cat)
        rule = store.set_money_rule(body.match.strip(), body.cat)
        for t in store.money_tx():
            if t["cat"] is None and rule["match"] in t["text"].upper():
                store.update("money_tx", t["id"], {"cat": rule["cat"]})
        return rule

    @app.delete("/api/money/rules/{row_id}", dependencies=[Depends(local_only)])
    def money_rule_delete(row_id: str):
        must(store.delete("money_rules", row_id) or None, "rule")
        return {"ok": True}

    # ---------- The Sunday review: what needs a look, gathered from everything above. This Mac only. ----------

    @app.get("/api/review", dependencies=[Depends(local_only)])
    async def weekly_review():
        day = datetime.now(settings.tz).date()
        try:
            events = (await week(False))["events"]
        except Exception:  # the review still helps without the calendar
            events = []
        return review.build(store, events, all_kids()["kids"], day)

    @app.get("/control/brief", dependencies=[Depends(local_only)])
    def morning_brief():
        """This morning's brief, written by the scheduled Claude run (scripts/morning-brief.sh)."""
        path = settings.db_path.parent / "brief.html"
        if not path.exists():
            raise HTTPException(404, "No brief yet. It's written each weekday morning by scripts/morning-brief.sh.")
        return FileResponse(path, media_type="text/html", headers={"Cache-Control": "no-cache"})

    @app.get("/control", dependencies=[Depends(local_only)])
    def control_page():
        return FileResponse(STATIC / "control.html", headers={"Cache-Control": "no-cache"})

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
