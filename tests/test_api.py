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


def test_waits_lifecycle(client):
    me = client.post("/api/members", json={"name": "Christian"}).json()
    w = client.post("/api/waits", json={"text": "Reply about the mortgage", "who": "Cláudia",
                                        "chase": "2026-11-13", "by": me["id"]}).json()
    assert w["since"] and w["chase"] == "2026-11-13" and w["by"] == me["id"]

    nudged = client.patch(f"/api/waits/{w['id']}", json={"chase": "2026-11-20"}).json()
    assert nudged["chase"] == "2026-11-20" and nudged["who"] == "Cláudia"
    assert client.post("/api/waits", json={"text": "x", "who": "y", "chase": "13/11"}).status_code == 422

    # Heard back, then undo: the row comes back with its id.
    client.delete(f"/api/waits/{w['id']}")
    assert client.get("/api/state").json()["waits"] == []
    back = client.post("/api/waits", json={**w, "chase": "2026-11-20"}).json()
    assert back["id"] == w["id"] and back["since"] == w["since"]

    # Removing a person keeps what they added.
    client.delete(f"/api/members/{me['id']}")
    assert client.get("/api/state").json()["waits"][0]["by"] is None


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
    home = parse_calendars("Home=webcal://p12-caldav.icloud.com/published/2/abc")
    assert home[0].url == "https://p12-caldav.icloud.com/published/2/abc"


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


def control_app(tmp_path, monkeypatch, **settings_kw):
    import httpx

    from hearth.control import ControlRoom, messages

    monkeypatch.setattr(messages, "imessage", lambda: {"status": "ok", "unread": 2, "items": []})
    monkeypatch.setattr(messages, "whatsapp", lambda: {"status": "setup", "setup": "Install WhatsApp Desktop"})

    def api(request):
        if request.url.host == "api.x.com" and "/users/by/username/" in request.url.path:
            return httpx.Response(200, json={"data": {"id": "1", "username": "chris", "public_metrics": {
                "followers_count": 120, "following_count": 80, "tweet_count": 300}}})
        if request.url.host == "api.x.com":
            return httpx.Response(200, json={"data": []})
        return httpx.Response(401)  # GitHub: no token in tests

    settings = Settings(host="127.0.0.1", port=0, tz=TZ, db_path=tmp_path / "t.db", github_token="test",
                        x_bearer="b", x_username="@chris", **settings_kw)
    store = Store(settings.db_path)
    control = ControlRoom(settings, store, transport=httpx.MockTransport(api))
    return create_app(settings, store, FixedFeed([]), control=control), store


def test_control_room_is_only_for_this_mac(tmp_path, monkeypatch):
    app, _ = control_app(tmp_path, monkeypatch)
    away = TestClient(app, client=("192.168.1.20", 50000))
    for path in ("/control", "/api/control"):
        assert away.get(path).status_code == 404
    assert away.put("/api/control/linkedin", json={"followers": 1}).status_code == 404
    assert away.get("/api/state").json()["local"] is False

    here = TestClient(app, client=("127.0.0.1", 50000))
    assert here.get("/api/state").json()["local"] is True
    assert here.get("/control").status_code == 200


def test_control_room_sources_and_history(tmp_path, monkeypatch):
    app, store = control_app(tmp_path, monkeypatch)
    here = TestClient(app, client=("127.0.0.1", 50000))
    d = here.get("/api/control").json()
    assert d["social"]["x"]["followers"] == 120 and d["social"]["x"]["handle"] == "chris"
    assert d["messages"]["imessage"]["unread"] == 2 and d["messages"]["whatsapp"]["status"] == "setup"
    assert d["messages"]["gmail"]["status"] == "setup"  # no app password configured
    assert d["github"]["status"] == "error"  # GitHub said 401; the page shows why
    assert d["social"]["linkedin"]["status"] == "setup"

    here.put("/api/control/linkedin", json={"followers": 512, "connections": 400})
    d = here.get("/api/control").json()
    assert d["social"]["linkedin"]["manual"]["followers"] == 512
    assert [v for _, v in d["history"]["linkedin.followers"]] == [512]
    assert [v for _, v in d["history"]["x.followers"]] == [120]


def test_github_streaks():
    from hearth.control.github import streaks

    days = [{"count": c} for c in (1, 1, 1, 0, 2, 3, 0)]  # today (last) has nothing yet
    assert streaks(days) == {"current": 2, "longest": 3}
    assert streaks([{"count": 0}, {"count": 0}]) == {"current": 0, "longest": 0}


def test_attributed_body_text():
    from hearth.control.messages import attributed_text

    blob = b"\x04\x0bstreamtyped\x81\xe8\x03\x84\x01@\x84\x84\x84\x12NSAttributedString\x00\x84\x84\x08NSObject\x00\x85\x92\x84\x84\x84\x08NSString\x01\x94\x84\x01+\x05Ol\xc3\xa1!\x86"
    assert attributed_text(blob) == "Olá!"
    long = b"NSString\x01\x94\x84\x01+\x81" + (300).to_bytes(2, "little") + b"a" * 300
    assert attributed_text(long) == "a" * 300


def test_aoc_years_and_leaderboard():
    import asyncio
    from datetime import timezone

    import httpx

    from hearth.control import aoc

    assert aoc.event_year(datetime(2026, 10, 30, tzinfo=timezone.utc)) == 2025
    assert aoc.event_year(datetime(2026, 12, 3, tzinfo=timezone.utc)) == 2026
    assert aoc.puzzles(2025) == 12 and aoc.puzzles(2024) == 25
    assert aoc.next_start(datetime(2026, 10, 30, tzinfo=timezone.utc)).isoformat() == "2026-12-01T05:00:00+00:00"

    events = ('<div class="eventlist-event"><a href="/">[2026]</a> </div>'
              '<div class="eventlist-event"><a href="/2025">[2025]</a> <span class="star-count"> 8*</span> <span class="quiet">/ 24*</span></div>'
              '<div class="eventlist-event"><a href="/2024">[2024]</a> <span class="star-count">50*</span> <span class="quiet">/ 50*</span> '
              '<a href="/2024/support" class="supporter-badge">(AoC++)</a></div>'
              '<div class="eventlist-event"><a href="/2015">[2015]</a> </div> <p>Total stars: <span class="star-count">58*</span></article>')
    assert aoc.stars_by_year(events) == {2026: {"stars": 0, "max": 24}, 2025: {"stars": 8, "max": 24},
                                         2024: {"stars": 50, "max": 50}, 2015: {"stars": 0, "max": 50}}
    assert aoc.board_number("123456-ab12cd34") == "123456" and aoc.board_number("123456") == "123456" and aoc.board_number("") == ""

    year = aoc.event_year(datetime.now(timezone.utc))
    board = {"members": {
        "42": {"id": 42, "name": "Christian", "stars": 3, "local_score": 30, "completion_day_level": {"1": {"1": {}, "2": {}}, "2": {"1": {}}}},
        "7": {"id": 7, "name": None, "stars": 4, "local_score": 40, "completion_day_level": {}}}}

    def site(request):
        assert request.headers["cookie"] == "session=abc" and "github.com/christianotieno/hearth" in request.headers["user-agent"]
        if request.url.path == "/events":
            return httpx.Response(200, text="[Log Out] " + events)
        return httpx.Response(200, json=board, headers={"content-type": "application/json"})

    d = asyncio.run(aoc.fetch("abc", "42-abcdef12", "", transport=httpx.MockTransport(site)))
    assert d["status"] == "ok" and d["total"] == 58
    assert d["me"]["rank"] == 2 and d["me"]["days"][:3] == [2, 1, 0] and len(d["me"]["days"]) == aoc.puzzles(year)
    assert [m["name"] for m in d["board"]["top"]] == ["anonymous #7", "Christian"]
    assert asyncio.run(aoc.fetch("", "", "", None))["status"] == "setup"


def test_router_counters_wrap_and_rates(tmp_path):
    import asyncio

    from hearth.control import network

    assert network.counter_delta(100, 4_294_967_200) == 196  # 32-bit counter wrapped

    readings = iter([(1_000_000, 500_000), (8_500_000, 2_000_000)])

    class Fake(network.Network):
        async def sample(self):
            rx, tx = next(readings)
            prev = self.samples[-1] if self.samples else None
            r = {"t": (prev["t"] + 60) if prev else 1_800_000_000.0, "rx": rx, "tx": tx, "status": "Connected", "uptime": 90000,
                 "gateway": {"ms": 4.0, "jitter": .5, "loss": 0.0}, "internet": {"ms": 15.0, "jitter": 1.0, "loss": 0.0}, "public": {}, "devices": None}
            if prev:
                r["down_bps"] = network.counter_delta(rx, prev["rx"]) * 8 / 60
                r["up_bps"] = network.counter_delta(tx, prev["tx"]) * 8 / 60
                self.store.add_metric("router", "down", network.counter_delta(rx, prev["rx"]), day="2026-10-30")
            self.samples.append(r)
            self.last = r
            return r

    n = Fake(Store(tmp_path / "t.db"))
    n.desc = {"model": "TP-Link Archer AX55"}
    asyncio.run(n.sample()); asyncio.run(n.sample())
    snap = n.snapshot("2026-10-01")
    assert snap["status"] == "ok" and snap["down_bps"] == 1_000_000 and snap["router"] == "TP-Link Archer AX55"
    assert snap["usage"]["down"] == [["2026-10-30", 7_500_000.0]] and len(snap["series"]) == 1


def test_strava_connect_refresh_and_weeks(tmp_path, monkeypatch):
    import time as clock
    from datetime import timedelta
    from urllib.parse import parse_qs, urlparse

    import httpx

    from hearth.control import ControlRoom, messages, strava

    monkeypatch.setattr(messages, "imessage", lambda: {"status": "setup", "setup": ""})
    monkeypatch.setattr(messages, "whatsapp", lambda: {"status": "setup", "setup": ""})
    now = datetime.now()
    tokens = []

    def api(request):
        if request.url.path == "/oauth/token":
            form = parse_qs(request.content.decode())
            tokens.append(form["grant_type"][0])
            return httpx.Response(200, json={"access_token": f"a{len(tokens)}", "refresh_token": "r", "expires_at": int(clock.time()) + (10 if len(tokens) == 1 else 21600),
                                             "athlete": {"id": 9}})
        if request.url.host != "www.strava.com":
            return httpx.Response(401)
        assert request.headers["authorization"] == f"Bearer a{len(tokens)}"
        if request.url.path == "/api/v3/athlete":
            return httpx.Response(200, json={"id": 9, "firstname": "Christian", "lastname": "O"})
        if request.url.path == "/api/v3/athletes/9/stats":
            return httpx.Response(200, json={"ytd_run_totals": {"count": 40, "distance": 300000, "moving_time": 100000, "elevation_gain": 2000}})
        return httpx.Response(200, json=[{"id": 1, "name": "Morning Run", "type": "Run", "sport_type": "Run", "distance": 10000, "moving_time": 3000,
                                          "start_date": now.isoformat() + "Z", "start_date_local": now.isoformat() + "Z", "map": {"summary_polyline": "_p~iF~ps|U"}}])

    settings = Settings(host="127.0.0.1", port=8787, tz=TZ, db_path=tmp_path / "t.db", strava_client_id="1", strava_client_secret="s")
    store = Store(settings.db_path)
    app = create_app(settings, store, FixedFeed([]), control=ControlRoom(settings, store, transport=httpx.MockTransport(api)))
    here = TestClient(app, client=("127.0.0.1", 5000), follow_redirects=False)

    assert here.get("/api/control").json()["fitness"]["connect"] is True
    go = here.get("/control/strava/connect")
    q = parse_qs(urlparse(go.headers["location"]).query)
    assert q["redirect_uri"] == ["http://localhost:8787/control/strava/callback"] and q["scope"] == ["read,activity:read_all"]

    bad = here.get("/control/strava/callback", params={"code": "c", "state": "forged", "scope": "read,activity:read_all"})
    assert "expired" in bad.headers["location"] and tokens == []
    done = here.get("/control/strava/callback", params={"code": "c", "state": q["state"][0], "scope": "read,activity:read_all"})
    assert done.headers["location"] == "/control?strava=connected#fitness"
    assert here.get("/control/strava/callback", params={"code": "c", "state": q["state"][0], "scope": "read"}).status_code == 307  # state used up

    f = here.get("/api/control").json()["fitness"]  # the first token was about to expire, so it refreshes
    assert tokens == ["authorization_code", "refresh_token"]
    assert f["status"] == "ok" and f["totals"]["run"]["ytd"]["km"] == 300 and f["weeks"][-1]["km"] == 10 and f["recent"][0]["name"] == "Morning Run"
    assert TestClient(app, client=("10.0.0.5", 5000)).get("/control/strava/connect").status_code == 404

    weeks = strava.weekly([{"start_date_local": (now - timedelta(days=7)).isoformat(), "distance": 5000, "moving_time": 1500, "type": "Ride"}])
    assert len(weeks) == 12 and weeks[-2]["by"] == {"Ride": 5.0}


def test_health_auto_export_ingest(tmp_path, monkeypatch):
    import httpx

    from hearth.control import ControlRoom, messages

    monkeypatch.setattr(messages, "imessage", lambda: {"status": "setup", "setup": ""})
    monkeypatch.setattr(messages, "whatsapp", lambda: {"status": "setup", "setup": ""})
    settings = Settings(host="127.0.0.1", port=8787, tz=TZ, db_path=tmp_path / "t.db", health_key="k" * 40)
    store = Store(settings.db_path)
    app = create_app(settings, store, FixedFeed([]), control=ControlRoom(settings, store, transport=httpx.MockTransport(lambda r: httpx.Response(401))))
    phone = TestClient(app, client=("192.168.0.30", 5000))  # the iPhone on the Wi-Fi

    export = {"data": {"metrics": [
        {"name": "step_count", "units": "count", "data": [{"date": "2026-10-29 00:00:00 +0000", "qty": 9500, "source": "Garmin"}]},
        {"name": "active_energy", "units": "kJ", "data": [{"date": "2026-10-29 00:00:00 +0000", "qty": 2092}]},
        {"name": "resting_heart_rate", "units": "count/min", "data": [{"date": "2026-10-29 00:00:00 +0000", "qty": 52}]},
        {"name": "heart_rate", "units": "count/min", "data": [{"date": "2026-10-29 00:00:00 +0000", "Min": 48, "Avg": 70, "Max": 150}]},
        {"name": "sleep_analysis", "units": "hr", "data": [{"date": "2026-10-29 00:00:00 +0000", "totalSleep": 7.25, "deep": 1.1, "core": 4.15, "rem": 2.0,
                                                            "awake": .3, "sleepStart": "2026-10-28 23:30:00 +0000", "sleepEnd": "2026-10-29 07:05:00 +0000"}]},
        {"name": "dietary_water", "units": "mL", "data": [{"date": "2026-10-29 00:00:00 +0000", "qty": 1500}]},
    ]}}
    assert phone.post("/api/health/ingest", json=export).status_code == 401
    assert phone.post("/api/health/ingest", json=export, headers={"X-Hearth-Key": "wrong"}).status_code == 401
    res = phone.post("/api/health/ingest", json=export, headers={"X-Hearth-Key": "k" * 40}).json()
    assert res["saved"] == 5 and "dietary_water" not in res["metrics"]

    # The same day sent again later in the day replaces it instead of adding up.
    export["data"]["metrics"][0]["data"][0]["qty"] = 11200
    phone.post("/api/health/ingest", json=export, headers={"Authorization": f"Bearer {'k' * 40}"})

    s = store.health_series("2026-10-01")
    assert s["step_count"] == [["2026-10-29", 11200.0, {}]]
    assert s["active_energy"][0][1] == 500.0  # kJ to kcal
    assert s["heart_rate"][0][2] == {"min": 48, "max": 150}
    assert s["sleep_analysis"][0][0] == "2026-10-29" and s["sleep_analysis"][0][2]["deep"] == 1.1

    here = TestClient(app, client=("127.0.0.1", 5000))
    h = here.get("/api/control").json()["health"]
    assert h["status"] == "ok" and "key" not in h
    assert here.get("/api/control/health/key").json()["key"] == "k" * 40
    assert phone.get("/api/control/health/key").status_code == 404


def test_imessage_thread_reads_without_reactions(tmp_path, monkeypatch):
    import sqlite3

    from hearth.control import messages

    db = tmp_path / "chat.db"
    c = sqlite3.connect(db)
    c.executescript("""
        CREATE TABLE chat (ROWID INTEGER PRIMARY KEY, display_name TEXT, chat_identifier TEXT);
        CREATE TABLE handle (ROWID INTEGER PRIMARY KEY, id TEXT);
        CREATE TABLE message (ROWID INTEGER PRIMARY KEY, text TEXT, attributedBody BLOB, is_from_me INT, date INT, handle_id INT,
                              cache_has_attachments INT, associated_message_type INT, item_type INT, is_read INT);
        CREATE TABLE chat_message_join (chat_id INT, message_id INT);
        INSERT INTO chat VALUES (1, '', '+351912345678');
        INSERT INTO handle VALUES (5, '+351912345678');
        INSERT INTO message VALUES (1, 'Dinner at 8?', NULL, 0, 800000000000000000, 5, 0, 0, 0, 1);
        INSERT INTO message VALUES (2, 'Yes!', NULL, 1, 800000060000000000, 0, 0, 0, 0, 1);
        INSERT INTO message VALUES (3, 'Loved “Yes!”', NULL, 0, 800000070000000000, 5, 0, 2000, 0, 1);
        INSERT INTO message VALUES (4, NULL, NULL, 0, 800000080000000000, 5, 1, 0, 0, 0);
        INSERT INTO chat_message_join VALUES (1, 1), (1, 2), (1, 3), (1, 4);
    """)
    c.commit()
    monkeypatch.setattr(messages, "CHAT_DB", db)
    monkeypatch.setattr(messages, "contact_names", lambda: {"912345678": "Amani"})

    t = messages.imessage_thread(1)
    assert t["title"] == "Amani" and t["reply"] == "imessage:+351912345678"
    assert [(m["from"], m["text"], m["mine"], m["attachment"]) for m in t["messages"]] == [
        ("Amani", "Dinner at 8?", False, False), ("", "Yes!", True, False), ("Amani", "", False, True)]

    assert messages._plain("<style>p{}</style><p>Hi&nbsp;there</p><p>Line&amp;two</p>") == "Hi there\nLine&two"


def test_morning_brief_is_for_this_mac_only(tmp_path):
    settings = Settings(host="127.0.0.1", port=0, tz=TZ, db_path=tmp_path / "t.db")
    app = create_app(settings, Store(settings.db_path), CalendarFeed([], TZ))
    here = TestClient(app, client=("127.0.0.1", 50000))
    assert here.get("/control/brief").status_code == 404  # none written yet
    (tmp_path / "brief.html").write_text("<p>Good morning</p>")
    assert "Good morning" in here.get("/control/brief").text
    assert TestClient(app, client=("192.168.1.20", 50000)).get("/control/brief").status_code == 404


def test_now_ms_never_repeats():
    from hearth.db import now_ms
    stamps = [now_ms() for _ in range(1000)]  # far faster than one per millisecond
    assert stamps == sorted(set(stamps))
