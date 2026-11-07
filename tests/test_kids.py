from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from hearth import kids
from hearth.app import create_app
from hearth.calendar import CalendarFeed
from hearth.config import Settings
from hearth.db import Store

TZ = ZoneInfo("Europe/Lisbon")


@pytest.fixture
def client(tmp_path):
    settings = Settings(host="127.0.0.1", port=0, tz=TZ, db_path=tmp_path / "t.db")
    return TestClient(create_app(settings, Store(settings.db_path), CalendarFeed([], TZ)))


def test_zscores_match_the_who_tables():
    # WHO weight-for-age, boys at 2 months: -2 SD 4.3 kg, median 5.6 kg, +2 SD 7.1 kg.
    l, m, s = kids.lms("weight", "boy", 61)
    assert [round(kids.at_z(l, m, s, z), 1) for z in (-2, 0, 2)] == [4.3, 5.6, 7.1]
    assert kids.pct_label(kids.zscore("weight", "boy", 61, 5.8)) == "63rd percentile"
    assert round(kids.zscore("weight", "boy", 0, 3.3464), 3) == 0      # birth median
    assert round(kids.zscore("length", "girl", 365, 74.0), 1) == 0.0   # girls' length median at 1 year
    assert kids.zscore("weight", "boy", 61, 9.5) > 3                    # far out, but still finite


def test_ages_read_like_people_say_them():
    born = date(2026, 9, 3)
    assert kids.age_text(born, date(2026, 9, 13)) == "10 days"
    assert kids.age_text(born, date(2026, 10, 20)) == "6 weeks"
    assert kids.age_text(born, date(2026, 11, 12)) == "2 months, 1 week"
    assert kids.age_text(born, date(2027, 11, 3)) == "14 months"
    assert kids.age_text(born, date(2029, 1, 1)) == "2 years, 3 months"
    assert kids.add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)


def test_care_asks_about_the_past_and_flags_whats_due():
    today = date(2026, 11, 7)
    kid = {"id": "g", "born": "2026-09-03", "sex": "boy", "at": int(datetime(2026, 11, 7).timestamp() * 1000)}
    care = {c["code"]: c for c in kids.care(kid, [], today)}
    assert care["visit-1m"]["state"] == "check"     # from before Hearth knew him: ask, don't nag
    assert care["shots-2m"]["state"] == "due"       # due 3 Nov
    assert care["shots-4m"]["state"] == "later"
    done = kids.care(kid, [{"id": "x", "code": "shots-2m", "name": "", "day": "2026-11-04"},
                           {"id": "y", "code": None, "name": "RSV antibody", "day": "2026-09-04"}], today)
    assert {c["name"]: c["label"] for c in done}["2-month vaccines"] == "Done 2026-11-04"
    assert {c["name"]: c["kind"] for c in done}["RSV antibody"] == "extra"


def test_notes_flag_a_big_drop_but_not_the_newborn_dip():
    kid = {"born": "2026-01-01", "sex": "boy"}
    rows = [{"id": str(i), "day": d, "weight": w, "length": None, "head": None, "note": "", "at": i}
            for i, (d, w) in enumerate([("2026-01-01", 3.6), ("2026-01-05", 3.3), ("2026-02-01", 4.9), ("2026-04-01", 5.4)])]
    pts = kids.points(kid, rows)["weight"]
    notes = kids.notes("weight", pts)
    assert len(notes) == 1 and "dropped about two percentile lines since 2026-02-01" in notes[0]
    assert kids.notes("weight", pts[:3]) == []      # the first-week dip says nothing


def test_milestones_by_age_with_pronouns_and_focus():
    girl = {"born": "2026-09-03", "sex": "girl"}
    marks = kids.milestones(girl, [{"id": "a", "code": "2m-looks-at-your-face", "day": "2026-09-20"}], date(2026, 11, 7))
    assert marks["focus"] == 2
    two = marks["checkpoints"][0]
    assert two["reached"] and two["seen"] == 1 and two["total"] == 11
    assert "Smiles when you talk to or smile at her" in [i["text"] for i in two["items"]]
    assert next(i for i in two["items"] if i["code"] == "2m-looks-at-your-face")["seen"]["age"] == 17
    assert not marks["checkpoints"][1]["reached"] and marks["checkpoints"][1]["play"]
    assert kids.milestones(girl, [], date(2026, 12, 20))["focus"] == 4


def test_prep_collects_what_to_bring():
    kid = {"id": "g", "born": "2026-09-03", "sex": "boy", "at": int(datetime(2026, 9, 4).timestamp() * 1000)}
    today = date(2026, 11, 7)
    care = kids.care(kid, [{"id": "v", "code": "visit-1m", "name": "", "day": "2026-10-05"}], today)
    firsts = [{"id": "1", "code": None, "text": "First bath he enjoyed", "day": "2026-10-20", "at": 1},
              {"id": "2", "code": None, "text": "Hiccups", "day": "2026-09-10", "at": 2}]
    marks = kids.milestones(kid, firsts, today)
    growth = {"weight": {"unit": "kg", "latest": {"value": 5.8, "label": "61st percentile", "day": "2026-11-06"}},
              "length": {"unit": "cm", "latest": None}}
    p = kids.prep(kid, care, firsts, [{"id": "q", "text": "Vitamin D?", "asked": None}], growth, marks, today)
    assert p["visit"] == "2-month check-up" and p["since"] == "2026-10-05"
    assert [f["text"] for f in p["seen"]] == ["First bath he enjoyed"]
    assert len(p["not_seen"]) == 11 and p["growth"] == ["Weight 5.8 kg, 61st percentile (2026-11-06)"]
    assert [q["text"] for q in p["questions"]] == ["Vitamin D?"]


def test_child_lifecycle(client):
    today = datetime.now(TZ).date()
    born = (today - timedelta(days=70)).isoformat()
    g = client.post("/api/kids", json={"name": "Gabriel", "born": born, "sex": "boy"}).json()
    assert client.post("/api/kids", json={"name": "X", "born": born, "sex": "other"}).status_code == 422

    m = client.post(f"/api/kids/{g['id']}/growth", json={"weight": 5.8, "length": 58.5}).json()
    assert m["day"] == today.isoformat() and m["head"] is None
    assert client.post(f"/api/kids/{g['id']}/growth", json={"note": "nothing"}).status_code == 422
    assert client.post(f"/api/kids/{g['id']}/growth", json={"weight": 4, "day": "2020-01-01"}).status_code == 422

    client.put(f"/api/kids/{g['id']}/care/shots-2m", json={})
    caught = client.post(f"/api/kids/{g['id']}/care/catch-up").json()["done"]
    assert "visit-1m" in caught and "shots-2m" not in caught
    client.post(f"/api/kids/{g['id']}/care", json={"name": "RSV antibody", "day": born})
    client.post(f"/api/kids/{g['id']}/firsts", json={"text": "First smile"})
    seen = client.post(f"/api/kids/{g['id']}/firsts", json={"code": "2m-holds-head-up-when-on-tummy"}).json()
    assert seen["text"] == "Holds head up when on tummy"
    again = client.post(f"/api/kids/{g['id']}/firsts", json={"code": seen["code"], "day": born}).json()
    assert again["id"] == seen["id"] and again["day"] == born           # one tick per milestone; the day moves
    typed = client.post(f"/api/kids/{g['id']}/firsts", json={"text": "looks at your face"}).json()
    assert typed["code"] == "2m-looks-at-your-face"                    # typed by hand, ticked on the list too
    assert client.post(f"/api/kids/{g['id']}/firsts", json={"code": "nope"}).status_code == 404
    q = client.post(f"/api/kids/{g['id']}/questions", json={"text": "How much tummy time?"}).json()
    assert client.put(f"/api/kids/{g['id']}/care/nonsense", json={}).status_code == 404

    snap = client.get("/api/kids").json()["kids"][0]
    assert snap["name"] == "Gabriel" and snap["age_text"].startswith("2 months")
    assert snap["growth"]["weight"]["latest"]["label"].endswith("percentile")
    assert snap["growth"]["head"]["latest"] is None and len(snap["growth"]["weight"]["curves"]) == 5
    care = {c["code"]: c for c in snap["care"] if c["code"]}
    assert care["shots-2m"]["label"] == f"Done {today.isoformat()}" and care["visit-1m"]["label"] == "Done"
    assert {f["text"] for f in snap["firsts"]} == {"First smile", "Holds head up when on tummy", "Looks at your face"}
    assert snap["milestones"]["checkpoints"][0]["seen"] == 2
    assert snap["prep"]["visit"] == "2-month check-up" and [x["text"] for x in snap["prep"]["questions"]] == ["How much tummy time?"]
    client.patch(f"/api/questions/{q['id']}", json={"asked": today.isoformat()})
    assert client.get("/api/kids").json()["kids"][0]["prep"]["questions"] == []

    # Undo a tick and a measurement.
    client.delete(f"/api/care/{care['shots-2m']['id']}")
    snap = client.get("/api/kids").json()["kids"][0]
    assert {c["code"]: c for c in snap["care"] if c["code"]}["shots-2m"]["state"] == "due"
    client.delete(f"/api/growth/{m['id']}")
    assert client.get("/api/kids").json()["kids"][0]["measurements"] == []
