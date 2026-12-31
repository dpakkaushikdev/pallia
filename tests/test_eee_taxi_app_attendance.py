"""Attendance in this app, run beside Truein (the user, 20 Dec 2026): the branch master with its geofence, the
roster of shifts, a driver's punch on his own phone with a selfie, and HR's month of our punches."""
import io
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.database import SessionLocal, init_db
from app.models import EeeTaxiAppPunch, EeeTaxiBranch, EeeTaxiShift, User, UserRole
from app.services import eee_taxi_app_attendance as att
from app.services import eee_user_groups
from app.services.auth import get_password_hash
from app.services.eee_taxi_driver_sync import IST_OFFSET
from app.services.eee_taxi_drivers import DriverRow, save_driver_rows
from app.utils.clock import utcnow

DRIVER = DriverRow(driver_id="a1", name="Punch Driver", truein_id="EEED/VK/9701", mobile="9000009701", status="Active",
                   department="ETS", shift="ETS MORNING 8AM", category="12 hours", email="punch9701@example.com")
NIGHT = DriverRow(driver_id="a2", name="Night Driver", truein_id="EEED/VK/9702", mobile="9000009702", status="Active",
                  department="ADHOC", shift="NIGHT 8PM", category="15 hours")
ME, MASTER, HR = "/api/eee-taxi/me", "/api/eee-taxi/attendance-master", "/api/eee-taxi/hr/app-punches"
HUB = (28.5245, 77.1855)          # Vasant Kunj
FAR = (28.4595, 77.0266)          # Gurgaon, 20 km away


def _jpeg() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (40, 40), (200, 120, 60)).save(out, format="JPEG")
    return out.getvalue()


def _user(db, email, role=UserRole.USER, permissions=("eee_taxi",), **more):
    db.query(User).filter(User.email == email).delete()
    db.add(User(email=email, hashed_password=get_password_hash("Password123"), role=role, is_active=True, permissions=list(permissions), **more))


@pytest.fixture()
def db():
    init_db()
    with SessionLocal() as session:
        for model in (EeeTaxiAppPunch, EeeTaxiBranch, EeeTaxiShift):
            session.query(model).delete()
        session.query(User).filter(User.email.like("punch-%@test.com") | (User.email == "punch9701@example.com")).delete(synchronize_session=False)
        save_driver_rows(session, [DRIVER, NIGHT], "test")
        eee_user_groups.seed(session)
        driver_type = next((g for g in eee_user_groups.all_groups(session) if g.name == "Driver"), None)   # the driver is of the Driver type, as on live
        _user(session, "punch-admin@test.com", UserRole.ADMIN, ("eee_taxi", "eee_hr"))
        _user(session, "punch-hr@test.com", UserRole.USER, ("eee_taxi", "eee_hr", "r:hr.attendance=s"))
        _user(session, "punch-staff@test.com", UserRole.USER, ("eee_taxi", "r:masters.attendance=s"))
        _user(session, "punch9701@example.com", UserRole.USER, ("eee_taxi",) + ((f"g:{driver_type.id}",) if driver_type else ()),
              driver_id=DRIVER.truein_id, driver_password="Password123", full_name=DRIVER.name)
        session.commit()
        yield session
        session.rollback()
        for model in (EeeTaxiAppPunch, EeeTaxiBranch, EeeTaxiShift):
            session.query(model).delete()
        session.query(User).filter(User.email.like("punch-%@test.com") | (User.email == "punch9701@example.com")).delete(synchronize_session=False)
        session.commit()


def _login(client, email):
    reply = client.post("/api/auth/login", json={"email": email, "password": "Password123"})
    assert reply.status_code == 200, reply.text
    return {"Authorization": f"Bearer {reply.json()['access_token']}"}


def _branches(client, headers, *names_and_spots):
    body = {"branches": [{"name": name, "spots": spots} for name, spots in names_and_spots]}
    return client.put(f"{MASTER}/branches", json=body, headers=headers)


def _punch(client, headers, kind, where=HUB, accuracy=15, device_at="", selfie=True):
    data = {"kind": kind, "device_at": device_at}
    if where:
        data.update({"lat": str(where[0]), "lng": str(where[1]), "accuracy_m": str(accuracy)})
    files = {"selfie": ("me.jpg", _jpeg(), "image/jpeg")} if selfie else {}
    return client.post(f"{ME}/punch", data=data, files=files, headers=headers)


# ---- the geofence and the branch master ----

def test_the_distance_on_the_ground_and_a_branchs_two_locations(db):
    assert 16_000 < att.distance_m(*HUB, *FAR) < 18_000     # Vasant Kunj to Gurgaon, as the crow flies
    assert att.distance_m(*HUB, *HUB) == 0
    with TestClient(app_for(db)) as client:
        admin = _login(client, "punch-admin@test.com")
        got = _branches(client, admin, ("Vasant Kunj", [{"label": "Office", "lat": HUB[0], "lng": HUB[1], "radius_m": 120},
                                                       {"label": "Hub", "lat": HUB[0] + 0.002, "lng": HUB[1], "radius_m": 300}]),
                        ("Carterpuri", []))
        assert got.status_code == 200, got.text
        names = {b["name"]: b for b in got.json()["branches"]}
        assert [s["label"] for s in names["Vasant Kunj"]["spots"]] == ["Office", "Hub"] and names["Carterpuri"]["spots"] == []
        # Three locations, a point off the map, a radius too small, a name twice: each refused with its reason.
        three = [{"lat": HUB[0], "lng": HUB[1]}] * 3
        assert _branches(client, admin, ("Vasant Kunj", three)).status_code == 422
        assert "map" in _branches(client, admin, ("Vasant Kunj", [{"lat": 0, "lng": 0}])).json()["detail"]
        assert "metres" in _branches(client, admin, ("Vasant Kunj", [{"lat": 28.5, "lng": 77.1, "radius_m": 5}])).json()["detail"]
        assert "twice" in _branches(client, admin, ("VK", []), ("vk", [])).json()["detail"]
        # See reads the master and cannot change it; a user with no right on the page is refused.
        staff = _login(client, "punch-staff@test.com")
        assert client.get(MASTER, headers=staff).status_code == 200
        assert _branches(client, staff, ("X", [])).status_code == 403
        hr = _login(client, "punch-hr@test.com")
        assert client.get(MASTER, headers=hr).status_code == 403


def test_the_roster_starts_as_what_truein_holds_and_is_kept_here(db):
    with TestClient(app_for(db)) as client:
        admin = _login(client, "punch-admin@test.com")
        shifts = {s["name"]: s for s in client.get(MASTER, headers=admin).json()["shifts"]}
        assert shifts["ETS MORNING 8AM"]["hours"] == 12 and shifts["ETS MORNING 8AM"]["weekly_offs"] == 4
        assert shifts["NIGHT 8PM"]["hours"] == 15 and shifts["NIGHT 8PM"]["weekly_offs"] == 8
        assert shifts["NIGHT 8PM"]["start"] == ""      # Truein's name says 8PM, but a time is typed here, not guessed
        kept = [{**shifts["NIGHT 8PM"], "start": "20:00", "end": "08:00"}, {"name": "11 hour day", "hours": 11}]
        got = client.put(f"{MASTER}/shifts", json={"shifts": kept}, headers=admin)
        assert got.status_code == 200, got.text
        names = {s["name"]: s for s in got.json()["shifts"]}
        assert set(names) == {"NIGHT 8PM", "11 hour day"}          # the one left out is gone
        assert (names["NIGHT 8PM"]["start"], names["11 hour day"]["weekly_offs"]) == ("20:00", 4)
        assert "08:00" in client.put(f"{MASTER}/shifts", json={"shifts": [{"name": "x", "hours": 12, "start": "8"}]}, headers=admin).json()["detail"]
        assert client.get(MASTER, headers=admin).json()["shifts"][0]["name"] == "NIGHT 8PM"   # seeded once, not again


# ---- the driver's punch ----

def test_a_driver_punches_in_and_out_within_the_geofence_with_a_selfie(db):
    with TestClient(app_for(db)) as client:
        admin = _login(client, "punch-admin@test.com")
        _branches(client, admin, ("Vasant Kunj", [{"label": "Hub", "lat": HUB[0], "lng": HUB[1], "radius_m": 150}]))
        me = _login(client, "punch9701@example.com")
        assert client.get(f"{ME}/punch/today", headers=me).json()["open"] is False

        # Out before In, no selfie, a selfie that is not a picture: refused with the reason.
        assert "Punch in first" in _punch(client, me, "out").json()["detail"]
        assert _punch(client, me, "in", selfie=False).status_code == 422
        bad = client.post(f"{ME}/punch", data={"kind": "in"}, files={"selfie": ("x.txt", b"hello", "text/plain")}, headers=me)
        assert bad.status_code in (400, 422)       # validate_file says what it is not

        got = _punch(client, me, "in", accuracy=20)
        assert got.status_code == 200, got.text
        first = got.json()["punch"]
        assert (first["kind"], first["within"], first["branch"], first["spot"], first["has_selfie"]) == ("in", True, "Vasant Kunj", "Hub", True)
        assert first["distance_m"] == 0 and first["late"] is False and first["note"] == ""
        assert got.json()["today"]["open"] is True and got.json()["today"]["in"]["id"] == first["id"]
        assert "already" in _punch(client, me, "in").json()["detail"]     # an In on an In

        # His own selfie comes back to him; the home carries today's punch.
        selfie = client.get(f"{ME}/punch/{first['id']}/selfie", headers=me)
        assert selfie.status_code == 200 and selfie.headers["content-type"].startswith("image/")
        assert client.get(f"{ME}/home", headers=me).json()["app_today"]["in"]["time"] == first["time"]

        # Out, 300 m away with a phone sure to 10 m: outside the 150 m, kept and marked, not refused.
        got = _punch(client, me, "out", where=(HUB[0] + 0.0027, HUB[1]), accuracy=10)
        assert got.status_code == 200, got.text
        out = got.json()["punch"]
        assert out["kind"] == "out" and out["within"] is False and 280 < out["distance_m"] < 320 and "outside" in out["note"]
        assert got.json()["today"]["open"] is False and got.json()["today"]["out"]["id"] == out["id"]

        # A punch the phone kept for an hour and sent later is marked late; one with no position says so.
        hour_ago = (utcnow() - timedelta(hours=1)).isoformat() + "Z"
        late = _punch(client, me, "in", device_at=hour_ago).json()["punch"]
        assert late["late"] is True and late["device_time"] != late["time"]
        nowhere = _punch(client, me, "out", where=None).json()["punch"]
        assert nowhere["within"] is False and "No position" in nowhere["note"]

        # Nobody but a driver's login punches; another driver's selfie is nobody else's.
        assert _punch(client, admin, "in").status_code == 403
        assert client.get(f"{ME}/punch/{first['id']}/selfie", headers=admin).status_code == 403


def test_a_night_out_after_midnight_closes_its_in_and_a_punch_counts_everywhere_with_no_branch_set(db):
    # No branch location yet: a punch counts wherever it was made, and says why.
    row = att.punch(db, NIGHT, "in", *FAR, 30, None, now=utcnow())
    assert row.within is True and "No branch location" in row.note
    db.flush()
    # An In at 21:00 India time and an Out at 05:30 the next morning belong to the same day.
    evening = datetime(2026, 12, 10, 21, 0) - IST_OFFSET
    morning = datetime(2026, 12, 11, 5, 30) - IST_OFFSET
    db.query(EeeTaxiAppPunch).delete()
    first = att.punch(db, NIGHT, "in", *HUB, 20, None, now=evening)
    second = att.punch(db, NIGHT, "out", *HUB, 20, None, now=morning)
    assert first.day.isoformat() == "2026-12-10" and second.day.isoformat() == "2026-12-10"
    today = att.today_of(db, NIGHT, now=morning + timedelta(minutes=5))
    assert today["day"] == "2026-12-10" and today["open"] is False and today["in"]["time"] == "21:00" and today["out"]["time"] == "05:30"
    with pytest.raises(ValueError):
        att.punch(db, NIGHT, "out", *HUB, 20, None, now=morning + timedelta(minutes=10))   # nothing open any more


# ---- HR: the month beside Truein ----

def test_hr_reads_the_months_app_punches_one_a_driver_a_day(db):
    with TestClient(app_for(db)) as client:
        admin = _login(client, "punch-admin@test.com")
        _branches(client, admin, ("Vasant Kunj", [{"label": "Hub", "lat": HUB[0], "lng": HUB[1], "radius_m": 150}]))
        me = _login(client, "punch9701@example.com")
        _punch(client, me, "in")
        _punch(client, me, "out", where=FAR)
        month = (utcnow() + IST_OFFSET).strftime("%Y-%m")
        hr = _login(client, "punch-hr@test.com")
        body = client.get(f"{HR}?month={month}", headers=hr).json()
        key = "EEEDVK9701"                          # id_key: no case, no punctuation
        assert body["punches"] == 2 and body["geofence"] is True and body["names"][key] == DRIVER.name
        (day, cell), = body["rows"][key].items()
        assert cell["in"]["within"] is True and cell["out"]["within"] is False and cell["outside"] == 1 and cell["extra"] == 0
        # The selfie's small picture for the list, the full one on a click; a user with no HR right is refused.
        assert client.get(f"{HR}/{cell['in']['id']}/thumb", headers=hr).status_code == 200
        assert client.get(f"{HR}/{cell['in']['id']}/selfie", headers=hr).headers["cache-control"] == "private, no-store"
        staff = _login(client, "punch-staff@test.com")
        assert client.get(f"{HR}?month={month}", headers=staff).status_code == 403
        assert client.get(f"{HR}?month=2099-01", headers=hr).status_code == 400


def app_for(db):
    from app.main import app
    return app


# ---- HR corrects, adds and removes, each with a reason (21 Dec 2026) ----

def test_hr_corrects_a_punch_and_the_original_stays(db):
    with TestClient(app_for(db)) as client:
        admin = _login(client, "punch-admin@test.com")
        me = _login(client, "punch9701@example.com")
        first = _punch(client, me, "in").json()["punch"]
        month = (utcnow() + IST_OFFSET).strftime("%Y-%m")
        hr = _login(client, "punch-hr@test.com")        # See only: reads, cannot change
        assert client.put(f"{HR}/{first['id']}", json={"time": "07:45", "reason": "Guard saw him in at 7:45"}, headers=hr).status_code == 403

        assert "why" in client.put(f"{HR}/{first['id']}", json={"time": "07:45", "reason": ""}, headers=admin).json()["detail"].lower()
        assert "HH:MM" in client.put(f"{HR}/{first['id']}", json={"time": "7.45", "reason": "typed wrong"}, headers=admin).json()["detail"]
        got = client.put(f"{HR}/{first['id']}", json={"time": "07:45", "reason": "Guard saw him in at 7:45"}, headers=admin)
        assert got.status_code == 200, got.text
        fixed = got.json()["punch"]
        assert (fixed["time"], fixed["original_time"], fixed["edited_by"], fixed["edit_reason"]) == ("07:45", first["time"], "punch-admin@test.com", "Guard saw him in at 7:45")
        # Corrected again: the first original is the one kept.
        again = client.put(f"{HR}/{first['id']}", json={"time": "07:50", "reason": "7:50 on the gate log"}, headers=admin).json()["punch"]
        assert (again["time"], again["original_time"]) == ("07:50", first["time"])
        # The driver sees the corrected time and that it was HR's doing; HR's month shows what it was.
        today = client.get(f"{ME}/punch/today", headers=me).json()
        assert today["in"]["time"] == "07:50" and today["in"]["edited_by"] == "punch-admin@test.com"
        cell = next(iter(client.get(f"{HR}?month={month}", headers=hr).json()["rows"]["EEEDVK9701"].values()))
        assert cell["in"]["original_time"] == first["time"] and cell["edited"] == 1


def test_hr_adds_a_punch_the_driver_could_not_make(db):
    with TestClient(app_for(db)) as client:
        admin = _login(client, "punch-admin@test.com")
        me = _login(client, "punch9701@example.com")
        _punch(client, me, "in")
        today = (utcnow() + IST_OFFSET).date()
        body = {"driver_id": "eeed/vk/9701", "day": today.isoformat(), "kind": "out", "time": "23:59", "reason": "Phone died; guard logged him out"}
        got = client.post(HR, json=body, headers=admin)
        assert got.status_code == 200, got.text
        added = got.json()["punch"]
        assert (added["kind"], added["time"], added["source"], added["within"], added["has_selfie"]) == ("out", "23:59", "hr", True, False)
        assert added["note"].startswith("Added by HR:")
        # It closes the day for the driver like his own Out would.
        assert client.get(f"{ME}/punch/today", headers=me).json()["open"] is False
        # A second Out the same day is refused and points at the one there; an unknown driver, a day to come, a bad time.
        assert "already" in client.post(HR, json=body, headers=admin).json()["detail"]
        assert client.post(HR, json={**body, "driver_id": "EEED/VK/0000"}, headers=admin).status_code == 404
        assert client.post(HR, json={**body, "day": (today + timedelta(days=1)).isoformat()}, headers=admin).status_code == 422
        assert client.post(HR, json={**body, "kind": "in", "time": "25:00"}, headers=admin).status_code == 422
        hr = _login(client, "punch-hr@test.com")
        assert client.post(HR, json={**body, "kind": "in"}, headers=hr).status_code == 403


def test_hr_removes_a_wrong_punch_and_the_record_keeps_it(db):
    with TestClient(app_for(db)) as client:
        admin = _login(client, "punch-admin@test.com")
        me = _login(client, "punch9701@example.com")
        first = _punch(client, me, "in").json()["punch"]
        month = (utcnow() + IST_OFFSET).strftime("%Y-%m")
        got = client.post(f"{HR}/{first['id']}/remove", json={"reason": "Pressed by mistake, he was off"}, headers=admin)
        assert got.status_code == 200, got.text
        gone = got.json()["punch"]
        assert gone["removed"] is True and gone["removed_by"] == "punch-admin@test.com" and gone["remove_reason"].startswith("Pressed")
        # Counts for nothing: the driver can punch in again, HR's month lists it struck through.
        assert client.get(f"{ME}/punch/today", headers=me).json()["open"] is False
        assert _punch(client, me, "in").status_code == 200
        body = client.get(f"{HR}?month={month}", headers=admin).json()
        cell = next(iter(body["rows"]["EEEDVK9701"].values()))
        assert body["punches"] == 1 and [p["id"] for p in cell["removed"]] == [first["id"]] and cell["in"]["id"] != first["id"]
        assert "already" in client.post(f"{HR}/{first['id']}/remove", json={"reason": "again"}, headers=admin).json()["detail"]
        assert "deleted" in client.put(f"{HR}/{first['id']}", json={"time": "08:00", "reason": "late fix"}, headers=admin).json()["detail"]
        hr = _login(client, "punch-hr@test.com")
        assert client.post(f"{HR}/{cell['in']['id']}/remove", json={"reason": "no right"}, headers=hr).status_code == 403


def test_an_out_hr_types_at_or_before_the_in_is_the_next_mornings(db):
    """An Out belongs to its In's day, so a night shift's is after midnight: 05:30 typed against an In of 20:00 is the
    next morning, and a time a whole day on is refused."""
    from datetime import date
    day = date(2026, 12, 20)
    came = att._at_ist(day, "20:00")
    db.add(EeeTaxiAppPunch(driver_key="EEEDVK9702", driver_id=NIGHT.truein_id, driver_name=NIGHT.name, kind="in", day=day, punched_at=came))
    db.flush()
    assert att._after_its_in(db, "EEEDVK9702", day, "out", att._at_ist(day, "05:30")) == att._at_ist(day, "05:30") + timedelta(days=1)
    assert att._after_its_in(db, "EEEDVK9702", day, "out", att._at_ist(day, "23:10")) == att._at_ist(day, "23:10")   # the same evening
    assert att._after_its_in(db, "EEEDVK9702", day, "in", att._at_ist(day, "05:30")) == att._at_ist(day, "05:30")     # an In is never moved
    with pytest.raises(ValueError, match="cannot be before the In"):
        att._after_its_in(db, "EEEDVK9702", day, "out", att._at_ist(day, "19:00"))       # 23 hours on: not this duty's
    db.rollback()
