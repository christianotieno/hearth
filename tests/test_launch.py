from datetime import date
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from hearth.app import create_app
from hearth.calendar import CalendarFeed
from hearth.cli import Hearth, parser, run
from hearth.config import Settings
from hearth.db import Store
from hearth.launch import gate_status, goal_status

TZ = ZoneInfo("Europe/Lisbon")
GOAL = {"target": 12, "unit": "chapters", "start": "2026-11-01", "due": "2027-01-24"}  # 84 days, 12 weeks


def test_goal_status_against_a_steady_pace():
    # Six weeks in, a steady pace would be at 6 of 12.
    on = goal_status(GOAL, 6, date(2026, 12, 13))
    assert on["state"] == "ok" and on["label"] == "On pace: 1/week"
    behind = goal_status(GOAL, 4, date(2026, 12, 13))
    assert behind["state"] == "behind" and behind["label"] == "Behind: 2/week to catch up"  # 8 left in 6 weeks
    assert goal_status(GOAL, 12, date(2026, 12, 13))["state"] == "done"
    assert goal_status(GOAL, 0, date(2026, 11, 1))["state"] == "ok"  # day one: nothing expected yet
    assert goal_status({**GOAL, "target": 60, "start": "2027-02-01", "due": "2027-04-26"}, 0, date(2026, 11, 6))["label"] == \
        "Starts 1 Feb: 5/week"
    late = goal_status(GOAL, 10, date(2027, 2, 1))
    assert late["state"] == "over" and late["label"] == "Past due: 2 chapters to go"


def test_gate_status():
    today = date(2027, 6, 10)
    assert gate_status({"done": "2027-05-01", "due": "2027-06-03"}, today) == "done"
    assert gate_status({"done": None, "due": "2027-06-03"}, today) == "over"
    assert gate_status({"done": None, "due": None}, today) == "open"


@pytest.fixture
def app(tmp_path):
    settings = Settings(host="127.0.0.1", port=0, tz=TZ, db_path=tmp_path / "t.db")
    return create_app(settings, Store(settings.db_path), CalendarFeed([], TZ))


@pytest.fixture
def here(app):
    return TestClient(app, client=("127.0.0.1", 50000))


def test_launch_is_only_for_this_mac(app):
    away = TestClient(app, client=("192.168.1.20", 50000))
    assert away.get("/api/launch").status_code == 404
    assert away.post("/api/launch/goals", json={"name": "x", "unit": "y", "target": 1, "due": "2030-01-01"}).status_code == 404


def test_goal_log_and_undo(here):
    g = here.post("/api/launch/goals", json={"name": "Finish DDIA", "unit": "chapters", "target": 12,
                                             "start": "2026-11-01", "due": "2027-01-31"}).json()
    one = here.post(f"/api/launch/goals/{g['id']}/log", json={"amount": 2, "note": "ch 1-2"}).json()
    here.post(f"/api/launch/goals/{g['id']}/log", json={"amount": 1, "day": "2026-01-05"})
    st = here.get("/api/launch").json()["goals"][0]
    assert st["progress"] == 3 and st["week"] == 2 and st["status"]["state"] in ("ok", "behind")
    assert [r["note"] for r in here.get(f"/api/launch/goals/{g['id']}/log").json()] == ["ch 1-2", ""]

    here.delete(f"/api/launch/log/{one['id']}")  # undo
    assert here.get("/api/launch").json()["goals"][0]["progress"] == 1

    assert here.post(f"/api/launch/goals/{g['id']}/log", json={"amount": 0}).status_code == 422
    assert here.post("/api/launch/goals/nope/log", json={"amount": 1}).status_code == 404
    assert here.post("/api/launch/goals", json={"name": "x", "unit": "y", "target": 1, "start": "2027-01-01",
                                                "due": "2026-12-01"}).status_code == 422

    here.delete(f"/api/launch/goals/{g['id']}")
    assert here.get("/api/launch").json()["goals"] == []
    assert here.get(f"/api/launch/goals/{g['id']}/log").status_code == 404


def test_gates(here):
    pr = here.post("/api/launch/gates", json={"name": "PR granted", "due": "2027-06-03"}).json()
    here.post("/api/launch/gates", json={"name": "Old check", "due": "2020-01-01"})
    gates = here.get("/api/launch").json()["gates"]
    assert [g["state"] for g in gates] == ["over", "open"]
    here.patch(f"/api/launch/gates/{pr['id']}", json={"done": "2027-05-20"})
    gates = here.get("/api/launch").json()["gates"]
    assert gates[-1]["name"] == "PR granted" and gates[-1]["state"] == "done"  # passed gates go last


def test_cli(here):
    h = Hearth(here, date(2026, 11, 6))
    cli = lambda *argv: run(h, parser().parse_args(argv))
    assert cli("goal", "Finish", "DDIA", "--target", "12", "--unit", "chapters", "--due", "2027-01-31") == \
        "Goal: Finish DDIA, 12 chapters by 2027-01-31"
    assert cli("log", "ddia", "2", "--note", "ch 1-2") == "Logged +2 chapters: Finish DDIA"
    assert cli("log", "ddia") == "Logged +1 chapters: Finish DDIA"
    cli("gate", "PR", "granted", "--due", "2027-06-03")
    out = cli("launch")
    assert "Finish DDIA: 3 / 12 chapters · by 2027-01-31" in out and "[ ] PR granted · by 2027-06-03" in out
    assert cli("passed", "pr").startswith("Passed: PR granted")
