"""Driver master copied from Truein: mapping, safety when Truein fails, refresh timing and today's attendance."""
from datetime import datetime, timedelta

import pytest

from tests.conftest import add_driver, clear_drivers, seed_drivers
from app.config import settings
from app.database import SessionLocal, init_db
from app.models import EeeTaxiDriverMaster
from app.services import eee_taxi_driver_sync as sync
from app.services.eee_taxi_drivers import DriverRow, get_driver_rows
from app.services.eee_taxi_mis import MisTrip
from app.services.truein import TrueinError
from tests.test_eee_taxi_mis import ENDPOINT, _book, _index, client, headers  # noqa: F401  (fixtures)

STAFF = [
    {"empId": "EEED/VK/9001", "name": "Test  Driver", "mobile": "+91 90000 00001", "status": "active",
     "father_name": "FATHER ONE", "email": "one@example.com", "department": "ETS", "joining_date": "2024-02-05",
     "id_type": "Driving License", "id_number": "dl04 20110000001", "gender": "m", "shift_code": "ETS  MORNING 8AM ",
     "designation": "Driver", "dob": "1998-01-15", "blood_group": "b+", "marital_status": "Married", "qualification": "12th",
     "category": "12 hours", "staff_type": "Contract", "contractor": "Udhyog", "staff_pic": "https://storage.example/one.jpg"},
    {"empId": "EEED/TP/9002", "name": "LEFT DRIVER", "mobile": "9000000002", "status": "inactive", "joining_date": "",
     "id_type": "aadhaar", "id_number": "9999 0000 9999", "deactive_reason": "Left Organisation", "last_working_day": "2026-03-31",
     "staff_pic": "data:image/jpeg;base64,xxxx"},
    {"empId": "EEED/VK/9003", "name": "RETYPED ID", "mobile": "9000000003", "status": "active"},
    {"empId": "", "name": "No Id"}, {"empId": "EEED/VK/9001", "name": "Listed Twice"},
]
OLD = [
    DriverRow(driver_id="d1", name="TEST DRIVER", truein_id="EEED/VK/9001", mobile="9111111111", dl_expiry="01/02/2030",
              alternate_mobile="9222222222", branch="Vasant Kunj", emergency_contact_name="KIN ONE", status="Deactive"),
    DriverRow(driver_id="d3", name="Retyped Id", truein_id="EEE/VK-0903", mobile="9000000003", dl_expiry="05/06/2031"),
    DriverRow(driver_id="d9", name="NOT IN TRUEIN", mobile="9000000009"),
]


@pytest.fixture()
def truein(monkeypatch):
    """A Truein that answers from a list the test controls, and counts how often it is asked."""
    calls = {"staff": 0, "punches": 0, "staff_reply": list(STAFF), "punch_reply": []}

    def staff():
        calls["staff"] += 1
        if isinstance(calls["staff_reply"], Exception):
            raise calls["staff_reply"]
        return calls["staff_reply"]

    def punches(_day):
        calls["punches"] += 1
        if isinstance(calls["punch_reply"], Exception):
            raise calls["punch_reply"]
        return calls["punch_reply"]

    init_db()   # the tables exist before any test in this file runs alone
    monkeypatch.setattr(settings, "truein_subscription_key", "test-key")
    monkeypatch.setattr(sync, "fetch_staff", staff)
    monkeypatch.setattr(sync, "fetch_punches", punches)
    with SessionLocal() as db:
        clear_drivers(db)
        seed_drivers(db, [row.model_dump() for row in OLD])
        db.commit()
    yield calls
    with SessionLocal() as db:
        clear_drivers(db)
        db.commit()


def test_truein_staff_become_master_rows_and_keep_the_web_apps_own_details():
    rows = {row.truein_id: row for row in sync.rows_from_truein(STAFF, OLD)}
    assert list(rows) == ["EEED/VK/9001", "EEED/TP/9002", "EEED/VK/9003"]      # no ID and the repeat are left out
    one = rows["EEED/VK/9001"]
    assert (one.driver_id, one.name, one.mobile, one.status) == ("d1", "Test Driver", "9000000001", "Active")
    assert (one.father_name, one.email, one.department, one.date_of_joining) == ("FATHER ONE", "one@example.com", "ETS", "05/02/2024")
    assert (one.dl_expiry, one.alternate_mobile, one.branch, one.emergency_contact_name) == ("01/02/2030", "9222222222", "Vasant Kunj", "KIN ONE")
    assert rows["EEED/TP/9002"].status == "Deactive" and rows["EEED/TP/9002"].dl_expiry == ""
    # Truein's ID never becomes our licence number: that box is typed on the hiring form.
    assert (one.dl_number, rows["EEED/TP/9002"].dl_number, rows["EEED/VK/9003"].dl_number) == ("", "", "")
    # Gender and shift are copied for the HR salary sheet.
    assert (one.gender, one.shift, rows["EEED/TP/9002"].gender, rows["EEED/TP/9002"].shift) == ("M", "ETS MORNING 8AM", "", "")
    retyped = rows["EEED/VK/9003"]                                              # same mobile and name, mistyped ID before
    assert (retyped.driver_id, retyped.dl_expiry) == ("d3", "05/06/2031")
    respelled = DriverRow(driver_id="d4", name="Mohd Respelled", truein_id="EEED/NIPS/0904", mobile="9000000004", dl_expiry="07/08/2032")
    person = {"empId": "EERD/NIPS/VK/0904", "name": "MOHAMMAD RESPELT", "mobile": "9000000004", "status": "active"}
    assert sync.rows_from_truein([person], [respelled])[0].dl_expiry == "07/08/2032"       # same mobile and ID number
    assert sync.rows_from_truein([{**person, "empId": "EEED/VK/0777"}], [respelled])[0].dl_expiry == ""
    # Everything else useful in Truein is copied too (the user, 15 Dec 2026); the licence's validity is the DL expiry.
    assert (one.designation, one.date_of_birth, one.blood_group, one.marital_status, one.qualification) == ("Driver", "15/01/1998", "B+", "Married", "12TH")
    assert (one.category, one.staff_type, one.contractor, one.id_type, one.id_number, one.truein_photo) == ("12 hours", "Contract", "Udhyog", "driving license", "DL0420110000001", "https://storage.example/one.jpg")
    left = rows["EEED/TP/9002"]
    assert (left.deactive_reason, left.last_working_day, left.id_type, left.id_number, left.truein_photo) == ("Left Organisation", "31/03/2026", "aadhaar", "999900009999", "")
    licensed = {**person, "id_type": "driving licence", "id_number": "DL0420110000002", "valid_until_date": "2033-04-05"}
    # The licence is typed here (the user, 26 Dec 2026). Truein's one ID is copied as what it is, to be read on the
    # hiring form, and fills no box of ours: not the licence number, not its expiry, not the Aadhaar.
    ours = sync.rows_from_truein([licensed], [respelled])[0]
    assert (ours.dl_number, ours.dl_expiry) == ("", "07/08/2032")
    assert (ours.id_type, ours.id_number, ours.id_valid_until) == ("driving licence", "DL0420110000002", "05/04/2033")
    typed = respelled.model_copy(update={"dl_number": "HR2620200001111"})
    assert sync.rows_from_truein([licensed], [typed])[0].dl_number == "HR2620200001111"
    aadhaar = sync.rows_from_truein([{**person, "id_type": "Aadhaar", "id_number": "1234 5678 9012"}], [typed])[0]
    assert (aadhaar.dl_number, aadhaar.id_type, aadhaar.id_number, aadhaar.id_valid_until) == ("HR2620200001111", "aadhaar", "123456789012", "")


def test_sync_replaces_the_master_and_a_failed_or_empty_reply_leaves_it_alone(truein):
    with SessionLocal() as db:
        assert sync.sync_drivers(db) == {"ok": True, "drivers": 3, "added": 1, "removed": 1, "changed": 2, "released": 0}
        assert [row.name for row in get_driver_rows(db)] == ["Test Driver", "LEFT DRIVER", "RETYPED ID"]
        assert sync.sync_drivers(db) == {"ok": True, "drivers": 3, "added": 0, "removed": 0, "changed": 0, "released": 0}
        for bad, said in ((TrueinError("Truein said: Too many requests"), "Too many requests"), ([], "no staff"),
                          ([STAFF[0]], "only 1 staff against 3")):
            truein["staff_reply"] = bad
            result = sync.sync_drivers(db)
            assert result["ok"] is False and said in result["error"]
            assert len(get_driver_rows(db)) == 3 and said in db.get(EeeTaxiDriverMaster, 1).sync_error


def test_the_master_is_refreshed_only_when_the_last_attempt_is_half_an_hour_old(truein):
    with SessionLocal() as db:
        sync.sync_if_stale(db)
        sync.sync_if_stale(db)
        assert truein["staff"] == 1
        db.get(EeeTaxiDriverMaster, 1).synced_at = datetime.utcnow() - timedelta(minutes=31)
        db.commit()
        sync.sync_if_stale(db)
        assert truein["staff"] == 2
        settings.truein_subscription_key = ""          # no key: Truein is never asked
        db.get(EeeTaxiDriverMaster, 1).synced_at = None
        db.commit()
        sync.sync_if_stale(db)
        assert truein["staff"] == 2


def test_todays_clock_ins_are_read_at_most_every_ten_minutes_and_survive_a_refusal(truein):
    today = (datetime.utcnow() + sync.IST_OFFSET).strftime("%Y-%m-%d")
    truein["punch_reply"] = [{"empid": "EEED/VK/9001", "inTime": f"{today} 07:00:00", "outTime": f"{today} 08:00:00"},
                             {"empid": "eeed-vk 9001", "inTime": f"{today} 09:12:33", "outTime": "-"}]
    with SessionLocal() as db:
        assert sync.attendance_today(db, refresh=True) == {"EEEDVK9001": {"in": "09:12", "out": ""}}     # the later punch
        truein["punch_reply"] = TrueinError("Truein said: Too many requests")
        assert sync.attendance_today(db, refresh=True)["EEEDVK9001"]["in"] == "09:12" and truein["punches"] == 1
        db.get(EeeTaxiDriverMaster, 1).attendance_at = datetime.utcnow() - timedelta(minutes=11)
        db.commit()
        assert sync.attendance_today(db, refresh=True)["EEEDVK9001"]["in"] == "09:12" and truein["punches"] == 2   # refused: last copy
        stored = db.get(EeeTaxiDriverMaster, 1)
        stored.attendance = {"day": "2020-01-01", "staff": {"EEEDVK9001": {"in": "09:00", "out": ""}}}
        db.commit()
        assert sync.attendance_today(db, refresh=True) == {}                                              # yesterday's is not today's


def test_driver_api_shows_truein_state_and_the_sync_button_reports_what_changed(truein, client, headers):
    today = (datetime.utcnow() + sync.IST_OFFSET).strftime("%Y-%m-%d")
    truein["punch_reply"] = [{"empid": "EEED/VK/9001", "inTime": f"{today} 09:12:00", "outTime": "-"}]
    with SessionLocal() as db:       # the client fixture reset the masters; start from the old list again
        clear_drivers(db)
        seed_drivers(db, [row.model_dump() for row in OLD])
        db.commit()
    # Since 24 Dec 2026 no page syncs Truein inside the request: the cron does, and the Sync button does by hand.
    assert client.get("/api/eee-taxi/drivers", headers=headers).json()["synced_at"] is None
    with SessionLocal() as db:
        sync.sync_if_stale(db)
        sync.attendance_today(db, refresh=True)
    body = client.get("/api/eee-taxi/drivers", headers=headers).json()
    assert body["from_truein"] is True and body["synced_at"] and body["sync_error"] is None
    assert [row["name"] for row in body["rows"]] == ["Test Driver", "LEFT DRIVER", "RETYPED ID"]
    assert body["attendance"] == {"EEED/VK/9001": {"in": "09:12", "out": ""}}
    lookups = client.get(f"{ENDPOINT}/lookups", headers=headers).json()
    assert [d["today"] for d in lookups["drivers"]] == [{"in": "09:12", "out": ""}, None, None]
    assert client.post("/api/eee-taxi/drivers/sync", headers=headers).json()["sync"]["changed"] == 0
    truein["staff_reply"] = TrueinError("Truein said: Too many requests")
    refused = client.post("/api/eee-taxi/drivers/sync", headers=headers)
    assert refused.status_code == 502 and "not changed" in refused.json()["detail"]


def test_a_driver_who_has_left_is_flagged_only_on_a_trip_still_to_run(client, headers):
    left = {"driver_id": "d2", "name": "LEFT DRIVER", "truein_id": "EEED/TP/9002", "mobile": "9000000002", "status": "Deactive"}
    index = _index(left)
    trip = lambda **values: MisTrip(date="2026-11-02", company_name="EY", cab_no="HR55ZZ0001", driver_id="EEED/TP/9002", **values)   # noqa: E731
    assert index.issues(trip()) == ["Driver is Deactive in the master"]
    assert index.issues(trip(drop_time="10:00", total_kms="12", trip_fare="500")) == []
    with SessionLocal() as db:
        add_driver(db, left)
        db.commit()
    crew = {"driver_id": "EEED/TP/9002", "cab_no": "HR55ZZ0001"}
    _book(client, headers, "2026-11-10", guest_name="Ran Before Leaving", drop_time="10:00", total_kms="12", trip_fare="500", **crew)
    _book(client, headers, "2026-11-10", guest_name="Booked After Leaving", **crew)
    body = client.get(ENDPOINT, params={"view": "fix"}, headers=headers).json()
    assert [t["guest_name"] for t in body["trips"]] == ["Booked After Leaving"] and body["summary"]["need_fixing"] == 1


def test_a_sync_from_truein_keeps_the_part_time_share_set_in_the_web_app():
    old = DriverRow(driver_id="p1", name="PART TIMER", truein_id="EEED/VK/0950", mobile="9000000950", part_time_share=38)
    person = {"empId": "EEED/VK/0950", "name": "PART TIMER", "mobile": "9000000950", "status": "active", "department": "Part Time"}
    assert sync.rows_from_truein([person], [old])[0].part_time_share == 38
    assert sync.rows_from_truein([person], [])[0].part_time_share == 35


def test_a_sync_from_truein_keeps_the_driver_room_charge_set_in_the_web_app():
    old = DriverRow(driver_id="r1", name="ROOM MATE", truein_id="EEED/VK/0950", mobile="9000000950", room_charge=1500)
    person = {"empId": "EEED/VK/0950", "name": "ROOM MATE", "mobile": "9000000950", "status": "active", "department": "ETS"}
    assert sync.rows_from_truein([person], [old])[0].room_charge == 1500
    assert sync.rows_from_truein([person], [])[0].room_charge == 0


def test_a_sync_from_truein_keeps_the_uber_name_set_in_the_web_app_and_an_uber_line_with_it_is_that_driver():
    from app.services.eee_taxi_challans import Masters
    from app.services.eee_taxi_earnings import place

    old = DriverRow(driver_id="u1", name="Mantu Singh", truein_id="EEED/VK/0034", mobile="9000005163", uber_name="Manoj Singh")
    person = {"empId": "EEED/VK/0034", "name": "Mantu Singh", "mobile": "9000005163", "status": "active", "department": "ETS"}
    kept = sync.rows_from_truein([person], [old])
    other = DriverRow(driver_id="u2", name="Manoj Singh", truein_id="EEED/VK/0999", mobile="9000000999")

    assert kept[0].uber_name == "Manoj Singh"
    assert place(Masters(kept, []), "", "MANOJ SINGH", "9214507045") == ("EEED/VK/0034", "Mantu Singh")
    # HR's Uber name wins over another driver of that name; that driver's own phone still finds him
    assert place(Masters(kept + [other], []), "", "MANOJ SINGH", "9214507045")[0] == "EEED/VK/0034"
    assert place(Masters(kept + [other], []), "", "MANOJ SINGH", "9000000999")[0] == "EEED/VK/0999"
