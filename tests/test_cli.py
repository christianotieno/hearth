from datetime import date
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from hearth.app import create_app
from hearth.calendar import CalendarFeed
from hearth.cli import Hearth, Oops, events_between, find, order_status, parser, run, wait_status
from hearth.config import Settings
from hearth.db import Store

TZ = ZoneInfo("Europe/Lisbon")
TODAY = date(2026, 11, 2)


@pytest.fixture
def h(tmp_path):
    settings = Settings(host="127.0.0.1", port=0, tz=TZ, db_path=tmp_path / "t.db")
    return Hearth(TestClient(create_app(settings, Store(settings.db_path), CalendarFeed([], TZ))), TODAY)


def cli(h, *argv):
    return run(h, parser().parse_args(argv))


def test_find_prefers_exact_then_unique_part():
    rows = [{"name": "Bins"}, {"name": "Bins recycling"}, {"name": "Change the bedsheets"}]
    assert find(rows, "bins", "name", "order")["name"] == "Bins"
    assert find(rows, "BED", "name", "order")["name"] == "Change the bedsheets"
    with pytest.raises(Oops, match="several"):
        find(rows, "in", "name", "order")
    with pytest.raises(Oops, match="No order"):
        find(rows, "plants", "name", "order")


def test_order_status_matches_the_page():
    assert order_status({"every": 7, "last": None}, TODAY)["state"] == "new"
    assert order_status({"every": 7, "last": "2026-10-24"}, TODAY) == {"state": "over", "left": -2, "label": "2 days over"}
    assert order_status({"every": 7, "last": "2026-10-26"}, TODAY)["label"] == "due today"
    assert order_status({"every": 10, "last": "2026-10-25"}, TODAY)["state"] == "soon"  # 2 left of 10
    assert order_status({"every": 10, "last": "2026-11-01"}, TODAY)["state"] == "ok"


def test_events_between_counts_all_day_end_as_exclusive():
    ev = [{"start": "2026-11-01", "end": "2026-11-02", "allDay": True},          # yesterday only
          {"start": "2026-11-02T09:00:00+00:00", "end": "2026-11-02T10:00:00+00:00", "allDay": False},
          {"start": "2026-10-31", "end": "2026-11-04", "allDay": True}]          # spans today
    assert events_between(ev, TODAY, TODAY) == ev[1:]


def test_done_attributes_to_the_only_person(h):
    me = h.call("POST", "/api/members", {"name": "Christian"})
    cli(h, "order", "Water", "the", "plants", "--every", "3")
    assert "Done: Water the plants" in cli(h, "done", "plants")
    r = h.state()["rhythms"][0]
    assert r["last"] == "2026-11-02" and r["last_by"] == me["id"]


def test_done_needs_by_to_attribute_when_several_people(h):
    h.call("POST", "/api/members", {"name": "Christian"})
    amani = h.call("POST", "/api/members", {"name": "Amani"})
    cli(h, "order", "Bins", "--every", "7")
    cli(h, "done", "bins")
    assert h.state()["rhythms"][0]["last_by"] is None
    cli(h, "done", "bins", "--by", "ama")
    assert h.state()["rhythms"][0]["last_by"] == amani["id"]


def test_supply_run(h):
    cli(h, "buy", "Milk", "Orange juice")
    cli(h, "got", "milk")
    assert cli(h, "supply") == "  Orange juice"
    assert "Supply run\n  Orange juice" in cli(h, "brief")


def test_wait_status_matches_the_page():
    assert wait_status({"chase": None}, TODAY)["label"] == "no chase date"
    assert wait_status({"chase": "2026-11-01"}, TODAY) == {"state": "over", "left": -1, "label": "chase now"}
    assert wait_status({"chase": "2026-11-02"}, TODAY)["state"] == "over"
    assert wait_status({"chase": "2026-11-04"}, TODAY)["state"] == "soon"
    assert wait_status({"chase": "2026-11-09"}, TODAY) == {"state": "ok", "left": 7, "label": "chase in 7 days"}


def test_waiting_on_lifecycle(h):
    assert "Waiting on Cláudia: Reply about the mortgage (chase 2026-11-09)" == cli(h, "wait", "Reply", "about", "the", "mortgage", "--on", "Cláudia")
    cli(h, "wait", "Legalised police certificate", "--on", "Embassy in Nairobi", "--chase", "0")
    assert cli(h, "waiting") == ("  chase in 7 days  Cláudia: Reply about the mortgage · 0d\n"
                                 "  no chase date    Embassy in Nairobi: Legalised police certificate · 0d")
    assert "Nudged Cláudia: checking again 2026-11-09" == cli(h, "nudged", "mortgage")
    assert "Waiting on\n  chase in 7 days" in cli(h, "brief")
    assert cli(h, "heard", "embassy").startswith("Heard back: Embassy in Nairobi")
    assert [w["who"] for w in h.state()["waits"]] == ["Cláudia"]
