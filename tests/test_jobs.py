from datetime import date
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from hearth.app import create_app
from hearth.calendar import CalendarFeed
from hearth.cli import Hearth, Oops, parser, run
from hearth.config import Settings
from hearth.db import Store
from hearth.jobs import job_status

TZ = ZoneInfo("Europe/Lisbon")
TODAY = date(2026, 11, 14)  # a Saturday
JOB = {"state": "open", "next_day": None, "touched": "2026-11-10"}


def test_job_status():
    assert job_status({**JOB, "state": "closed"}, TODAY)["state"] == "closed"
    assert job_status({**JOB, "state": "offer"}, TODAY)["label"] == "Offer"
    assert job_status({**JOB, "next_day": "2026-11-14"}, TODAY)["label"] == "Today"
    assert job_status({**JOB, "next_day": "2026-11-15"}, TODAY)["label"] == "Tomorrow"
    assert job_status({**JOB, "next_day": "2026-11-20"}, TODAY) == {"state": "soon", "label": "In 6 days"}
    assert job_status({**JOB, "next_day": "2026-12-01"}, TODAY) == {"state": "ok", "label": "1 Dec"}
    assert job_status({**JOB, "next_day": "2026-11-06"}, TODAY) == {"state": "over", "label": "Was 6 Nov: update it"}
    assert job_status(JOB, TODAY) == {"state": "ok", "label": "Waiting"}
    assert job_status({**JOB, "touched": "2026-10-20"}, TODAY) == {"state": "stale", "label": "Quiet 25 days"}


@pytest.fixture
def app(tmp_path):
    settings = Settings(host="127.0.0.1", port=0, tz=TZ, db_path=tmp_path / "t.db")
    return create_app(settings, Store(settings.db_path), CalendarFeed([], TZ))


@pytest.fixture
def h(app):
    return Hearth(TestClient(app, client=("127.0.0.1", 50000)), TODAY)


def cli(h, *argv):
    return run(h, parser().parse_args(argv))


def test_jobs_and_review_are_only_for_this_mac(app):
    away = TestClient(app, client=("192.168.1.20", 50000))
    assert away.get("/api/jobs").status_code == 404
    assert away.post("/api/jobs", json={"company": "x"}).status_code == 404
    assert away.get("/api/review").status_code == 404


def test_track_a_process_from_the_cli(h):
    out = cli(h, "apply", "Condukt", "--stage", "Interview booked", "--next", "Python code review", "--on", "2026-11-20",
              "--day", "2026-10-30")
    assert out == "Tracking Condukt: Interview booked, next Python code review on 2026-11-20"
    cli(h, "apply", "Mode", "Mobile", "--role", "Sr. Backend Engineer", "--stage", "Recruiter call", "--day", "2026-11-02")
    listing = cli(h, "jobs")
    assert "In 6 days" in listing and "Condukt: Interview booked → Python code review" in listing
    assert "Mode Mobile (Sr. Backend Engineer)" in listing

    assert cli(h, "job", "mode", "--stage", "Tech screen", "--next", "Live coding", "--on", "2026-11-24") == \
        "Mode Mobile: Tech screen, next Live coding on 2026-11-24"
    mode = h.find_job("mode")
    assert mode["touched"] == date.today().isoformat()  # the server stamps the day it moved
    assert cli(h, "job", "mode", "--on", "none").startswith("Mode Mobile: Tech screen")
    assert h.find_job("mode")["next_day"] is None
    assert cli(h, "job", "mode") == "Checked in: Mode Mobile"

    assert cli(h, "closed", "condukt", "--note", "Went with someone local") == "Closed: Condukt"
    assert "Condukt" not in cli(h, "jobs") and "Condukt" in cli(h, "jobs", "--all")
    with pytest.raises(Oops, match="No job"):
        cli(h, "job", "condukt", "--stage", "x")  # closed processes are out of the way
    assert cli(h, "offer", "mode") == "Offer from Mode Mobile!"
    assert h.find_job("mode")["status"]["label"] == "Offer"


def test_review_gathers_what_needs_a_look(h):
    h.call("POST", "/api/waits", {"text": "Birth certificate", "who": "Embassy", "since": "2026-09-28", "chase": "2026-11-09"})
    h.call("POST", "/api/waits", {"text": "Refund", "who": "AlgoMonster", "since": "2026-11-13", "chase": "2099-01-01"})
    h.call("POST", "/api/rhythms", {"name": "Easy run", "every": 2, "last": "2026-01-01"})
    h.call("POST", "/api/jobs", {"company": "Ebury", "applied": "2026-10-01"})  # touched then: stale by now
    h.call("POST", "/api/jobs", {"company": "Fresh", "applied": date.today().isoformat()})
    old = h.call("POST", "/api/jobs", {"company": "Coverflex", "applied": "2026-10-01"})
    h.call("PATCH", f"/api/jobs/{old['id']}", {"state": "closed"})
    h.call("POST", "/api/launch/gates", {"name": "PR filed", "due": "2026-11-01"})
    r = h.review()
    assert [c["who"] for c in r["chase"]] == ["Embassy"]
    assert [o["name"] for o in r["orders"]] == ["Easy run"]
    assert [u["label"] for u in r["jobs"]["update"]] == ["Ebury"]
    assert "Fresh" in r["jobs"]["applied"]
    assert r["jobs"]["closed"] == ["Coverflex"] and r["jobs"]["moved"] == []
    assert r["gates"][0]["late"] is True
    assert r["needs"] >= 4
    text = cli(h, "review")
    assert "Embassy: Birth certificate" in text and "Update: Ebury" in text and "Overdue 2026-11-01  PR filed" in text
