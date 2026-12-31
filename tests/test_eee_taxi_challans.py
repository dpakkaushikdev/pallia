"""EEE-Taxi challan register: challans on our vehicles, tied to the vehicle and driver masters."""
import io
import json
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from pypdf import PdfWriter

from tests.conftest import clear_drivers, clear_vehicles, seed_drivers, seed_vehicles
from app.database import SessionLocal
from app.main import app
from app.models import EeeTaxiChallan, User, UserRole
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
    assert (first.challan_no, first.offence_at, first.amount, first.payment_note) == ("56847979", "2026-03-16T12:35:06", 2000, "DONE")
    assert not hasattr(first, "paid") and not hasattr(first, "driver_debit")   # an upload never sets paid or debited
    assert found[0][1] == "9000000001"
    assert (shifted.location, shifted.offence, shifted.status, shifted.payment_note) == (
        "LADO SARAI", "Red Light Jumping", "", "L- 22/03/2026")
    assert shifted.remarks == "Status in the sheet: SOMEBODY"
    assert (pending.amount, pending.remarks) == (0, "Penalty in the sheet: PENDING")
    assert rows[4].offence_at == "2026-04-02T19:16:46"
    assert (rows[5].challan_no, rows[5].vehicle_no, rows[5].payment_note) == ("55905428", "DL1NA9002", "DONE")
    with pytest.raises(ValueError, match="not an Excel workbook"):
        read_workbook(b"not a workbook")


# ---- the API ----

@pytest.fixture()
def client():
    with TestClient(app) as c:
        with SessionLocal() as db:
            db.query(EeeTaxiChallan).delete()
            clear_drivers(db)
            clear_vehicles(db)
            seed_drivers(db, [driver.model_dump() for driver in DRIVERS])
            seed_vehicles(db, [vehicle.model_dump() for vehicle in VEHICLES])
            db.commit()
        yield c
        with SessionLocal() as db:
            db.query(EeeTaxiChallan).delete()
            clear_drivers(db)
            clear_vehicles(db)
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

    changed = client.put(f"{API}/{made['id']}", json=_body(driver_id="EEED/VK/9002", debit_month="2026-12",
                                                             payment_note="Paid online", status="Disposed"), headers=headers)
    by_edit = client.put(f"{API}/{made['id']}", json=_body(paid=True), headers=headers)
    debited_by_hand = client.put(f"{API}/{made['id']}", json=_body(driver_debit=True), headers=headers)

    assert changed.status_code == 200, changed.text
    body = changed.json()
    assert (body["driver_name"], body["paid"], body["driver_debit"], body["debit_month"], body["issues"]) == (
        "SECOND DRIVER", False, False, "2026-12", [])
    assert by_edit.status_code == 422           # paid is not set by editing: it needs a proof
    assert debited_by_hand.status_code == 422   # debited comes only from submitting the salary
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
    assert report["existing"] == []
    assert added.json()["added"] == 5 and len(rows) == 5 and not any(row["paid"] for row in rows)
    assert (again.json()["added"], again.json()["left_out"], again.json()["replaced"]) == (0, 5, 0)
    sold = next(row for row in rows if row["vehicle_no"] == "HR26XX1234")
    assert sold["issues"] == ["Vehicle not in the vehicle master", "No driver named"] and sold["source"] == "upload"
    # A challan on a vehicle since sold can still be edited, as long as the vehicle is left as it is.
    kept = client.put(f"{API}/{sold['id']}", json={**_body(challan_no="DL999", vehicle_no="HR26XX1234", offence="OVER SPEED"),
                                                   "driver_id": "EEED/VK/9001"}, headers=headers)
    assert kept.status_code == 200 and kept.json()["issues"] == ["Vehicle not in the vehicle master"]


def _upload(client, headers, dry, replace=None):
    data = {"dry_run": "true" if dry else "false"}
    if replace is not None:
        data["replace"] = json.dumps(replace)
    return client.post(f"{API}/upload", files={"file": ("Challan List.xlsx", _workbook())}, data=data, headers=headers)


def test_the_check_lists_each_challan_already_registered_with_register_and_file_amounts(client):
    headers = _headers(client)
    made = client.post(API, json=_body(challan_no="56847979", offence="over speed", amount=500), headers=headers).json()

    report = _upload(client, headers, True).json()

    assert report["added"] == 4 and report["left_out"] == 1
    assert report["existing"] == [{"key": "56847979|overspeed", "challan_no": "56847979", "offence": "over speed",
                                   "vehicle_no": "DL52GD9001", "amount": 500, "file_amount": 2000,
                                   "status": "Pending for Payment", "file_status": "Sent to Virtual Court", "paid": False}]
    assert client.get(API, headers=headers).json()["rows"][0]["id"] == made["id"]   # a check saves nothing


def test_a_challan_left_out_is_untouched_and_one_replaced_takes_the_files_filled_cells_only(client):
    headers = _headers(client)
    left = client.post(API, json=_body(challan_no="DL302145", offence="Red Light Jumping", amount=900, location="OLD PLACE",
                                       driver_id="EEED/VK/9002"), headers=headers).json()
    swapped = client.post(API, json=_body(challan_no="56847979", offence="OVER SPEED", amount=500, location="",
                                          status="Pending for Payment", remarks="keep me", driver_id="EEED/VK/9002"),
                          headers=headers).json()

    report = _upload(client, headers, False, replace=["56847979|overspeed"]).json()
    rows = {row["id"]: row for row in client.get(API, headers=headers).json()["rows"]}

    assert (report["added"], report["replaced"], report["left_out"]) == (3, 1, 1)
    assert rows[left["id"]]["amount"] == 900 and rows[left["id"]]["location"] == "OLD PLACE"   # left out: as it was
    replaced = rows[swapped["id"]]
    assert (replaced["amount"], replaced["location"], replaced["status"]) == (2000, "MG ROAD", "Sent to Virtual Court")
    assert (replaced["driver_id"], replaced["driver_debit"], replaced["payment_note"]) == ("EEED/VK/9001", False, "DONE")
    assert replaced["remarks"] == "keep me"   # the file's empty Remarks keep the register's
    assert replaced["paid"] is False          # the file's DONE is not a payment


def test_paid_needs_a_proof_that_is_kept_with_the_challan_and_can_be_opened(client):
    headers = _headers(client)
    made = client.post(API, json=_body(), headers=headers).json()
    writer, out = PdfWriter(), io.BytesIO()
    writer.add_blank_page(width=100, height=100)
    writer.write(out)
    pdf = out.getvalue()

    no_proof = client.post(f"{API}/{made['id']}/payment", data={"note": "x"}, headers=headers)
    not_a_proof = client.post(f"{API}/{made['id']}/payment", files={"proof": ("proof.txt", b"hello")}, headers=headers)
    paid = client.post(f"{API}/{made['id']}/payment", files={"proof": ("receipt.pdf", pdf, "application/pdf")},
                       data={"note": "Paid online"}, headers=headers)
    opened = client.get(f"{API}/{made['id']}/proof?inline=true", headers=headers)

    assert no_proof.status_code == 422 and not_a_proof.status_code == 400
    assert paid.status_code == 200, paid.text
    row = paid.json()
    assert (row["paid"], row["proof"], row["payment_note"]) == (True, {"name": "receipt.pdf", "type": "application/pdf"}, "Paid online")
    assert row["paid_by"] == "challan-user@test.com" and row["paid_at"]
    assert opened.status_code == 200 and opened.content == pdf and opened.headers["content-type"] == "application/pdf"
    # An edit keeps it paid; undoing the payment takes the proof away.
    assert client.put(f"{API}/{made['id']}", json=_body(remarks="edited"), headers=headers).json()["paid"] is True
    undone = client.delete(f"{API}/{made['id']}/payment", headers=headers).json()
    assert (undone["paid"], undone["proof"], undone["paid_at"]) == (False, None, "")
    assert client.get(f"{API}/{made['id']}/proof", headers=headers).status_code == 404


def test_the_list_is_the_last_changed_first(client):
    headers = _headers(client)
    first = client.post(API, json=_body(challan_no="F1"), headers=headers).json()
    second = client.post(API, json=_body(challan_no="F2"), headers=headers).json()
    assert [row["id"] for row in client.get(API, headers=headers).json()["rows"]] == [second["id"], first["id"]]

    client.put(f"{API}/{first['id']}", json=_body(challan_no="F1", remarks="changed"), headers=headers)

    rows = client.get(API, headers=headers).json()["rows"]
    assert [row["id"] for row in rows] == [first["id"], second["id"]]
    assert rows[0]["updated_at"] >= rows[1]["updated_at"] and rows[0]["updated_by"] == "challan-user@test.com"


def test_the_list_is_the_offence_dates_asked_for_and_a_challan_with_no_date_rides_along(client):
    """The user, 23 Dec 2026: the register loaded whole was 554 KB an open and grows. The page asks for the dates
    in its From and To boxes; a challan with no offence date is one to fix and comes whatever the dates."""
    headers = _headers(client)
    november = client.post(API, json=_body(challan_no="N1", offence_at="2026-11-05T14:30"), headers=headers).json()
    october = client.post(API, json=_body(challan_no="O1", offence_at="2026-10-30T23:59"), headers=headers).json()
    undated = client.post(API, json=_body(challan_no="U1", offence_at=""), headers=headers).json()

    rows = client.get(API, params={"date_from": "2026-11-01", "date_to": "2026-11-30"}, headers=headers).json()["rows"]
    assert {row["id"] for row in rows} == {november["id"], undated["id"]}
    rows = client.get(API, params={"date_from": "2026-10-30", "date_to": "2026-10-30"}, headers=headers).json()["rows"]
    assert {row["id"] for row in rows} == {october["id"], undated["id"]}   # the whole of the To day counts
    assert len(client.get(API, headers=headers).json()["rows"]) == 3   # no dates: everything, as before
    assert client.get(API, params={"date_from": "2026-11-02", "date_to": "2026-11-01"}, headers=headers).status_code == 400


def test_done_or_paid_in_the_sheet_is_kept_as_a_note_and_never_marks_paid():
    book = Workbook()
    book.active.append(["Challan No", "Vehicle Number", "Offence Detail", "Status", "Make Payment"])
    book.active.append(["A1", "DL52GD9001", "OVER SPEED", "DONE/NO", None])
    book.active.append(["A2", "DL52GD9001", "OVER SPEED", "Sent to Virtual Court", "Paid Dwarka Court"])
    out = io.BytesIO()
    book.save(out)

    first, second = [data for data, _ in read_workbook(out.getvalue())[0]]

    assert (first.status, first.payment_note) == ("", "DONE/NO")
    assert (second.status, second.payment_note) == ("Sent to Virtual Court", "Paid Dwarka Court")


def test_the_quality_incentive_is_given_the_challans_debited_in_the_month_whatever_the_offence_date(client):
    from app.services.eee_taxi_challans import challans_by_driver
    headers = _headers(client)
    for number, when, driver, month in (("C1", "2026-10-31T10:00", "EEED/VK/9001", "2026-11"),   # October offence, Nov debit
                                        ("C2", "2026-11-30T23:59", "eeed-vk-9001", "2026-11"),
                                        ("C3", "2026-11-20T00:00", "EEED/VK/9001", "2026-12"),   # November offence, Dec debit
                                        ("C4", "2026-11-15T10:00", "EEED/VK/9002", "2026-11"),
                                        ("C5", "2026-11-16T10:00", "EEED/VK/9002", None),        # no debit month yet
                                        ("C6", "2026-11-16T10:00", "", None)):
        body = _body(challan_no=number, offence_at=when, driver_id=driver, **({"debit_month": month} if month else {}))
        assert client.post(API, json=body, headers=headers).status_code == 201

    with SessionLocal() as db:
        found = challans_by_driver(db, "2026-11")

    assert sorted(found) == ["EEEDVK9001", "EEEDVK9002"]
    assert sorted(challan["challan_no"] for challan in found["EEEDVK9001"]) == ["C1", "C2"]
    assert found["EEEDVK9002"] == [{"challan_no": "C4", "offence": "Red Light Jumping", "amount": 2000, "date": "2026-11-15"}]


def test_a_file_that_is_not_a_challan_list_is_refused_plainly(client):
    headers = _headers(client)

    wrong_type = client.post(f"{API}/upload", files={"file": ("list.csv", b"a,b")}, headers=headers)
    not_excel = client.post(f"{API}/upload", files={"file": ("list.xlsx", b"not a workbook")}, headers=headers)

    assert wrong_type.status_code == 400 and ".xlsx" in wrong_type.json()["detail"]
    assert not_excel.status_code == 400 and "not an Excel workbook" in not_excel.json()["detail"]


def test_a_debit_month_needs_a_driver_and_a_month_whose_salary_is_not_submitted(client):
    from app.models import EeeTaxiSalaryMonth
    headers = _headers(client)
    nobody = client.post(API, json=_body(challan_no="D1", debit_month="2026-11"), headers=headers)
    bad = client.post(API, json=_body(challan_no="D2", driver_id="EEED/VK/9001", debit_month="Nov"), headers=headers)
    with SessionLocal() as db:
        db.add(EeeTaxiSalaryMonth(month="2026-10", sheet={}, submitted_by="hr@test.com"))
        db.commit()
    try:
        too_late = client.post(API, json=_body(challan_no="D3", driver_id="EEED/VK/9001", debit_month="2026-10"), headers=headers)
        fine = client.post(API, json=_body(challan_no="D4", driver_id="EEED/VK/9001", debit_month="2026-11"), headers=headers)
    finally:
        with SessionLocal() as db:
            db.query(EeeTaxiSalaryMonth).delete()
            db.commit()

    assert nobody.status_code == 400 and "driver" in nobody.json()["detail"]
    assert bad.status_code == 422
    assert too_late.status_code == 400 and "already submitted" in too_late.json()["detail"]
    assert fine.status_code == 201 and fine.json()["debit_month"] == "2026-11"


def test_a_challan_debited_from_a_salary_keeps_its_driver_amount_and_month(client):
    headers = _headers(client)
    made = client.post(API, json=_body(driver_id="EEED/VK/9001", debit_month="2026-11"), headers=headers).json()
    with SessionLocal() as db:
        db.get(EeeTaxiChallan, made["id"]).debited_in, db.get(EeeTaxiChallan, made["id"]).driver_debit = "salary1", True
        db.commit()

    other_amount = client.put(f"{API}/{made['id']}", json=_body(driver_id="EEED/VK/9001", debit_month="2026-11", amount=1),
                              headers=headers)
    other_month = client.put(f"{API}/{made['id']}", json=_body(driver_id="EEED/VK/9001", debit_month="2026-12"), headers=headers)
    remark = client.put(f"{API}/{made['id']}", json=_body(driver_id="EEED/VK/9001", debit_month="2026-11", remarks="ok"),
                        headers=headers)

    assert other_amount.status_code == 400 and other_month.status_code == 400
    assert remark.status_code == 200 and (remark.json()["driver_debit"], remark.json()["debit_locked"]) == (True, True)
    # Nor is it deleted, but by an admin: the kept salary sheet still shows the debit, and this is what stands behind it.
    held = client.delete(f"{API}/{made['id']}", headers=headers)
    assert held.status_code == 400 and "An admin can" in held.json()["detail"]
    with SessionLocal() as db:
        db.query(User).filter(User.email == "challan-user@test.com").update({"role": UserRole.ADMIN})
        db.commit()
    assert client.delete(f"{API}/{made['id']}", headers=headers).status_code == 204
