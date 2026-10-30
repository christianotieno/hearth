import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from hearth.app import create_app
from hearth.calendar import CalendarFeed, parse_events
from hearth.config import Settings, parse_calendars
from hearth.db import Store

TZ = ZoneInfo("Europe/Lisbon")


@pytest.fixture
def client(tmp_path):
    settings = Settings(host="127.0.0.1", port=0, tz=TZ, db_path=tmp_path / "t.db")
    return TestClient(create_app(settings, Store(settings.db_path), CalendarFeed([], TZ)))


def test_chore_lifecycle_with_members(client):
    wife = client.post("/api/members", json={"name": "Amani", "color": "#5fa8d3"}).json()
    r = client.post("/api/rhythms", json={"name": "Bins", "every": 7, "owner": wife["id"]}).json()
    assert r["last"] is None and r["owner"] == wife["id"]

    done = client.patch(f"/api/rhythms/{r['id']}", json={"last": "2026-10-29", "last_by": wife["id"]}).json()
    assert done["last"] == "2026-10-29" and done["last_by"] == wife["id"]

    # Undo sends explicit nulls; they must clear the fields, not be ignored.
    undone = client.patch(f"/api/rhythms/{r['id']}", json={"last": None, "last_by": None}).json()
    assert undone["last"] is None and undone["last_by"] is None

    # Removing a person keeps their chores, now open to anyone.
    client.delete(f"/api/members/{wife['id']}")
    assert client.get("/api/state").json()["rhythms"][0]["owner"] is None


def test_restore_rhythm_keeps_id(client):
    r = client.post("/api/rhythms", json={"name": "Sheets", "every": 7}).json()
    client.delete(f"/api/rhythms/{r['id']}")
    back = client.post("/api/rhythms", json={"id": r["id"], "name": "Sheets", "every": 7, "last": "2026-10-20"}).json()
    assert back["id"] == r["id"] and back["last"] == "2026-10-20"


def test_items_and_clear_done(client):
    a = client.post("/api/items", json={"text": "Milk"}).json()
    client.post("/api/items", json={"text": "Bin bags"})
    client.patch(f"/api/items/{a['id']}", json={"done": True})
    assert client.post("/api/items/clear-done").json() == {"cleared": 1}
    assert [i["text"] for i in client.get("/api/state").json()["items"]] == ["Bin bags"]


def test_rejects_bad_input(client):
    assert client.post("/api/rhythms", json={"name": "x", "every": 0}).status_code == 422
    assert client.patch("/api/rhythms/nope", json={"every": 3}).status_code == 404
    assert client.post("/api/members", json={"name": "A", "color": "red"}).status_code == 422


def test_calendar_unconfigured(client):
    assert client.get("/api/calendar").json()["configured"] is False


ICS = """BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:standup
DTSTART:20261026T090000Z
DTEND:20261026T091500Z
RRULE:FREQ=DAILY
SUMMARY:Standup
X-GOOGLE-CONFERENCE:https://meet.google.com/abc-defg-hij
END:VEVENT
BEGIN:VEVENT
UID:trip
DTSTART;VALUE=DATE:20261031
DTEND;VALUE=DATE:20261102
SUMMARY:Weekend away
LOCATION:Sintra
END:VEVENT
BEGIN:VEVENT
UID:old
DTSTART:20261001T100000Z
DTEND:20261001T110000Z
SUMMARY:Long ago
END:VEVENT
END:VCALENDAR
"""


def test_parse_events_expands_recurrence_and_all_day():
    now = datetime(2026, 10, 29, 18, 0, tzinfo=TZ)
    events = parse_events(ICS, "Christian", TZ, now, days=7)
    standups = [e for e in events if e["title"] == "Standup"]
    assert len(standups) == 8  # today plus the next seven days
    assert standups[0]["start"].startswith("2026-10-29T09:00") and standups[0]["join"].startswith("https://meet.google.com/")
    trip = next(e for e in events if e["title"] == "Weekend away")
    assert trip["allDay"] and trip["start"] == "2026-10-31" and trip["where"] == "Sintra"
    assert not any(e["title"] == "Long ago" for e in events)


def test_parse_calendars():
    cals = parse_calendars("Christian=https://a/x.ics; Family=https://b/y.ics;broken")
    assert [(c.label, c.url) for c in cals] == [("Christian", "https://a/x.ics"), ("Family", "https://b/y.ics")]


def test_places_finds_once_and_falls_back(tmp_path, monkeypatch):
    import asyncio

    import httpx

    from hearth import places
    from hearth.places import Geocoder

    real_sleep = asyncio.sleep
    monkeypatch.setattr(places.asyncio, "sleep", lambda s: real_sleep(0))  # skip the one-per-second wait
    asked = []

    def nominatim(request):
        q = request.url.params["q"]
        asked.append(q)
        if q == "Rua de Santa Catarina 112, Porto":  # the venue name alone isn't known
            return httpx.Response(200, json=[{"lat": "41.1468", "lon": "-8.6066"}])
        return httpx.Response(200, json=[])

    store = Store(tmp_path / "t.db")
    geo = Geocoder(store, (41.15, -8.61), transport=httpx.MockTransport(nominatim))
    wheres = ["Café Majestic, Rua de Santa Catarina 112, Porto", "Nowhere at all", "https://zoom.us/j/1"]
    first = asyncio.run(geo.lookup(wheres))
    assert first["places"] == {wheres[0]: {"lat": 41.1468, "lon": -8.6066}, wheres[1]: None}
    assert first["pending"] == 0 and len(asked) == 3  # full text, without the venue, and the miss

    again = asyncio.run(geo.lookup(wheres))
    assert again["places"] == first["places"] and len(asked) == 3  # both answers came from the cache


def test_places_budget_leaves_the_rest_pending(tmp_path):
    import asyncio

    import httpx

    from hearth.places import Geocoder

    ok = httpx.MockTransport(lambda r: httpx.Response(200, json=[{"lat": "1", "lon": "2"}]))
    geo = Geocoder(Store(tmp_path / "t.db"), (41.15, -8.61), transport=ok)
    geo._last = -10.0
    res = asyncio.run(geo.lookup(["A", "B", "C"], budget=2))
    assert len(res["places"]) == 2 and res["pending"] == 1


def test_map_files_serve_byte_ranges(tmp_path):
    (tmp_path / "map").mkdir()
    (tmp_path / "map" / "city.pmtiles").write_bytes(bytes(range(100)))
    settings = Settings(host="127.0.0.1", port=0, tz=TZ, db_path=tmp_path / "t.db", map_dir=tmp_path / "map")
    client = TestClient(create_app(settings, Store(settings.db_path), CalendarFeed([], TZ)))

    part = client.get("/map/city.pmtiles", headers={"Range": "bytes=10-19"})
    assert part.status_code == 206 and part.content == bytes(range(10, 20))
    assert client.get("/map/region.pmtiles").status_code == 404
    assert client.get("/map/..%2Fhearth.pmtiles").status_code == 404
    assert client.get("/api/places").json()["maps"] == ["city"]


class FixedFeed(CalendarFeed):
    def __init__(self, events):
        super().__init__([], TZ)
        self._events = events

    async def events(self, force=False):
        return {"configured": True, "events": [dict(e) for e in self._events], "errors": [], "fetchedAt": None}


def test_venue_fills_location_and_trip_gives_leave_by(tmp_path):
    from datetime import timedelta

    import httpx

    from hearth.places import Geocoder
    from hearth.routes import Router

    start = (datetime.now(TZ) + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
    appt = {"id": f"appt@{start.isoformat()}", "uid": "appt", "title": "Gabby's appointment", "start": start.isoformat(),
            "end": (start + timedelta(hours=1)).isoformat(), "allDay": False, "where": "", "join": "", "calendar": "Christian"}

    def valhalla(request):
        if request.url.path == "/status":
            return httpx.Response(200, json={})
        costing = json.loads(request.content)["costing"]
        leg = {"summary": {"time": 1200 if costing == "auto" else 3000, "length": 7.2},
               "shape": "_p~iF~ps|U_ulLnnqC", "maneuvers": [{"instruction": "Drive north.", "length": 7.2, "time": 1200, "type": 1}]}
        return httpx.Response(200, json={"trip": {"legs": [leg]}})

    def nominatim(request):
        raise AssertionError("a venue picked in Hearth must not be looked up again")

    settings = Settings(host="127.0.0.1", port=0, tz=TZ, db_path=tmp_path / "t.db", home=(41.15, -8.61))
    store = Store(settings.db_path)
    client = TestClient(create_app(settings, store, FixedFeed([appt]),
                                   Geocoder(store, settings.home, transport=httpx.MockTransport(nominatim)),
                                   Router("http://valhalla", settings.home, transport=httpx.MockTransport(valhalla))))

    assert client.get("/api/trips").json() == {"ready": True, "trips": {}}  # no place yet
    client.put("/api/venues", json={"uid": "appt", "name": "Clínica Foz", "address": "Rua A 1, Porto", "lat": 41.2, "lon": -8.65})
    ev = client.get("/api/calendar").json()["events"][0]
    assert ev["where"] == "Clínica Foz, Rua A 1, Porto" and ev["venue"] is True

    trip = client.get("/api/trips").json()["trips"][appt["id"]]
    assert trip["mode"] == "drive" and trip["chosen"] is None  # about 6 km away, so Hearth drives
    assert trip["leave"].startswith(f"{start.date().isoformat()}T08:30")  # 20 min drive + 10 min to park

    client.put("/api/modes", json={"uid": "appt", "mode": "walk"})
    route = client.get("/api/route", params={"event": appt["id"]}).json()
    assert route["mode"] == "walk" and route["chosen"] == "walk" and route["leave"].startswith(f"{start.date().isoformat()}T08:05")
    assert route["steps"][0]["text"] == "Drive north." and route["path"][0] == [-12.02, 3.85]  # Google's polyline example, read at six decimals

    client.delete("/api/venues", params={"uid": "appt"})
    assert client.get("/api/calendar").json()["events"][0]["where"] == ""
    assert client.get("/api/route", params={"event": appt["id"]}).status_code == 404


def test_trips_say_when_route_planner_is_down(tmp_path):
    import httpx

    from hearth.routes import Router

    down = httpx.MockTransport(lambda r: (_ for _ in ()).throw(httpx.ConnectError("refused")))
    settings = Settings(host="127.0.0.1", port=0, tz=TZ, db_path=tmp_path / "t.db")
    store = Store(settings.db_path)
    client = TestClient(create_app(settings, store, FixedFeed([]), router=Router("http://valhalla", settings.home, transport=down)))
    assert client.get("/api/trips").json() == {"ready": False, "trips": {}}


def test_checklist_shared_by_repeats_ticked_per_date(client):
    me = client.post("/api/members", json={"name": "Christian"}).json()
    letter = client.post("/api/checks", json={"uid": "gabby", "text": "Referral letter"}).json()
    client.post("/api/checks", json={"uid": "gabby", "text": "Health card"})
    client.put(f"/api/checks/{letter['id']}/done", json={"event": "gabby@2026-11-05", "done": True, "by": me["id"]})

    checks = client.get("/api/state").json()["checks"]
    assert [c["text"] for c in checks] == ["Referral letter", "Health card"]
    assert checks[0]["done"] == {"gabby@2026-11-05": me["id"]}  # the next repeat starts unticked

    client.put(f"/api/checks/{letter['id']}/done", json={"event": "gabby@2026-11-05", "done": False})
    assert client.get("/api/state").json()["checks"][0]["done"] == {}

    # Undo after removing brings the item back in place.
    client.delete(f"/api/checks/{letter['id']}")
    client.post("/api/checks", json={"id": letter["id"], "uid": "gabby", "text": "Referral letter", "at": letter["at"]})
    assert [c["text"] for c in client.get("/api/state").json()["checks"]] == ["Referral letter", "Health card"]
    assert client.put("/api/checks/nope/done", json={"event": "x", "done": True}).status_code == 404


def test_weather_per_event(tmp_path):
    from datetime import timedelta

    import httpx

    from hearth.places import Geocoder
    from hearth.weather import Forecasts

    day = (datetime.now(TZ) + timedelta(days=1)).date()
    start = datetime(day.year, day.month, day.day, 9, tzinfo=TZ)
    timed = {"id": "t", "uid": "t", "title": "Appointment", "start": start.isoformat(), "end": (start + timedelta(hours=2)).isoformat(),
             "allDay": False, "where": "", "join": "", "calendar": "C"}
    whole = {**timed, "id": "a", "uid": "a", "allDay": True, "start": day.isoformat(), "end": (day + timedelta(days=1)).isoformat()}
    hours = [f"{day.isoformat()}T{h:02d}:00" for h in range(24)]
    asked = []

    def meteo(request):
        asked.append(dict(request.url.params))
        return httpx.Response(200, json={
            "hourly": {"time": hours, "temperature_2m": [12.4] * 24, "weather_code": [61] * 24, "is_day": [1] * 24,
                       "precipitation_probability": [70 if h == 10 else 10 for h in range(24)]},
            "daily": {"time": [day.isoformat()], "weather_code": [3], "temperature_2m_max": [18.6],
                      "temperature_2m_min": [9.2], "precipitation_probability_max": [30]}})

    settings = Settings(host="127.0.0.1", port=0, tz=TZ, db_path=tmp_path / "t.db", home=(41.1496, -8.6109))
    store = Store(settings.db_path)
    client = TestClient(create_app(settings, store, FixedFeed([timed, whole]), Geocoder(store, settings.home),
                                   forecasts=Forecasts(TZ, transport=httpx.MockTransport(meteo))))
    w = client.get("/api/weather").json()
    assert w["t"] == {"kind": "rain", "temp": 12, "rain": 70, "day": True, "umbrella": True}  # wettest hour of the event
    assert w["a"] == {"kind": "cloud", "temp": 19, "low": 9, "rain": 30, "day": True, "umbrella": False}
    assert len(asked) == 1 and asked[0]["latitude"] == "41.15"  # one rounded spot, fetched once


def test_home_set_in_hearth_moves_routes(tmp_path):
    import httpx

    from hearth.routes import Router

    starts = []

    def valhalla(request):
        if request.url.path == "/status":
            return httpx.Response(200, json={})
        starts.append(json.loads(request.content)["locations"][0])
        return httpx.Response(400)

    settings = Settings(host="127.0.0.1", port=0, tz=TZ, db_path=tmp_path / "t.db", home=(41.1496, -8.6109))
    store = Store(settings.db_path)
    router = Router("http://valhalla", settings.home, transport=httpx.MockTransport(valhalla))
    client = TestClient(create_app(settings, store, FixedFeed([]), router=router))
    assert client.get("/api/home").json()["set"] is False

    client.put("/api/home", json={"name": "Rua X 10", "address": "Porto", "lat": 41.16, "lon": -8.63})
    assert client.get("/api/places").json()["home"] == {"name": "Rua X 10", "address": "Porto", "lat": 41.16, "lon": -8.63, "set": True}
    assert router.home == (41.16, -8.63)

    # A restart keeps it.
    again = create_app(settings, store, FixedFeed([]), router=Router("http://valhalla", settings.home))
    assert TestClient(again).get("/api/home").json()["lat"] == 41.16

    client.delete("/api/home")
    assert client.get("/api/home").json()["set"] is False and router.home == (41.1496, -8.6109)


def test_events_read_sixty_days_ahead_and_multiline_locations():
    from hearth.places import queries

    now = datetime(2026, 10, 29, 18, 0, tzinfo=TZ)
    standups = [e for e in parse_events(ICS, "Christian", TZ, now) if e["title"] == "Standup"]
    assert standups[-1]["start"].startswith("2026-12-28")  # today plus the next 60 days
    assert queries("rua de fernandes tomás\nPorto\nPortugal") == ["rua de fernandes tomás, Porto, Portugal", "Porto, Portugal"]


def test_dedupe_merges_shared_events_and_drops_invitation_copies():
    from hearth.calendar import dedupe

    base = {"allDay": False, "end": "2026-12-14T12:01:00+00:00", "where": "", "join": ""}
    events = [
        {**base, "id": "1", "uid": "gabby", "start": "2026-12-14T11:01:00+00:00", "title": "Gabby’s appointment ", "calendar": "Christian"},
        {**base, "id": "2", "uid": "copy", "start": "2026-12-14T11:01:00+00:00", "title": "Invitation: Gabby’s appointment  @ Mon 14 Dec 2026 11:01am", "calendar": "Christian"},
        {**base, "id": "3", "uid": "gabby", "start": "2026-12-14T11:01:00+00:00", "title": "Gabby’s appointment ", "calendar": "Family", "where": "Clinic"},
        {**base, "id": "4", "uid": "other", "start": "2026-12-15T09:00:00+00:00", "title": "Invitation: Lunch @ Tue", "calendar": "Christian"},
    ]
    out = dedupe(events)
    assert [(e["id"], e["calendar"], e["where"]) for e in out] == [("1", "Christian · Family", "Clinic"), ("4", "Christian", "")]

    xmas = {**base, "allDay": True, "start": "2026-12-25", "end": "2026-12-26", "title": "Christmas Day"}
    out = dedupe([{**xmas, "id": "k", "uid": "k", "calendar": "Kenya"}, {**xmas, "id": "p", "uid": "p", "calendar": "Portugal"}])
    assert [(e["id"], e["calendar"]) for e in out] == [("k", "Kenya · Portugal")]


def test_local_holiday_for_the_place():
    from hearth.calendar import local_holidays

    june = local_holidays("Porto", TZ, datetime(2027, 5, 1, tzinfo=TZ))
    assert [(e["start"], e["title"], e["calendar"]) for e in june] == [("2027-06-24", "São João (Porto holiday)", "Portugal")]
    assert local_holidays("Porto", TZ, datetime(2026, 10, 30, tzinfo=TZ)) == []  # not within 60 days
    assert local_holidays("Faro", TZ, datetime(2027, 5, 1, tzinfo=TZ)) == []
