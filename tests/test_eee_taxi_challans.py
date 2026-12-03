"""EEE-Taxi challan register: challans on our vehicles, tied to the vehicle and driver masters."""
import io
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.database import SessionLocal
from app.main import app
from app.models import EeeTaxiChallan, EeeTaxiDriverMaster, EeeTaxiVehicleMaster, User, UserRole
from app.services.auth import get_password_hash
from app.services.eee_taxi_challans import ChallanIn, Masters, challan_key, parse_when, read_workbook, sheet_when
from app.services.eee_taxi_drivers import DriverRow
from app.services.eee_taxi_vehicles import VehicleRow

API = "/api/eee-taxi/challans"
DRIVERS = [DriverRow(name="TEST DRIVER", truein_id="EEED/VK/9001", mobile="9000000001", status="Active"),
           DriverRow(name="SECOND DRIVER", truein_id="EEED/VK/9002", mobile="9000000002", status="Active"),
           DriverRow(name="TWIN NAME", truein_id="EEED/VK/9003", mobile="9000000003", status="Active"),
           DriverRow(name="TWIN NAME", truein_id="EEED/VK/9004", mobile="9000000004", status="Deactive")]
VEHICLES = [VehicleRow(vehicle_no="DL52GD9001", make="TIGOR-EV"), VehicleRow(vehicle_no="DL1NA9002", make="TIGOR-EV")]


def _body(**more):
    return {"challan_no": "dl 3021 4526", "vehicle_no": "dl52 gd 9001", "offence_at": "2026-11-05T14:30",
            "location": "MG ROAD", "offence": "Red Light Jumping", "amount": 2000, "status": "Pending for Payment", **more}


def test_numbers_plates_and_times_are_tidied_as_they_come_in():
    challan = ChallanIn(**_body())

    assert (challan.challan_no, challan.vehicle_no) == ("DL30214526", "DL52GD9001")
    assert challan_key(56847979.0) == "56847979" and challan_key(" ab 12 ") == "AB12"
    assert parse_when("05/11/2026 14:30") == datetime(2026, 11, 5, 14, 30) and parse_when("soon") is None
    for bad in ({"vehicle_no": "CAR"}, {"offence_at": "soon"}, {"amount": -5}, {"challan_no": "  "}):
        with pytest.raises(ValueError):
            ChallanIn(**_body(**bad))


def test_a_date_excel_turned_round_is_put_right_from_the_challan_number_or_because_it_is_still_to_come():
    today = date(2026, 12, 2)
    kept_as_6_dec = datetime(2026, 12, 6, 19, 1, 10)   # really 12 June: Excel swapped day and month

    assert sheet_when(kept_as_6_dec, "DL235509260612190110", today) == datetime(2026, 6, 12, 19, 1, 10)   # the number says so
    assert sheet_when(kept_as_6_dec, "73091996", today) == datetime(2026, 6, 12, 19, 1, 10)               # 6 Dec has not come yet
    assert sheet_when(datetime(2026, 3, 4, 9, 0), "73091996", today) == datetime(2026, 3, 4, 9, 0)        # nothing says it is wrong
    assert sheet_when(datetime(2026, 3, 16, 12, 35), "DL302145260316123506", today) == datetime(2026, 3, 16, 12, 35, 6)
    assert sheet_when(None, "DL302145260316123506", today) == datetime(2026, 3, 16, 12, 35, 6)
    assert sheet_when(datetime(2025, 1, 20, 8, 0), "DL302145260316123506", today) == datetime(2025, 1, 20, 8, 0)   # they disagree: the sheet stays
    assert sheet_when("not a date", "DL302145999999999999", today) is None


def test_a_driver_is_the_masters_by_id_and_else_by_phone_or_an_unmistakable_name():
    masters = Masters(DRIVERS, VEHICLES)

    assert masters.driver("eeed-vk-9001", "anything") == ("EEED/VK/9001", "TEST DRIVER")
    assert masters.driver("", "second  driver") == ("EEED/VK/9002", "SECOND DRIVER")
    assert masters.driver("", "Twin Name") == ("", "Twin Name")                              # two of that name: not guessed
    assert masters.driver("", "Twin Name", "9000000004.0") == ("EEED/VK/9004", "TWIN NAME")   # the phone settles it
    assert masters.driver("", "NOBODY KNOWN") == ("", "NOBODY KNOWN")
    assert masters.driver("", "Secnd Driver") == ("EEED/VK/9002", "SECOND DRIVER")   # a letter out: still him
    assert masters.driver("", "Second") == ("", "Second")                             # half a name is not
    with pytest.raises(ValueError, match="not in the driver master"):
        masters.driver("EEED/VK/1", "TEST DRIVER")


def _workbook() -> bytes:
    book = Workbook()
    first = book.active
    first.title = "Sheet1"
    first.append(["Challan No", "Vehicle Number", "Offence Date & Time", "Date", "Time", "Offence Location", "Offence Detail",
                  "View Image", "Penalty Amount (Rs)", "Status", "Driver Name", "Mobile no.", "Make Payment", "Driver Debit"])
    first.append([56847979.0, "DL52GD9001", datetime(2026, 3, 16, 12, 35, 6), None, None, "MG ROAD", "OVER SPEED", None, 2000.0,
                  "Sent to Virtual Court", "Test Driver", 9000000001.0, "DONE", "OK"])
    first.append(["DL302145", "DL52GD9001", datetime(2026, 4, 2, 11, 0), "LADO SARAI", "Red Light Jumping", None, None, None, 500.0,
                  "SOMEBODY", "Nobody Known", None, "L- 22/03/2026", None])                   # typed a cell to the left
    first.append(["DL302145", "DL52GD9001", datetime(2026, 4, 2, 11, 0), None, None, "LADO SARAI", "Improper Parking", None, "PENDING",
                  "Pending for Payment", None, None, None, None])                               # same challan, another offence
    first.append(["DL302145", "DL52GD9001", datetime(2026, 4, 2, 11, 0), None, None, "LADO SARAI", "Improper Parking", None, 500.0,
                  None, None, None, None, None])                                                # the same row again
    first.append(["DL999", "HR26XX1234", "02-04-2026 19:16:46", None, None, "RING ROAD", "OVER SPEED", None, 2000.0, None, None, None,
                  None, None])                                                                  # a vehicle since sold
    first.append([None, "DL52GD9001", None, None, None, None, None, None, 100.0, None, None, None, None, None])   # no challan number
    old = book.create_sheet("TIGOR 1NA ALL")
    old.append(["Notice No", "Vehicle Number", "Offence Date & Time", "Offence Location", "Offence Detail", "View Image",
                "Penalty Amount (Rs)", "Status", "Driver Name", "Mobile no.", "Make Payment", "Challan Done"])
    old.append([55905428.0, "DL1NA9002", datetime(2023, 7, 20, 20, 24, 7), "BER SARAI", "OVER SPEED", None, 2000.0,
                "Sent to Virtual Court", None, None, None, "DONE"])
    book.create_sheet("Notes").append(["nothing", "to", "read"])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def test_the_old_excel_list_is_read_sheet_by_sheet_with_its_quirks():
    found, refused = read_workbook(_workbook())
    rows = [data for data, _ in found]

    assert len(rows) == 6 and len(refused) == 1 and refused[0].startswith("Sheet1 row 7")
    first, shifted, pending = rows[0], rows[1], rows[2]
    assert (first.challan_no, first.offence_at, first.amount, first.paid, first.driver_debit) == ("56847979", "2026-03-16T12:35:06", 2000, True, True)
    assert found[0][1] == "9000000001"
    assert (shifted.location, shifted.offence, shifted.status, shifted.paid, shifted.payment_note) == (
        "LADO SARAI", "Red Light Jumping", "", False, "L- 22/03/2026")
    assert shifted.remarks == "Status in the sheet: SOMEBODY"
    assert (pending.amount, pending.remarks) == (0, "Penalty in the sheet: PENDING")
    assert rows[4].offence_at == "2026-04-02T19:16:46"
    assert (rows[5].challan_no, rows[5].vehicle_no, rows[5].paid) == ("55905428", "DL1NA9002", True)
    with pytest.raises(ValueError, match="not an Excel workbook"):
        read_workbook(b"not a workbook")


# ---- the API ----

@pytest.fixture()
def client():
    with TestClient(app) as c:
        with SessionLocal() as db:
            db.query(EeeTaxiChallan).delete()
            db.query(EeeTaxiDriverMaster).delete()
            db.query(EeeTaxiVehicleMaster).delete()
            db.add(EeeTaxiDriverMaster(id=1, rows=[driver.model_dump() for driver in DRIVERS]))
            db.add(EeeTaxiVehicleMaster(id=1, rows=[vehicle.model_dump() for vehicle in VEHICLES]))
            db.commit()
        yield c
        with SessionLocal() as db:
            db.query(EeeTaxiChallan).delete()
            db.query(EeeTaxiDriverMaster).delete()
            db.query(EeeTaxiVehicleMaster).delete()
            db.query(User).filter(User.email.like("challan-%@test.com")).delete(synchronize_session=False)
            db.commit()


def _headers(client, email="challan-user@test.com", permissions=("eee_taxi",)):
    with SessionLocal() as db:
        db.query(User).filter(User.email == email).delete()
        db.add(User(email=email, hashed_password=get_password_hash("Password123"), role=UserRole.USER, is_active=True,
                    permissions=list(permissions)))
        db.commit()
    token = client.post("/api/auth/login", json={"email": email, "password": "Password123"}).json()["access_token"]
    return {"Authorization": "Bearer " + token}


def test_the_register_is_for_eee_taxi_users_and_is_not_part_of_hr(client):
    assert client.get(API).status_code == 401
    hr_only = _headers(client, "challan-hr@test.com", permissions=("eee_hr",))
    assert client.get(API, headers=hr_only).status_code == 403
    assert client.post(API, json=_body(), headers=hr_only).status_code == 403
    assert client.get("/api/eee-taxi/hr/challans", headers=hr_only).status_code == 404   # it has left the HR address


def test_a_challan_is_registered_against_the_masters_and_listed(client):
    headers = _headers(client)

    made = client.post(API, json=_body(driver_id="eeed/vk/9001"), headers=headers)
    listed = client.get(API, headers=headers).json()

    assert made.status_code == 201, made.text
    row = made.json()
    assert (row["challan_no"], row["vehicle_no"], row["driver_id"], row["driver_name"]) == ("DL30214526", "DL52GD9001", "EEED/VK/9001", "TEST DRIVER")
    assert (row["offence_at"], row["amount"], row["issues"]) == ("2026-11-05T14:30", 2000, [])
    assert [found["id"] for found in listed["rows"]] == [row["id"]]
    assert listed["lookups"]["vehicles"] == ["DL1NA9002", "DL52GD9001"] and len(listed["lookups"]["drivers"]) == 4
    assert "Pending for Payment" in listed["lookups"]["statuses"] and listed["lookups"]["offences"] == ["Red Light Jumping"]


def test_a_vehicle_or_driver_the_masters_do_not_have_and_a_repeat_are_refused_plainly(client):
    headers = _headers(client)
    assert client.post(API, json=_body(), headers=headers).status_code == 201

    not_ours = client.post(API, json=_body(challan_no="X1", vehicle_no="HR26ZZ1234"), headers=headers)
    no_such_driver = client.post(API, json=_body(challan_no="X2", driver_id="EEED/VK/1"), headers=headers)
    repeat = client.post(API, json=_body(offence="red light  jumping"), headers=headers)
    another_offence = client.post(API, json=_body(offence="Improper Parking"), headers=headers)

    assert not_ours.status_code == 400 and "not in the vehicle master" in not_ours.json()["detail"]
    assert no_such_driver.status_code == 400 and "not in the driver master" in no_such_driver.json()["detail"]
    assert repeat.status_code == 409 and "already registered" in repeat.json()["detail"]
    assert another_offence.status_code == 201   # one challan number, two offences


def test_a_challan_can_be_changed_and_removed(client):
    headers = _headers(client)
    made = client.post(API, json=_body(), headers=headers).json()
    assert made["issues"] == ["No driver named"]

    changed = client.put(f"{API}/{made['id']}", json=_body(driver_id="EEED/VK/9002", paid=True, driver_debit=True,
                                                             payment_note="Paid online", status="Disposed"), headers=headers)

    assert changed.status_code == 200, changed.text
    assert (changed.json()["driver_name"], changed.json()["paid"], changed.json()["driver_debit"], changed.json()["issues"]) == (
        "SECOND DRIVER", True, True, [])
    assert client.delete(f"{API}/{made['id']}", headers=headers).status_code == 204
    assert client.get(API, headers=headers).json()["rows"] == []
    assert client.put(f"{API}/{made['id']}", json=_body(), headers=headers).status_code == 404


def test_the_excel_list_is_checked_first_and_added_on_the_second_send(client):
    headers = _headers(client)
    send = lambda dry: client.post(f"{API}/upload", files={"file": ("Challan List.xlsx", _workbook())},
                                   data={"dry_run": "true" if dry else "false"}, headers=headers)

    checked = send(True)
    nothing_yet = client.get(API, headers=headers).json()["rows"]
    added = send(False)
    again = send(False)
    rows = client.get(API, headers=headers).json()["rows"]

    assert checked.status_code == 200, checked.text
    report = checked.json()
    assert (report["dry_run"], report["read"], report["added"], report["repeated_in_file"], report["refused"]) == (True, 6, 5, 1, 1)
    assert report["vehicles_not_in_master"] == [{"vehicle_no": "HR26XX1234", "challans": 1}]
    assert (report["drivers_matched"], report["drivers_not_in_master"], report["drivers_not_named"]) == (1, 1, 3)
    assert nothing_yet == []
    assert added.json()["added"] == 5 and len(rows) == 5
    assert (again.json()["added"], again.json()["updated"], again.json()["already_registered"]) == (0, 0, 5)
    sold = next(row for row in rows if row["vehicle_no"] == "HR26XX1234")
    assert sold["issues"] == ["Vehicle not in the vehicle master", "No driver named"] and sold["source"] == "upload"
    # A challan on a vehicle since sold can still be edited, as long as the vehicle is left as it is.
    kept = client.put(f"{API}/{sold['id']}", json={**_body(challan_no="DL999", vehicle_no="HR26XX1234", offence="OVER SPEED"),
                                                   "driver_id": "EEED/VK/9001"}, headers=headers)
    assert kept.status_code == 200 and kept.json()["issues"] == ["Vehicle not in the vehicle master"]


def test_a_later_list_updates_the_challans_already_registered_without_undoing_anything(client):
    headers = _headers(client)
    made = client.post(API, json=_body(challan_no="56847979", offence="OVER SPEED", amount=0, status="Pending for Payment",
                                       paid=False, payment_note="", location=""), headers=headers).json()
    kept_paid = client.post(API, json=_body(challan_no="DL302145", offence="Improper Parking", paid=True, driver_debit=True),
                            headers=headers).json()

    report = client.post(f"{API}/upload", files={"file": ("Challan List.xlsx", _workbook())}, data={"dry_run": "false"},
                         headers=headers).json()
    rows = {row["id"]: row for row in client.get(API, headers=headers).json()["rows"]}

    assert (report["updated"], report["added"]) == (1, 3)
    updated = rows[made["id"]]   # the sheet now says: sent to court, paid, debited, by a driver the master knows
    assert (updated["status"], updated["paid"], updated["driver_debit"], updated["payment_note"]) == ("Sent to Virtual Court", True, True, "DONE")
    assert (updated["amount"], updated["location"], updated["driver_id"]) == (2000, "MG ROAD", "EEED/VK/9001")
    assert (rows[kept_paid["id"]]["paid"], rows[kept_paid["id"]]["driver_debit"]) == (True, True)   # the sheet's blank undoes nothing


def test_done_typed_under_status_and_a_paid_note_both_mean_paid():
    book = Workbook()
    book.active.append(["Challan No", "Vehicle Number", "Offence Detail", "Status", "Make Payment"])
    book.active.append(["A1", "DL52GD9001", "OVER SPEED", "DONE/NO", None])
    book.active.append(["A2", "DL52GD9001", "OVER SPEED", "Sent to Virtual Court", "Paid Dwarka Court"])
    book.active.append(["A3", "DL52GD9001", "OVER SPEED", "Pending for Payment", "L- 22/03/2026"])
    out = io.BytesIO()
    book.save(out)

    first, second, third = [data for data, _ in read_workbook(out.getvalue())[0]]

    assert (first.status, first.payment_note, first.paid) == ("", "DONE/NO", True)
    assert (second.status, second.paid) == ("Sent to Virtual Court", True)
    assert (third.status, third.payment_note, third.paid) == ("Pending for Payment", "L- 22/03/2026", False)


def test_the_salary_sheet_is_given_each_drivers_challans_of_the_month(client):
    from app.services.eee_taxi_challans import challans_by_driver
    headers = _headers(client)
    for number, when, driver in (("C1", "2026-11-01T00:00", "EEED/VK/9001"), ("C2", "2026-11-30T23:59", "eeed-vk-9001"),
                                 ("C3", "2026-12-01T00:00", "EEED/VK/9001"), ("C4", "2026-11-15T10:00", "EEED/VK/9002"),
                                 ("C5", "2026-11-16T10:00", ""), ("C6", "", "EEED/VK/9001")):
        assert client.post(API, json=_body(challan_no=number, offence_at=when, driver_id=driver), headers=headers).status_code == 201

    with SessionLocal() as db:
        found = challans_by_driver(db, date(2026, 11, 1), date(2026, 11, 30))

    assert sorted(found) == ["", "EEEDVK9001", "EEEDVK9002"]
    assert [challan["challan_no"] for challan in sorted(found["EEEDVK9001"], key=lambda c: c["challan_no"])] == ["C1", "C2"]
    assert found["EEEDVK9002"] == [{"challan_no": "C4", "offence": "Red Light Jumping", "amount": 2000, "date": "2026-11-15"}]
    assert len(found[""]) == 1   # no driver named: counts against nobody


def test_a_file_that_is_not_a_challan_list_is_refused_plainly(client):
    headers = _headers(client)

    wrong_type = client.post(f"{API}/upload", files={"file": ("list.csv", b"a,b")}, headers=headers)
    not_excel = client.post(f"{API}/upload", files={"file": ("list.xlsx", b"not a workbook")}, headers=headers)

    assert wrong_type.status_code == 400 and ".xlsx" in wrong_type.json()["detail"]
    assert not_excel.status_code == 400 and "not an Excel workbook" in not_excel.json()["detail"]
