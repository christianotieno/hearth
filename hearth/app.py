"""Hearth server: serves the control-room page, a small JSON API, a live update stream and the local map."""

import asyncio
import json
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .calendar import CalendarFeed
from .config import Settings, load_settings
from .db import Store
from .places import Geocoder

STATIC = Path(__file__).parent / "static"
DATE = r"^\d{4}-\d{2}-\d{2}$"
COLOR = r"^#[0-9a-fA-F]{6}$"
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


class Hub:
    """Fans out 'something changed' notices to every open page."""

    def __init__(self):
        self.queues: set[asyncio.Queue] = set()

    def publish(self, kind: str) -> None:
        for q in list(self.queues):
            q.put_nowait(kind)


def create_app(settings: Settings | None = None, store: Store | None = None,
               feed: CalendarFeed | None = None, geocoder: Geocoder | None = None) -> FastAPI:
    settings = settings or load_settings()
    store = store or Store(settings.db_path)
    feed = feed or CalendarFeed(settings.calendars, settings.tz)
    geocoder = geocoder or Geocoder(store, settings.home)
    hub = Hub()
    app = FastAPI(title="Hearth", docs_url="/api/docs", redoc_url=None)

    def changed(result, kind="state"):
        hub.publish(kind)
        return result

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
    def state():
        return {**store.snapshot(), "tz": settings.tz.key}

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

    @app.post("/api/items/clear-done")
    def clear_done():
        return changed({"cleared": store.clear_done_items()})

    @app.get("/api/calendar")
    async def calendar(refresh: bool = False):
        return await feed.events(force=refresh)

    @app.get("/api/places")
    async def places():
        cal = await feed.events()
        found = await geocoder.lookup([e["where"] for e in cal["events"] if e["where"]])
        return {**found, "maps": [m for m in MAPS if (settings.map_dir / f"{m}.pmtiles").is_file()]}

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

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
