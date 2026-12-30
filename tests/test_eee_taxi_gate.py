"""The hub gate, IN/OUT (the user, 18 Dec 2026): a cab out with a driver who has punched in, and back in."""
import io
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.models import EeeTaxiDriver, EeeTaxiVehicle
from tests.conftest import seed_drivers, seed_vehicles
from app.database import SessionLocal
from app.main import app
from app.models import EeeTaxiDriverMaster, EeeTaxiGateEntry, EeeTaxiGateFile, EeeTaxiVehicleMaster, EeeTaxiVehicleState, User, UserRole
from app.services import eee_taxi_gate as gate
from app.services.auth import get_password_hash
from app.services.eee_rights import to_permissions
from app.services.eee_taxi_driver_entries import now_ist
from app.services.eee_taxi_drivers import DriverRow
from app.services.eee_taxi_vehicles import get_vehicle_rows

API = "/api/eee-taxi/gate"
DRIVERS = [DriverRow(driver_id="d1", name="BOBY", truein_id="EEED/VK/0528", mobile="8700727080", status="Active"),
           DriverRow(driver_id="d2", name="NILESH WALIA", truein_id="EEED/VK/0101", mobile="9000000002", status="Active"),
           DriverRow(driver_id="d3", name="LEFT DRIVER", truein_id="EEED/VK/0999", mobile="9000000003", status="Deactive")]
CABS = [{"vehicle_no": "HR55AX1890", "make": "TIGOR-EV"}, {"vehicle_no": "DL52GD5215", "make": "CITREON -EC3"}]


def _photo() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (80, 60), "blue").save(out, format="JPEG")
    return out.getvalue()


@pytest.fixture()
def client():
    with TestClient(app) as c:
        with SessionLocal() as db:
            for model in (EeeTaxiGateFile, EeeTaxiGateEntry, EeeTaxiDriverMaster, EeeTaxiDriver, EeeTaxiVehicleMaster, EeeTaxiVehicle, EeeTaxiVehicleState):
                db.query(model).delete()
            today = now_ist().date().isoformat()
            # Truein is not connected in tests; the master row still holds today's punches as the sync keeps them.
            seed_drivers(db, [d.model_dump() for d in DRIVERS], attendance_at=datetime.utcnow(),
                                       attendance={"day": today, "staff": {"EEEDVK0528": {"in": "08:55", "out": ""}}})
            seed_vehicles(db, CABS)
            db.commit()
        yield c


def _headers(client, email, rights=None, role=UserRole.USER):
    with SessionLocal() as db:
        db.query(User).filter(User.email == email).delete()
        perms = to_permissions(rights) if rights else ["eee_taxi"]
        db.add(User(email=email, hashed_password=get_password_hash("Password123"), role=role, is_active=True, permissions=perms))
        db.commit()
    token = client.post("/api/auth/login", json={"email": email, "password": "Password123"}).json()["access_token"]
    return {"Authorization": "Bearer " + token}


def _guard(client):
    """The guard's account: See and Add on IN/OUT and nothing else (the user, 9 Dec 2026)."""
    return _headers(client, "security@test.com", {"ops.in_out": "sa"})


def _out(client, headers, cab="HR55AX1890", driver="EEED/VK/0528", **more):
    body = {"vehicle_no": cab, "driver_id": driver, "kms_manual": 114345, "soc_manual": 99,
            "checks": {"water_bottles": False}, "remarks": "Airport duty", **more}
    return client.post(API, json=body, headers=headers)


def test_the_out_form_offers_free_cabs_and_drivers_and_the_out_entry_takes_them_off(client):
    guard = _guard(client)
    before = client.get(f"{API}/lookups", headers=guard).json()
    # Truein is not connected here, so every active driver is listed and the page says so; the Deactive one is not.
    assert before["attendance"]["available"] is False and "not connected" in before["attendance"]["note"]
    assert [d["name"] for d in before["drivers"]] == ["BOBY", "NILESH WALIA"]
    assert [c["vehicle_no"] for c in before["cabs"]] == ["DL52GD5215", "HR55AX1890"]
    assert len(before["checks"]) == 14 and [k for k, _ in before["photos"]["out"]][-1] == "dress"

    made = _out(client, guard)
    assert made.status_code == 201, made.text
    entry = made.json()
    assert (entry["status"], entry["vehicle_no"], entry["driver_name"], entry["kms_out_manual"]) == ("out", "HR55AX1890", "BOBY", 114345)
    assert entry["missing_out"] == ["Water bottles"] and entry["checks_out"]["fastag"] is True
    after = client.get(f"{API}/lookups", headers=guard).json()
    assert [d["name"] for d in after["drivers"]] == ["NILESH WALIA"] and [c["vehicle_no"] for c in after["cabs"]] == ["DL52GD5215"]
    assert after["out"] == 1
    # The same cab, or the same driver, cannot go out twice.
    again = _out(client, guard, driver="EEED/VK/0101")
    assert again.status_code == 400 and "already out, with BOBY" in again.json()["detail"]
    same_driver = _out(client, guard, cab="DL52GD5215")
    assert same_driver.status_code == 400 and "BOBY is already out with HR55AX1890" in same_driver.json()["detail"]
    assert _out(client, guard, cab="XX00XX0000", driver="EEED/VK/0101").status_code == 400
    assert _out(client, guard, cab="DL52GD5215", driver="EEED/VK/0999").status_code == 400     # Deactive


def test_with_truein_only_the_drivers_punched_in_today_are_offered(client, monkeypatch):
    monkeypatch.setattr(gate, "is_configured", lambda: True)
    guard = _guard(client)
    found = client.get(f"{API}/lookups", headers=guard).json()
    assert found["attendance"]["available"] is True and found["attendance"]["punched_in"] == 1
    assert [(d["name"], d["in"]) for d in found["drivers"]] == [("BOBY", "08:55")]     # NILESH has not punched in


def test_the_cab_comes_back_in_with_its_readings_and_the_page_adds_the_day_up(client):
    guard = _guard(client)
    entry = _out(client, guard).json()
    low = client.post(f"{API}/{entry['id']}/in", json={"kms_manual": 114000, "soc_manual": 40, "checks": {}, "remarks": ""}, headers=guard)
    assert low.status_code == 400 and "below Kms out" in low.json()["detail"]
    back = client.post(f"{API}/{entry['id']}/in", json={"kms_manual": 114410, "soc_manual": 41, "checks": {"spare_tyre": False},
                                                       "remarks": "Scratch on the left door"}, headers=guard)
    assert back.status_code == 200, back.text
    done = back.json()
    assert (done["status"], done["kms_in_manual"], done["run_kms"], done["missing_in"]) == ("in", 114410, 65, ["Spare tyre"])
    assert done["in_at"] and done["hours"] is not None and done["in_by"] == "security@test.com"
    assert client.post(f"{API}/{entry['id']}/in", json={"kms_manual": 114500}, headers=guard).status_code == 400   # already in
    page = client.get(API, headers=guard).json()
    assert page["cards"]["out_now"] == 0 and page["cards"]["out_today"] == 1 and page["cards"]["in_today"] == 1
    assert page["cards"]["run_today"] == 65 and page["entries"][0]["id"] == entry["id"]
    # the cab and the driver are free again
    free = client.get(f"{API}/lookups", headers=guard).json()
    assert len(free["cabs"]) == 2 and len(free["drivers"]) == 2


def test_the_moment_s_tracker_reading_is_written_beside_the_guard_s(client):
    with SessionLocal() as db:
        db.add(EeeTaxiVehicleState(vehicle_no="HR55AX1890", odometer=114340.6, soc=62, can_at=datetime.utcnow() - timedelta(minutes=5)))
        db.add(EeeTaxiVehicleState(vehicle_no="DL52GD5215", odometer=50000.0, soc=80, can_at=datetime.utcnow() - timedelta(hours=5)))
        db.commit()
    guard = _guard(client)
    cabs = {c["vehicle_no"]: c for c in client.get(f"{API}/lookups", headers=guard).json()["cabs"]}
    assert (cabs["HR55AX1890"]["kms"], cabs["HR55AX1890"]["soc"]) == (114340.6, 62)
    assert (cabs["DL52GD5215"]["kms"], cabs["DL52GD5215"]["soc"]) == (None, None)       # five hours old: not the moment's
    entry = _out(client, guard).json()
    assert (entry["kms_out"], entry["soc_out"], entry["kms_out_manual"]) == (114340.6, 62, 114345)


def test_photos_are_kept_a_side_each_and_replaced_by_the_same_side_again(client):
    guard = _guard(client)
    entry = _out(client, guard).json()
    url = f"{API}/{entry['id']}/photos"
    assert client.post(f"{url}/in/front", files={"file": ("f.jpg", _photo(), "image/jpeg")}, headers=guard).status_code == 400   # not in yet
    assert client.post(f"{url}/out/roof", files={"file": ("f.jpg", _photo(), "image/jpeg")}, headers=guard).status_code == 400   # no such side
    first = client.post(f"{url}/out/front", files={"file": ("front.jpg", _photo(), "image/jpeg")}, headers=guard)
    assert first.status_code == 200, first.text
    file_id = first.json()["photos"]["out"]["front"]["id"]
    small = client.get(f"{url}/{file_id}/thumb", headers=guard)
    assert small.status_code == 200 and small.headers["content-type"].startswith("image/")
    again = client.post(f"{url}/out/front", files={"file": ("front2.jpg", _photo(), "image/jpeg")}, headers=guard).json()
    assert again["photos"]["out"]["front"]["id"] != file_id
    with SessionLocal() as db:
        assert db.query(EeeTaxiGateFile).filter(EeeTaxiGateFile.entry_id == entry["id"]).count() == 1
    assert client.get(f"{url}/{file_id}/thumb", headers=guard).status_code == 404     # the old one is gone


def test_the_guard_takes_out_and_brings_in_but_a_correction_and_a_removal_need_more(client):
    guard, admin = _guard(client), _headers(client, "gateadmin@test.com", role=UserRole.ADMIN)
    entry = _out(client, guard).json()
    refused = client.put(f"{API}/{entry['id']}", json={"kms_out_manual": 114350}, headers=guard)
    assert refused.status_code == 403 and "change" in refused.json()["detail"]
    assert client.delete(f"{API}/{entry['id']}", headers=guard).status_code == 403
    fixed = client.put(f"{API}/{entry['id']}", json={"kms_out_manual": 114350, "checks_out": {"fastag": False}}, headers=admin)
    assert fixed.status_code == 200 and fixed.json()["kms_out_manual"] == 114350 and fixed.json()["missing_out"] == ["Fastag"]
    assert client.delete(f"{API}/{entry['id']}", headers=admin).status_code == 204
    assert client.get(API, headers=guard).json()["entries"] == []


def test_appsheet_rows_are_loaded_once_and_brought_up_to_date(client):
    out_at = now_ist() - timedelta(hours=3)
    row = {"source_id": "7a8fa88a", "vehicle_no": "HR55AX1890", "driver_key": "EEEDVK0528", "driver_id": "EEED/VK/0528",
           "driver_name": "BOBY", "status": "out", "out_at": out_at, "out_by": "security@eeetaxi.com", "in_at": None, "in_by": None,
           "kms_out": None, "kms_out_manual": 114345.0, "soc_out": None, "soc_out_manual": 99, "kms_in": None, "kms_in_manual": None,
           "soc_in": None, "soc_in_manual": None, "checks_out": gate.checklist({"sanitizer": False}), "checks_in": {},
           "remarks_out": "213", "remarks_in": ""}
    with SessionLocal() as db:
        assert gate.import_rows(db, [row]) == {"added": 1, "updated": 0, "same": 0, "left_alone": 0}
        db.commit()
        assert gate.import_rows(db, [row]) == {"added": 0, "updated": 0, "same": 1, "left_alone": 0}
        back = dict(row, status="in", in_at=out_at + timedelta(hours=2), in_by="security@eeetaxi.com", kms_in_manual=114400.0,
                    checks_in=gate.checklist({}))
        assert gate.import_rows(db, [back])["updated"] == 1
        db.commit()
    guard = _guard(client)
    page = client.get(API, headers=guard).json()
    loaded = page["entries"][0]
    assert (loaded["status"], loaded["appsheet_photos"], loaded["run_kms"], loaded["missing_out"]) == ("in", True, 55, ["Sanitizer"])
    # a loaded entry still OUT holds its cab and driver like one made here
    with SessionLocal() as db:
        gate.import_rows(db, [dict(row, source_id="11bb1354", vehicle_no="DL52GD5215", driver_key="EEEDVK0101",
                                   driver_id="EEED/VK/0101", driver_name="NILESH WALIA")])
        db.commit()
    free = client.get(f"{API}/lookups", headers=guard).json()
    assert [c["vehicle_no"] for c in free["cabs"]] == ["HR55AX1890"] and [d["name"] for d in free["drivers"]] == ["BOBY"]


def test_a_cab_out_of_the_hub_is_not_available_and_is_again_when_it_comes_in(client):
    """The user, 18 Dec 2026: "this Availability and Unavailability data was linked with the IN/OUT in appsheet"."""
    def availability(plate="HR55AX1890"):
        with SessionLocal() as db:
            return next(row.availability for row in get_vehicle_rows(db) if row.vehicle_no == plate)

    guard = _guard(client)
    made = _out(client, guard)
    assert made.status_code == 201, made.text
    assert availability() == "Not Available" and availability("DL52GD5215") == ""   # only the cab that went out
    entry_id = made.json()["id"]
    assert client.post(f"{API}/{entry_id}/in", json={"kms_manual": 114400, "checks": {}}, headers=guard).status_code == 200
    assert availability() == "Available"
    # an entry still out that is removed gives the cab back too
    again = _out(client, guard).json()
    assert availability() == "Not Available"
    admin = _headers(client, "gate-admin@test.com", None, role=UserRole.ADMIN)
    assert client.delete(f"{API}/{again['id']}", headers=admin).status_code == 204
    assert availability() == "Available"


def test_a_cab_is_found_by_any_part_of_its_number_and_the_photos_go_after_the_save():
    """The user, 30 Dec 2026: the guard types 3509, GD3509 or HR26GD and the cabs holding it come up, the ones ending in
    it first; the entry is saved and the form closed before its photos go, three at a time, at 1280px."""
    import json
    import pathlib
    import re
    import subprocess
    source = pathlib.Path("app/static/eee_gate.js").read_text(encoding="utf-8")
    pick = pathlib.Path("app/static/eee_driver_pick.js").read_text(encoding="utf-8")
    helpers = "\n".join(re.search(rf"function {name}\(.*?\n}}\n", pick, re.S).group(0) for name in ("cabMatches",))
    helpers = "".join(re.search(rf"function {name}\(.*?\n", pick).group(0) for name in ("cabKey", "cabOf")) + helpers
    script = helpers + """
const cabs = ["HR26GD3509", "HR55AX3509", "DL52GD3166", "HR26GD1234"].map(v => ({ vehicle_no: v }));
const names = typed => cabMatches(cabs, typed).map(c => c.vehicle_no);
console.log(JSON.stringify([names("3509"), names("gd3509"), names("HR26 GD"), names("9999").length, names("").length]));"""
    found = json.loads(subprocess.run(["node", "-"], input=script, capture_output=True, text=True, encoding="utf-8", check=True).stdout)
    assert found == [["HR26GD3509", "HR55AX3509"], ["HR26GD3509"], ["HR26GD3509", "HR26GD1234"], 0, 4]
    submit = source[source.index("async function gtOutOpen"):source.index("async function gtInOpen")]
    assert submit.index("close();") < submit.index("gtPhotosAfter(")
    # kept on the phone until the server has it: put in the store before it is sent, out of it only once answered
    after = source[source.index("async function gtPhotosAfter"):source.index("async function gtQueueFlush")]
    flush = source[source.index("async function gtQueueFlush"):source.index("function gtLeaving")]
    assert "gtQueuePut(" in after and flush.index("await api(") < flush.index("gtQueueDrop(")
    assert 'indexedDB.open("pallia-gate"' in source and "gtQueueFlush();" in source[source.index("function gtInit"):]
    assert "const GT_PHOTO_SIDE = 1280;" in source and "dcShrink(file, GT_PHOTO_SIDE)" in source


def test_the_page_carries_what_is_out_and_the_latest_15_back_and_older_trips_come_by_their_dates(client):
    """The user, 30 Dec 2026: 40 trips a day for 60 days is 2,400 rows; the page shows the latest 15 trips back, and
    older ones only when their dates are asked for with Get data."""
    guard = _guard(client)
    now = now_ist().replace(second=0, microsecond=0)
    with SessionLocal() as db:
        for n in range(40):   # one trip back a day for 40 days, newest yesterday
            back = now - timedelta(days=n + 1)
            db.add(EeeTaxiGateEntry(vehicle_no="HR55AX1890", driver_id="EEED/VK/0101", driver_name="NILESH WALIA", status="in",
                                    out_at=back - timedelta(hours=6), in_at=back, kms_out_manual=1000, kms_in_manual=1050))
        db.commit()
    assert _out(client, guard).status_code == 201
    page = client.get(API, headers=guard).json()
    out = [e for e in page["entries"] if e["status"] == "out"]
    back = [e for e in page["entries"] if e["status"] == "in"]
    assert len(out) == 1 and len(back) == gate.HISTORY == page["history_latest"]
    assert back[0]["in_at"][:10] == (now - timedelta(days=1)).date().isoformat()
    first, last = (now - timedelta(days=30)).date(), (now - timedelta(days=21)).date()
    old = client.get(f"{API}/history?date_from={first}&date_to={last}", headers=guard).json()
    assert len(old["entries"]) == 10 and all(e["status"] == "in" for e in old["entries"])
    assert old["entries"][0]["in_at"][:10] == last.isoformat() and (old["date_from"], old["date_to"]) == (first.isoformat(), last.isoformat())
    assert client.get(f"{API}/history?date_from={last}&date_to={first}", headers=guard).status_code == 400
    assert client.get(f"{API}/history?date_from=2026-01-01&date_to=2026-12-01", headers=guard).status_code == 400
