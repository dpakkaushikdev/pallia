"""Uber and Rapido in the EEE-Taxi MIS (one row a driver a day) and the Driver Revenue report."""
import io
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.database import SessionLocal
from app.main import app
from app.models import EeeTaxiDriverMaster, EeeTaxiMisTrip, EeeTaxiPlatformEarning, EeeTaxiVehicleMaster, User, UserRole
from app.services.auth import get_password_hash
from app.services.eee_taxi_challans import Masters
from app.services.eee_taxi_contracts import CONTRACTS, contract_totals, months_counted
from app.services.eee_taxi_drivers import DriverRow
from app.services.eee_taxi_earnings import RAPIDO, UBER, Found, driver_key, month_range, place, read_uber_file, uber_range
from app.services.eee_taxi_mis import MIS_COLUMNS, parse_trip
from app.services.eee_taxi_mis_platforms import hours_number, same_driver, save_days
from app.services.eee_taxi_mis_query import fare_by_driver
from app.services.eee_taxi_revenue_report import DRIVER_COLUMNS, REPORT_COLUMNS
from scripts.move_earnings_to_mis import as_found
from scripts.load_revenue_workbook import fix_day, read_sheet, sheet_month

API = "/api/eee-taxi/revenue"
MIS = "/api/eee-taxi/mis"
DRIVERS = [DriverRow(name="TEST DRIVER", truein_id="EEED/VK/9001", mobile="9000000001", status="Active"),
           DriverRow(name="SECOND DRIVER", truein_id="EEED/VK/9002", mobile="9000000002", status="Active")]
UBER_HEAD = ("Driver first name,Driver surname,Driver Email,Driver Phone,Total Earnings,Earnings / hr,Cash Collected,Trips / hr,"
             "Hours Online,Hours on Trip,Hours on Job,Trips Taken,Confirmation Rate,Cancellation Rate")
UBER_FILE = "\n".join([
    UBER_HEAD,
    "TEST,DRIVER,one@test.com,9000000001,785.87,170.62,0.00,1.09,4.61,1.10,1.66,5,0.14,0.00",
    "SOMEONE,-,two@test.com,9111111111,279.93,103.12,284.92,0.37,2.71,0.73,0.96,1,0.12,0.80",
    "SECOND,DRIVER,three@test.com,9000000002,0.00,0.00,0.00,0.00,0.00,0.00,0.00,0,0.00,0.00",   # never online: nobody
]).encode()
UBER_NAME = "20261102-20261102-driver_performance-Test_Company.csv"
UBER_DAY = "2026-11-02"


def test_ubers_file_gives_the_day_from_its_name_and_a_row_for_each_driver_who_was_online():
    assert uber_range(UBER_NAME) == (date(2026, 11, 2), date(2026, 11, 2))
    assert uber_range("20261101-20261108-driver_performance.csv") == (date(2026, 11, 1), date(2026, 11, 8))
    assert uber_range("performance.csv") is None and uber_range("20269999-20261103-x.csv") is None

    found = read_uber_file(UBER_FILE, UBER_NAME, date(2026, 11, 2))

    assert [(item.name, item.phone, item.earnings, item.hours, item.trips) for item in found] == [
        ("TEST DRIVER", "9000000001", 785.87, 4.61, 5), ("SOMEONE", "9111111111", 279.93, 2.71, 1)]
    assert found[0].details["cash_collected"] == 0 and found[1].details == {
        "earnings_per_hour": 103.12, "cash_collected": 284.92, "trips_per_hour": 0.37, "hours_on_trip": 0.73, "hours_on_job": 0.96,
        "confirmation_rate": 0.12, "cancellation_rate": 0.8}
    with pytest.raises(ValueError, match="not Uber's driver performance file"):
        read_uber_file(b"Name,Amount\nA,1\n", "x.csv", date(2026, 11, 2))


def test_a_driver_is_placed_by_id_then_phone_and_keeps_one_key():
    masters = Masters(DRIVERS, [])

    assert place(masters, "EEED/VK/9001", "whoever", "") == ("EEED/VK/9001", "TEST DRIVER")
    assert place(masters, "EEED/VK/0000", "Typed Wrong", "9000000002.0") == ("EEED/VK/9002", "SECOND DRIVER")   # the ID is not his: the phone is
    assert place(masters, "", "Nobody Known", "9111111111") == ("", "Nobody Known")
    assert driver_key("eeed-vk-9001", "x", "") == "EEEDVK9001"
    assert driver_key("", "Nobody Known", "9111111111.0") == "P9111111111" and driver_key("", "Nobody Known", "") == "Nnobodyknown"
    assert month_range("2026-02") == (date(2026, 2, 1), date(2026, 2, 28))
    with pytest.raises(ValueError):
        month_range("soon")


def test_the_workbooks_sheets_are_read_by_their_own_month_and_turned_dates_put_right():
    assert sheet_month("Nov-26") == (2026, 11) and sheet_month("July-26") == (2026, 7) and sheet_month("Dev-26") == (2026, 12)
    assert sheet_month("Pivot Table 1") is None and sheet_month("Driver Master") is None
    assert fix_day(datetime(2026, 1, 11), 2026, 11) == date(2026, 11, 1)     # 1 Nov, kept as 11 Jan
    assert fix_day(datetime(2026, 11, 11), 2026, 11) == date(2026, 11, 11)
    assert fix_day("13/11/2026", 2026, 11) == date(2026, 11, 13) and fix_day("13-10-2026", 2026, 10) == date(2026, 10, 13)
    assert fix_day(datetime(2026, 3, 5), 2026, 11) is None and fix_day("soon", 2026, 11) is None

    rows = [("Date", "Driver Name", "Driver Phone", "Driver Code", "Repido Earning", "Repido Hours", "Uber Earning", "Earnings / hr",
             "Cash Collected", "Trips / hr", "Hours Online", "Hours on Trip", "Hours on Job", "Trips Taken", "Confirmation Rate",
             "Cancellation Rate", "Corporate Hour", "Corporate Revenue"),
            (datetime(2026, 1, 11), "Test Driver", 9000000001.0, "EEED/VK/9001", 136.0, 1.0, 1540.96, 159.64, 1078.62, 0.41, 9.65, 3.52,
             4.41, 4.0, 0.02, 0.0, 0.0, 0.0),
            ("13/11/2026", "Second Driver", 9000000002.0, None, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 9.0, 2817.0),
            (datetime(2026, 3, 5), "Second Driver", 9000000002.0, None, 0.0, 0.0, 200.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0)]

    found, refused = read_sheet(rows, 2026, 11, "Nov-26")

    assert [(item.platform, item.day, item.driver_id, item.earnings, item.hours, item.trips) for item in found] == [
        (UBER, date(2026, 11, 1), "EEED/VK/9001", 1540.96, 9.65, 4), (RAPIDO, date(2026, 11, 1), "EEED/VK/9001", 136.0, 1.0, None)]
    assert found[0].details["cash_collected"] == 1078.62 and found[0].phone == "9000000001.0"
    assert refused == ["Nov-26 row 4: date datetime.datetime(2026, 3, 5, 0, 0)"]   # corporate only is not a row; a wrong month is refused


# ---- the MIS row of a driver's day ----

def test_the_mis_keeps_its_columns_and_has_one_more_at_the_end_for_uber_and_rapido():
    # The user, 8 Dec 2026: the platforms' cash goes in Cash to be Collected, so Cash Collected is no MIS column.
    assert [heading for _, heading in MIS_COLUMNS][-2:] == ["B2C payment Status", "No of Trips"]
    assert len(MIS_COLUMNS) == 41

    day = parse_trip({"date": "2026-11-02", "company_name": "repido", "trip_fare": "937", "driver_hours": "3.27",
                      "no_of_trips": "4", "cash_collected": "120.50"})
    trip = parse_trip({"date": "2026-11-02", "company_name": "MMT", "trip_fare": "937", "no_of_trips": "4",
                       "platform_details": {"hours_on_trip": 1.0}})

    # A Rapido day's earnings are all cash, so they are the cash to be collected (the user, 8 Dec 2026).
    assert (day.company_name, day.status, day.missing, day.no_of_trips, day.cash_to_receive) == ("Rapido", "Closed", [], "4", "937")
    uber = parse_trip({"date": "2026-11-02", "company_name": "Uber", "trip_fare": "500", "cash_collected": "120.50"})
    assert uber.cash_to_receive == "120.5"   # a row saved before 8 Dec 2026 still reads
    assert parse_trip({"date": "2026-11-02", "company_name": "Uber"}).missing == ["Trip Fare"]
    # A corporate trip has neither column, and still needs its drop time and kms.
    assert (trip.no_of_trips, trip.platform_details, trip.status) == ("", {}, "Open")
    assert hours_number("4.61") == 4.61 and hours_number("4:30") == 4.5 and hours_number("") == 0 and hours_number("soon") == 0
    assert same_driver({"driver_id": "eeed-vk-9001"}, {"driver_id": "EEED/VK/9001", "driver_contact": "1"})
    assert same_driver({"driver_contact": "9111111111"}, {"driver_id": "EEED/VK/9005", "driver_contact": "09111111111"})
    assert not same_driver({"driver_id": "EEED/VK/9001"}, {"driver_id": "EEED/VK/9002"}) and not same_driver({}, {})
    # Two drivers the workbook gives one phone are still two; a row put right by hand is found by the file's phone.
    assert not same_driver({"driver_id": "EEED/VK/9001", "platform_phone": "9111111111"}, {"driver_id": "EEED/VK/9002", "platform_phone": "9111111111"})
    assert same_driver({"driver_id": "EEED/VK/9001", "driver_contact": "9000000001", "platform_phone": "9111111111"},
                       {"driver_id": "", "driver_contact": "9111111111", "platform_phone": "9111111111"})


# ---- the API ----

def _clear(db):
    db.query(EeeTaxiPlatformEarning).delete()
    db.query(EeeTaxiMisTrip).filter(EeeTaxiMisTrip.id.like("revenue-test-%")).delete(synchronize_session=False)
    db.query(EeeTaxiMisTrip).filter(EeeTaxiMisTrip.company_name.in_(("Uber", "Rapido"))).delete(synchronize_session=False)
    db.query(EeeTaxiDriverMaster).delete()
    db.query(EeeTaxiVehicleMaster).delete()


@pytest.fixture()
def client():
    with TestClient(app) as c:
        with SessionLocal() as db:
            _clear(db)
            db.add(EeeTaxiDriverMaster(id=1, rows=[driver.model_dump() for driver in DRIVERS]))
            db.commit()
        yield c
        with SessionLocal() as db:
            _clear(db)
            db.query(User).filter(User.email.like("revenue-%@test.com")).delete(synchronize_session=False)
            db.commit()


def _headers(client, email="revenue-user@test.com", permissions=("eee_taxi",)):
    with SessionLocal() as db:
        db.query(User).filter(User.email == email).delete()
        db.add(User(email=email, hashed_password=get_password_hash("Password123"), role=UserRole.USER, is_active=True,
                    permissions=list(permissions)))
        db.commit()
    token = client.post("/api/auth/login", json={"email": email, "password": "Password123"}).json()["access_token"]
    return {"Authorization": "Bearer " + token}


def _upload(client, headers, dry_run=False, name=UBER_NAME, content=UBER_FILE, day=UBER_DAY):
    return client.post(f"{MIS}/upload-uber", headers=headers, files={"file": (name, content, "text/csv")},
                       data={"dry_run": "true" if dry_run else "false", "day": day})


def _rapido(**more):
    """A driver's Rapido day, as typed in the MIS's New trip form."""
    return {"date": "2026-11-02", "company_name": "Rapido", "driver_id": "EEED/VK/9001", "trip_fare": "937", "driver_hours": "3.27",
            "no_of_trips": "4", "cab_no": "HR55ZZ0001", **more}


def _days(client, headers, company="Uber"):
    """The MIS rows of a platform in November, by driver name."""
    body = client.get(MIS, params={"date_from": "2026-11-01", "date_to": "2026-11-30", "company": company}, headers=headers).json()
    return {trip["driver_name"]: trip for trip in body["trips"]}


def test_uber_and_the_report_are_for_eee_taxi_users(client):
    other = _headers(client, "revenue-other@test.com", permissions=("billing",))

    assert client.get(f"{API}/report?month=2026-11").status_code == 401
    assert client.get(f"{API}/report?month=2026-11", headers=other).status_code == 403
    assert _upload(client, other).status_code == 403
    assert client.get(f"{API}/earnings?month=2026-11", headers=_headers(client)).status_code == 404   # the old page is gone


def test_ubers_file_is_checked_first_then_saved_as_mis_rows_and_a_second_upload_changes_nothing(client):
    headers = _headers(client)

    check = _upload(client, headers, dry_run=True).json()

    assert (check["dry_run"], check["day"], check["read"], check["added"]) == (True, "2026-11-02", 2, 2)
    assert check["amount"] == 1065.8 and check["not_in_master"] == ["SOMEONE (9111111111)"]
    assert _days(client, headers) == {}   # only a check

    saved = _upload(client, headers).json()
    again = _upload(client, headers).json()
    changed = _upload(client, headers, content=UBER_FILE.replace(b"785.87", b"800.00")).json()

    assert (saved["added"], again["added"], again["same"], changed["updated"], changed["same"]) == (2, 0, 2, 1, 1)
    rows = _days(client, headers)
    mine, other = rows["TEST DRIVER"], rows["SOMEONE"]
    assert (mine["driver_id"], mine["driver_contact"], mine["trip_fare"], mine["total_trip_fare"]) == ("EEED/VK/9001", "9000000001", "800", "800")
    assert (mine["driver_hours"], mine["no_of_trips"], mine["cash_to_receive"], mine["status"]) == ("4.61", "5", "0", "Closed")
    assert (mine["duty_closed_by"], mine["source"], mine["issues"]) == ("revenue-user@test.com", "uber_upload", [])   # no cab is not a problem
    assert mine["platform_details"]["hours_on_trip"] == 1.1 and "cash_collected" not in mine["platform_details"]
    assert (other["driver_id"], other["driver_contact"], other["no_of_trips"], other["cash_to_receive"]) == ("", "9111111111", "1", "284.92")
    assert other["issues"] == ["Driver not in driver master"]


def test_a_driver_saved_before_the_master_had_him_is_one_row_once_the_master_does(client):
    headers = _headers(client)
    _upload(client, headers)   # SOMEONE (9111111111) is not in the master: kept by phone
    with SessionLocal() as db:
        master = db.get(EeeTaxiDriverMaster, 1)
        master.rows = [*master.rows, DriverRow(name="SOME ONE", truein_id="EEED/VK/9005", mobile="9111111111", status="Active").model_dump()]
        db.commit()

    again = _upload(client, headers).json()
    typed = client.post(MIS, json=_rapido(company_name="Uber", driver_id="EEED/VK/9005"), headers=headers)

    assert (again["added"], again["updated"], again["same"], again["not_in_master"]) == (0, 1, 1, [])
    assert sorted((name, trip["driver_id"]) for name, trip in _days(client, headers).items()) == [
        ("SOME ONE", "EEED/VK/9005"), ("TEST DRIVER", "EEED/VK/9001")]
    assert typed.status_code == 409 and "one row a driver a day" in typed.json()["detail"]   # he has his Uber row for the day


def test_a_file_that_is_not_one_day_of_uber_is_refused(client):
    headers = _headers(client)

    week = _upload(client, headers, name="20261101-20261108-driver_performance.csv")
    three = _upload(client, headers, name="20261101-20261103-driver_performance.csv")
    no_name = _upload(client, headers, name="performance.csv")

    assert week.status_code == 400 and "01 Nov 2026 to 08 Nov 2026" in week.json()["detail"]
    assert three.status_code == 400 and "several days" in three.json()["detail"]
    assert no_name.status_code == 400 and "has no dates" in no_name.json()["detail"]
    assert _upload(client, headers, name="notes.pdf").status_code == 400
    assert _upload(client, headers, content=b"Name,Amount\nA,1\n").status_code == 400
    assert _upload(client, headers, name="29990101-29990102-driver_performance.csv").status_code == 400
    assert _upload(client, headers, content=UBER_HEAD.encode()).status_code == 400   # nobody online
    odd = _upload(client, headers, content=UBER_FILE.replace(b"785.87", b"Rs 785"))
    assert odd.status_code == 400 and "Row 2" in odd.json()["detail"] and "not a number" in odd.json()["detail"]


def test_rapido_is_a_client_of_the_new_trip_form_with_one_row_a_driver_a_day(client):
    headers = _headers(client)
    assert {"Uber", "Rapido"} <= set(client.get(f"{MIS}/lookups", headers=headers).json()["companies"])

    added = client.post(MIS, json=_rapido(), headers=headers)

    assert added.status_code == 201
    row = added.json()
    assert (row["driver_name"], row["driver_contact"], row["trip_fare"], row["driver_hours"], row["no_of_trips"]) == (
        "TEST DRIVER", "9000000001", "937", "3.27", "4")
    assert (row["status"], row["missing"], row["issues"], row["total_trip_fare"]) == ("Closed", [], [], "937")
    assert client.post(MIS, json=_rapido(), headers=headers).status_code == 409                        # the same day again
    assert client.post(MIS, json=_rapido(company_name="Uber"), headers=headers).status_code == 201     # Uber is its own row
    assert client.post(MIS, json=_rapido(date="2026-11-03"), headers=headers).status_code == 201       # and so is the next day
    assert client.post(MIS, json=_rapido(trip_fare="lots"), headers=headers).status_code == 422

    changed = client.put(f"{MIS}/{row['id']}", json=_rapido(trip_fare="950", date="2026-11-04"), headers=headers)
    clash = client.put(f"{MIS}/{row['id']}", json=_rapido(date="2026-11-03"), headers=headers)

    assert changed.status_code == 200 and (changed.json()["trip_fare"], changed.json()["date"]) == ("950", "2026-11-04")
    assert clash.status_code == 409
    listed = client.get(MIS, params={"date_from": "2026-11-01", "date_to": "2026-11-30", "view": "closed"}, headers=headers).json()
    assert listed["total"] == 3 and listed["summary"]["need_fixing"] == 0   # closed on the fare alone, and no cab is not a problem


def test_ubers_other_figures_stay_on_the_row_when_it_is_edited_in_the_form(client):
    headers = _headers(client)
    _upload(client, headers)
    row = _days(client, headers)["TEST DRIVER"]
    sent = {key: row[key] for key, _ in MIS_COLUMNS} | {"remarks": "checked"}   # what the form sends: the sheet's columns

    changed = client.put(f"{MIS}/{row['id']}", json=sent, headers=headers).json()
    again = _upload(client, headers).json()

    assert changed["remarks"] == "checked" and changed["platform_details"] == row["platform_details"]
    assert again["same"] == 2 and _days(client, headers)["TEST DRIVER"]["remarks"] == "checked"   # the file does not undo the remark


def test_a_driver_put_right_by_hand_stays_when_the_file_is_uploaded_again(client):
    headers = _headers(client)
    _upload(client, headers)
    row = _days(client, headers)["SOMEONE"]   # the master has nobody with the phone in Uber's file
    sent = {key: row[key] for key, _ in MIS_COLUMNS} | {"driver_id": "EEED/VK/9002", "driver_name": "Second Driver"}

    fixed = client.put(f"{MIS}/{row['id']}", json=sent, headers=headers).json()
    again = _upload(client, headers, content=UBER_FILE.replace(b"279.93", b"300.00")).json()

    assert (fixed["driver_name"], fixed["driver_contact"], fixed["platform_phone"], fixed["issues"]) == ("SECOND DRIVER", "9000000002", "9111111111", [])
    assert (again["added"], again["updated"], again["same"], again["not_in_master"]) == (0, 1, 1, [])   # found again by the file's phone
    rows = _days(client, headers)
    assert sorted(rows) == ["SECOND DRIVER", "TEST DRIVER"]
    assert (rows["SECOND DRIVER"]["driver_id"], rows["SECOND DRIVER"]["trip_fare"]) == ("EEED/VK/9002", "300")


def _trip(number, driver_id, fare, day="2026-11-02", **more):
    return EeeTaxiMisTrip(id=f"revenue-test-{number}", company_name="MMT", trip_date=date.fromisoformat(day), source="manual",
                          created_by="test", data={"driver_id": driver_id, "trip_fare": fare, **more})


def test_the_report_has_a_row_a_driver_a_day_with_uber_rapido_and_the_mis_together(client):
    headers = _headers(client)
    _upload(client, headers)
    client.post(MIS, json=_rapido(), headers=headers)
    with SessionLocal() as db:
        db.add_all([
            _trip(1, "eeed-vk-9001", "1000", pickup_time="09:00", drop_time="11:30"),
            _trip(2, "EEED/VK/9001", "500.50", pickup_time="23:00", drop_time="01:00"),          # over midnight: 2 hours
            _trip(3, "N/A", "700", driver_name="Second Driver", pickup_time="10:00", drop_time=""),   # still open: no hours
            _trip(4, "", "9000", hired="Yes", driver_name="Vendor Man"),
            _trip(5, "EEED/VK/9002", "300", day="2026-11-03", pickup_time="08:00", drop_time="09:00", trip_end_date="2027-11-03"),
            _trip(6, "EEED/VK/9002", "50", day="2026-12-01"),
        ])
        db.commit()

    body = client.get(f"{API}/report?month=2026-11", headers=headers).json()

    rows = {(row["date"], row["driver_name"]): row for row in body["rows"]}
    assert list(rows) == [("2026-11-02", "SECOND DRIVER"), ("2026-11-02", "SOMEONE"), ("2026-11-02", "TEST DRIVER"), ("2026-11-03", "SECOND DRIVER")]
    mine = rows[("2026-11-02", "TEST DRIVER")]
    assert (mine["driver_code"], mine["driver_phone"]) == ("EEED/VK/9001", "9000000001")
    assert (mine["rapido_earning"], mine["rapido_hours"], mine["uber_earning"], mine["hours_online"], mine["trips_taken"]) == (937, 3.27, 785.87, 4.61, 5)
    assert (mine["earnings_per_hour"], mine["hours_on_trip"], mine["confirmation_rate"]) == (170.62, 1.1, 0.14)   # Uber's own figures
    assert (mine["corporate_revenue"], mine["corporate_trips"], mine["corporate_hour"]) == (1500.5, 2, 4.5)       # the two MMT trips only
    assert (mine["total_hours"], mine["total_revenue"], mine["eph"]) == (12.38, 3223.37, 260.37)
    assert (mine["bench"], mine["ot"], mine["bench_hour"], mine["truein_hours"], mine["ot_after"]) == (None, None, None, None, None)
    assert mine["updated_by"] == "revenue-user@test.com"
    second = rows[("2026-11-02", "SECOND DRIVER")]
    assert (second["driver_code"], second["corporate_revenue"], second["corporate_hour"], second["uber_earning"]) == ("EEED/VK/9002", 700, 0, 0)
    someone = rows[("2026-11-02", "SOMEONE")]
    assert (someone["driver_code"], someone["cash_collected"], someone["corporate_trips"]) == ("", 284.92, 0)
    assert rows[("2026-11-03", "SECOND DRIVER")]["corporate_hour"] == 0   # a year-long trip
    assert body["hired_left_out"] == {"trips": 1, "fare": 9000.0}
    assert body["totals"]["corporate_revenue"] == 2500.5 and body["totals"]["uber_earning"] == 1065.8 and body["totals"]["drivers"] == 3
    assert (body["totals"]["uber_days"], body["totals"]["rapido_days"], body["totals"]["no_code"]) == (1, 1, 1)
    assert [heading for _, heading in body["columns"]] == [heading for _, heading in REPORT_COLUMNS]


def _day(number, company, day, fare, trips=""):
    return EeeTaxiMisTrip(id=f"revenue-test-{number}", company_name=company, trip_date=date.fromisoformat(day), source="manual",
                          created_by="test", data={"driver_id": "EEED/VK/9001", "trip_fare": fare, "no_of_trips": trips})


def test_the_mis_dashboard_keeps_corporate_apart_and_adds_up_uber_and_rapido(client):
    headers = _headers(client)
    with SessionLocal() as db:
        db.add_all([
            _day(1, "Uber", "2026-11-02", "800.50", "5"), _day(2, "Uber", "2026-11-30", "200", "2"),
            _day(3, "Uber", "2026-12-01", "100", "1"), _day(4, "Uber", "2025-11-05", "50", "1"),
            _day(5, "Rapido", "2026-11-02", "300", "4"), _day(6, "Rapido", "2026-11-03", "150"),   # no trip count kept
            _trip(7, "EEED/VK/9001", "1000", drop_time="11:00", total_kms="40"), _trip(8, "EEED/VK/9002", "", day="2026-11-04"),
        ])
        db.commit()
    read = lambda **params: client.get(f"{MIS}/dashboard", params=params, headers=headers).json()   # noqa: E731

    november = read(year=2026, month=11)

    assert november["uber"] == {"earnings": 1000.5, "trips": 7, "entries": 2, "no_trip_count": 0}
    assert november["rapido"] == {"earnings": 450.0, "trips": 4, "entries": 2, "no_trip_count": 1}
    assert (november["trips"], november["closed"], november["open"], november["trip_fare"], november["total_kms"]) == (2, 1, 1, 1000.0, 40.0)
    assert (read(year=2026)["uber"]["earnings"], read(month=11)["uber"]["earnings"], read()["uber"]["earnings"]) == (1100.5, 1050.5, 1150.5)
    assert read(year=2024)["rapido"] == {"earnings": 0.0, "trips": 0, "entries": 0, "no_trip_count": 0}
    groups = client.get(f"{MIS}/summary", params={"group": "company_name", "date_from": "2026-11-01", "date_to": "2026-11-30"},
                        headers=headers).json()["groups"]
    assert {group["name"]: (group["trips"], group["open"]) for group in groups} == {"Uber": (7, 0), "Rapido": (4, 0), "MMT": (2, 1)}
    with SessionLocal() as db:   # the salary sheet's revenue is Corp + Uber + Rapido, and its trips count the rides
        earned = fare_by_driver(db, date(2026, 11, 1), date(2026, 11, 30))
    assert earned["EEEDVK9001"] == {"fare": 2450.5, "trips": 12} and earned["EEEDVK9002"] == {"fare": 0.0, "trips": 1}


def test_a_fixed_monthly_contract_is_counted_by_the_days_of_the_month_in_progress(client):
    """The user, 22 Dec 2026: "dont who 100000 at once better use number of days in month". A fixed
    contract is earned over its month, so the month in progress counts by its days -- on 3 December that
    is 3/31 -- and December's revenue no longer jumps by ten lakh on the 1st. A month that is over
    counts in full, so nothing about a closed month or a past year moves."""
    first, today = date(2026, 1, 1), date(2026, 12, 3)

    assert months_counted(first, today, 2026, 11) == 1                       # a month that is over
    assert months_counted(first, today, 2026, 12) == 3 / 31                  # the month in progress
    assert months_counted(first, today, 2026, None) == 11 + 3 / 31
    assert months_counted(first, today, None, None) == 11 + 3 / 31
    assert months_counted(first, today, 2025, 12) == 0 and months_counted(first, today, 2027, 1) == 0 and months_counted(first, today, 2025, None) == 0
    assert months_counted(first, date(2027, 2, 1), None, 1) == 2             # two whole Januaries
    assert months_counted(first, date(2027, 2, 28), None, None) == 13 + 1    # February 2027 is over on the 28th
    tata = CONTRACTS[0]
    assert (tata.name, tata.basic, tata.billed, tata.billed - tata.tds) == ("Tata Play ETS", 1_000_000, 1_204_000, 1_183_520)
    # 31 March is the whole of March, so January to March is three months and nothing is pro-rated.
    assert contract_totals(2026, None, date(2026, 3, 31)) == [
        {"name": "Tata Play ETS", "months": 3, "monthly": 1_000_000, "revenue": 3_000_000,
         "billing": 3_612_000, "days": 31, "days_in_month": 31}]
    # Half way through a month, half the money, and the card is told the days so it can say so.
    half = contract_totals(2026, 4, date(2026, 4, 15))[0]
    assert (half["months"], half["revenue"], half["days"], half["days_in_month"]) == (0.5, 500_000, 15, 30)

    body = client.get(f"{MIS}/dashboard", params={"year": 2026, "month": 1}, headers=_headers(client)).json()
    before = client.get(f"{MIS}/dashboard", params={"year": 2025}, headers=_headers(client)).json()

    assert body["contracts"][0]["name"] == "Tata Play ETS" and body["contracts"][0]["months"] == 1
    assert body["contracts"][0]["revenue"] == 1_000_000 and body["contracts"][0]["billing"] == 1_204_000
    assert before["contracts"][0]["months"] == 0 and body["trip_fare"] == 0   # not mixed into the trips' own fare


def test_the_earnings_kept_on_the_old_page_move_into_the_mis_once(client):
    headers = _headers(client)
    kept = [
        EeeTaxiPlatformEarning(platform=UBER, day=date(2026, 11, 2), driver_key="EEEDVK9001", driver_id="EEED/VK/9001", driver_name="Test Driver",
                               driver_phone="9000000001", earnings=785.87, hours=4.61, trips=5, source="upload", created_by="first@test.com",
                               details={"cash_collected": 120.0, "hours_on_trip": 1.1}),
        EeeTaxiPlatformEarning(platform=RAPIDO, day=date(2026, 11, 2), driver_key="P9111111111", driver_name="Someone", driver_phone="9111111111",
                               earnings=136, hours=1, trips=None, source="workbook", created_by="revenue-workbook"),
    ]
    with SessionLocal() as db:
        masters = Masters.build(db)
        first = save_days(db, [as_found(row) for row in kept], masters, "mover", "workbook")
        again = save_days(db, [as_found(row) for row in kept], masters, "mover", "workbook")
        db.commit()

    assert (first["added"], again["added"], again["same"]) == (2, 0, 2)
    with SessionLocal() as db:   # two drivers the workbook gives one phone on the same day stay two rows
        pair = [Found(UBER, date(2026, 11, 9), "Test Driver", "9000000001", 500, 2, 3, driver_id="EEED/VK/9001"),
                Found(UBER, date(2026, 11, 9), "Second Driver", "9000000001", 700, 3, 4, driver_id="EEED/VK/9002")]
        shared = save_days(db, pair, Masters.build(db), "mover", "workbook")
        db.commit()
    assert (shared["added"], shared["updated"]) == (2, 0)
    uber, rapido = _days(client, headers)["TEST DRIVER"], _days(client, headers, "Rapido")["Someone"]
    assert (uber["trip_fare"], uber["driver_hours"], uber["no_of_trips"], uber["cash_to_receive"]) == ("785.87", "4.61", "5", "120")
    assert (rapido["trip_fare"], rapido["driver_hours"], rapido["no_of_trips"], rapido["driver_id"], rapido["status"]) == ("136", "1", "", "", "Closed")


def test_the_report_downloads_as_excel_in_the_workbooks_columns(client):
    headers = _headers(client)
    _upload(client, headers)

    response = client.get(f"{API}/report/export?month=2026-11", headers=headers)

    assert response.status_code == 200 and 'filename="Driver_Revenue_Nov-26.xlsx"' in response.headers["content-disposition"]
    page = load_workbook(io.BytesIO(response.content))["Nov-26"]
    rows = list(page.iter_rows(values_only=True))
    assert list(rows[0][:7]) == ["Date", "Driver Name", "Driver Phone", "Driver Code", "Rapido Earning", "Rapido Hours", "Uber Earning"]
    assert list(rows[0][16:]) == ["Corporate Hour", "Corporate Revenue", "No. of Trips", "Bench", "OT", "Bench Hour", "Truein Hours",
                                  "Total Hours", "Total Revenue", "OT", "EPH", "Updated By"]
    assert rows[1][0] == datetime(2026, 11, 2) and rows[1][1] == "SOMEONE" and rows[1][6] == 279.93 and rows[1][19] is None
    assert len(rows) == 3


def test_the_excel_has_a_row_a_driver_with_the_maintenance_runs_in_it_and_named(client):
    """The user, 24 Dec 2026: "in download excel let user fetch the Driver revenue table", and a run to the workshop
    stays in the driver's revenue though it is no income of ours."""
    headers = _headers(client)
    _ready(client, headers)
    with SessionLocal() as db:
        db.add(_corp(15, "EEED/VK/9001", "350", "Maintenance", day="2026-11-03", pickup_time="15:00", drop_time="16:00"))
        db.commit()
    body = _picked(client, headers)
    assert body["totals"]["maintenance"] == 350
    book = load_workbook(io.BytesIO(client.get(f"{API}/report/export?month=2026-11", headers=headers).content))
    assert book.sheetnames == ["Nov-26", "Drivers", "About"]
    head, *rows, total = book["Drivers"].iter_rows(values_only=True)
    assert head == tuple(name for _, name in DRIVER_COLUMNS)
    lines = {row[1]: dict(zip(head, row)) for row in rows}
    for code, line in lines.items():
        mine = [row for row in body["rows"] if row["driver_code"] == (code or "")]
        assert line["Days"] == len(mine) and line["Total Revenue"] == round(sum(row["total_revenue"] for row in mine), 2)
        assert line["Total Revenue"] == round(line["Corporate Revenue"] + line["Uber"] + line["Rapido"], 2)
        assert line["Earnings an hour"] == (round(line["Total Revenue"] / line["Total Hours"], 2) if line["Total Hours"] else 0)
    assert lines["EEED/VK/9001"]["Of it Maintenance runs"] == 350 and lines["EEED/VK/9001"]["Corporate Revenue"] == 1750
    assert rows == sorted(rows, key=lambda row: -row[13])                       # the best first, as on the page
    assert total[0] == "Total" and total[13] == body["totals"]["total_revenue"] and total[15] == 350


def test_the_mis_download_has_no_of_trips_last_and_ubers_cash_as_cash_to_be_collected(client):
    headers = _headers(client)
    _upload(client, headers)

    response = client.get(f"{MIS}/export", params={"date_from": "2026-11-02", "date_to": "2026-11-02", "company": "Uber"}, headers=headers)

    rows = list(load_workbook(io.BytesIO(response.content)).active.iter_rows(values_only=True))
    head = next(row for row in rows if "No of Trips" in row)
    someone = next(row for row in rows if "SOMEONE" in row)
    cash = [" ".join(str(text).split()) for text in head].index("Cash to be Collected")
    assert head[-1] == "No of Trips" and "Cash Collected" not in head and head[7] == "Company Name"
    assert (someone[7], someone[cash], someone[-1]) == ("Uber", 284.92, 1)


def test_platform_cash_is_moved_into_cash_to_be_collected_once():
    from scripts.move_platform_cash import moved_cash

    uber = moved_cash("Uber", {"trip_fare": "785", "cash_collected": "120"})
    rapido = moved_cash("Rapido", {"trip_fare": "937", "cash_collected": ""})
    assert uber == {"trip_fare": "785", "cash_to_receive": "120"}
    assert rapido == {"trip_fare": "937", "cash_to_receive": "937"}
    assert moved_cash("Uber", uber) is None and moved_cash("Rapido", rapido) is None


def test_the_day_of_the_files_name_must_be_over(client):
    """The user, 10 Dec 2026: the first date of the name is the day of the trips (a day's file ends at 4 am the next
    morning, so it is named that day to the next). The day must be over; nothing is saved by a refused file."""
    from datetime import timedelta

    from app.services.eee_taxi_mis_query import ist_today

    headers = _headers(client)
    today = ist_today()
    tomorrow, yesterday = today + timedelta(days=1), today - timedelta(days=1)
    not_over = _upload(client, headers, name=f"{today:%Y%m%d}-{tomorrow:%Y%m%d}-driver_performance.csv")
    over = _upload(client, headers, name=f"{yesterday:%Y%m%d}-{today:%Y%m%d}-driver_performance.csv", dry_run=True)

    assert not_over.status_code == 400 and "is not over yet" in not_over.json()["detail"]
    assert over.status_code == 200 and over.json()["day"] == yesterday.isoformat()
    assert _days(client, headers) == {}


def test_ubers_day_is_the_first_date_of_the_files_name_and_no_date_is_asked(client):
    headers = _headers(client)

    check = _upload(client, headers, dry_run=True, name="20261102-20261103-driver_performance-Test_Company.csv", day="").json()

    assert (check["day"], check["added"]) == ("2026-11-02", 2)   # the 2nd's trips, those up to 4 am on the 3rd included


def test_a_row_with_the_same_figures_as_one_of_the_two_days_before_is_left_out_and_named(client):
    """A repeat is the row's problem, not the file's (the user, 19 Dec 2026: "just bcos a driver had a negative
    amount you stopped whole upload isnt right way to do it ... he can accept and upload all rows except the
    one with error"). Until then any repeat refused the whole upload with a 409."""
    headers = _headers(client)
    _upload(client, headers)   # the 2nd

    next_day = _upload(client, headers, dry_run=True, name="20261103-20261104-driver_performance.csv")
    two_on = _upload(client, headers, dry_run=True, name="20261104-20261105-driver_performance.csv")
    three_on = _upload(client, headers, dry_run=True, name="20261105-20261106-driver_performance.csv")
    changed = _upload(client, headers, dry_run=True, name="20261103-20261104-driver_performance.csv",
                      content=UBER_FILE.replace(b"785.87", b"800.00"))
    same_day = _upload(client, headers)

    assert next_day.status_code == 200
    out = next_day.json()
    assert (out["added"], len(out["rejected"])) == (0, 2)       # both drivers repeat, so nothing is left to add
    assert {one["driver"] for one in out["rejected"]} == {"TEST DRIVER", "SOMEONE"}
    assert "02 Nov 2026" in out["rejected"][0]["reason"]
    assert two_on.json()["rejected"] and not three_on.json()["rejected"]   # only the two days before are checked
    moved = changed.json()
    assert (moved["added"], [one["driver"] for one in moved["rejected"]]) == (1, ["SOMEONE"])   # the changed row goes in
    assert same_day.status_code == 200 and same_day.json()["same"] == 2   # the day itself again is an update, as before


def test_a_row_the_mis_cannot_take_is_named_with_its_reason_and_the_rest_still_go_in(client):
    """Uber's file of 18 Dec 2026 had SACHIN KUMAR on -15.00 earnings — a clawback, where they took back more
    than he made. parse_trip refuses a negative amount, and nothing caught it, so the upload answered 500 with
    no reason at all. The row is now named and left out, and the day's other drivers are added."""
    headers = _headers(client)
    content = UBER_FILE + b"\nSACHIN,KUMAR,four@test.com,9444444444,-15.00,-64.59,0.00,0.00,0.23,0.00,0.00,0,0.00,0.00"

    check = _upload(client, headers, dry_run=True, content=content)

    assert check.status_code == 200, check.text
    body = check.json()
    # read is the drivers who were online: the file's all-zero row is dropped before this, so 3 of the 4.
    assert body["read"] == 3 and body["added"] == 2 and body["skipped"] == 1
    assert [one["driver"] for one in body["rejected"]] == ["SACHIN KUMAR"]
    assert "-15" in body["rejected"][0]["reason"]
    assert _upload(client, headers, content=content).json()["added"] == 2       # and adding them really works
    rows = client.get(MIS, headers=headers, params={"company_name": "Uber"}).json()["trips"]
    assert "SACHIN KUMAR" not in {row["driver_name"] for row in rows}


# ── The period and the chips (the user, 19 Dec 2026) ─────────────────────────

def _corp(number, driver_id, fare, company, day="2026-11-02", **more):
    """A corporate trip of a named client: _trip puts all it is given into the trip's data."""
    trip = _trip(number, driver_id, fare, day=day, **more)
    trip.company_name = company
    return trip


def _fleet(db, cabs):
    db.query(EeeTaxiVehicleMaster).delete()
    db.add(EeeTaxiVehicleMaster(id=1, rows=[{"vehicle_no": plate, "make": make} for plate, make in cabs]))


def _picked(client, headers, **more):
    """The report for 2 to 3 November, narrowed as the page's chips would be."""
    return client.get(f"{API}/report", headers=headers,
                      params={"date_from": "2026-11-02", "date_to": "2026-11-03", **more}).json()


def _ready(client, headers):
    """One Uber day, one Rapido day and four corporate trips over two cabs and two clients."""
    _upload(client, headers)
    client.post(MIS, json=_rapido(), headers=headers)
    with SessionLocal() as db:
        _fleet(db, [("HR55ZZ0001", "TIGOR-EV"), ("HR55ZZ0002", "CITREON -EC3")])
        db.add_all([
            _corp(11, "EEED/VK/9001", "1000", "MMT", pickup_time="09:00", drop_time="11:00", cab_no="HR55ZZ0001"),
            _corp(12, "EEED/VK/9001", "400", "PWC", pickup_time="12:00", drop_time="13:00", cab_no="HR55ZZ0002"),
            _corp(13, "EEED/VK/9002", "600", "MMT", day="2026-11-03", pickup_time="08:00", drop_time="09:00",
                  cab_no="HR55ZZ0002"),
            _corp(14, "EEED/VK/9002", "250", "MMT", day="2026-11-03", pickup_time="10:00", drop_time="11:00",
                  cab_no="HR99ZZ9999"),       # a plate the master does not have: no model of ours
        ])
        db.commit()


def test_the_report_takes_a_date_range_as_well_as_a_month(client):
    headers = _headers(client)
    _ready(client, headers)

    whole = client.get(f"{API}/report?month=2026-11", headers=headers).json()
    ranged = _picked(client, headers)
    assert (ranged["from"], ranged["to"]) == ("2026-11-02", "2026-11-03")
    assert ranged["totals"]["total_revenue"] == whole["totals"]["total_revenue"]   # the month has nothing else

    one_day = client.get(f"{API}/report", headers=headers,
                         params={"date_from": "2026-11-03", "date_to": "2026-11-03"}).json()
    assert {row["date"] for row in one_day["rows"]} == {"2026-11-03"}
    assert one_day["totals"]["corporate_revenue"] == 850      # the two trips of the 3rd

    assert client.get(f"{API}/report", headers=headers,
                      params={"date_from": "2026-11-03", "date_to": "2026-11-02"}).status_code == 400
    assert client.get(f"{API}/report", headers=headers, params={"date_from": "2026-11-02"}).status_code == 400
    assert client.get(f"{API}/report", headers=headers,
                      params={"date_from": "2020-01-01", "date_to": "2026-11-02"}).status_code == 400
    assert client.get(f"{API}/report", headers=headers).status_code == 400


def test_a_client_picked_shows_that_clients_money_alone(client):
    """The user, 19 Dec 2026: picking a client narrows the figures, so Uber and Rapido fall to zero."""
    headers = _headers(client)
    _ready(client, headers)

    everything = _picked(client, headers)
    assert {name for name, _money, _trips in everything["choices"]["clients"]} == {"MMT", "PWC", "Uber", "Rapido"}

    pwc = _picked(client, headers, clients="PWC")
    assert pwc["picked"]["clients"] == ["PWC"]
    assert (pwc["totals"]["corporate_revenue"], pwc["totals"]["uber_earning"], pwc["totals"]["rapido_earning"]) == (400, 0, 0)
    assert pwc["totals"]["total_revenue"] == 400 and pwc["totals"]["corporate_trips"] == 1
    assert [row["driver_name"] for row in pwc["rows"]] == ["TEST DRIVER"]
    kept = pwc["rows"][0]
    assert (kept["hours_online"], kept["trips_taken"], kept["cash_collected"]) == (0, 0, 0)   # the Uber columns go with Uber
    assert kept["corporate_hour"] == 1 and kept["eph"] == 400

    both = _picked(client, headers, clients=["PWC", "Uber"])
    assert both["totals"]["uber_earning"] == 1065.8 and both["totals"]["corporate_revenue"] == 400


def test_a_cab_model_is_the_makes_of_the_vehicle_master(client):
    """The user, 19 Dec 2026: "Master just have two Tigor and Citeron"; BYD and MGZS are hired cabs, and a
    hired trip is left out of this report, so a plate the master does not hold has no model here."""
    headers = _headers(client)
    _ready(client, headers)

    choices = _picked(client, headers)["choices"]["models"]
    assert {name for name, _money, _trips in choices} == {"TIGOR-EV", "CITREON -EC3", ""}

    # The Rapido day was driven in the Tigor too, so picking that model keeps its earnings with the trip's.
    tigor = _picked(client, headers, models="TIGOR-EV")
    assert (tigor["totals"]["corporate_revenue"], tigor["totals"]["rapido_earning"]) == (1000, 937)
    assert tigor["totals"]["uber_earning"] == 0          # the Uber day names no cab
    citroen = _picked(client, headers, models="CITREON -EC3")
    assert citroen["totals"]["corporate_revenue"] == 1000      # 400 on the 2nd and 600 on the 3rd
    assert {row["driver_name"] for row in citroen["rows"]} == {"TEST DRIVER", "SECOND DRIVER"}

    # A client and a model together are both asked of the same trip.
    assert _picked(client, headers, clients="PWC", models="TIGOR-EV")["rows"] == []


def test_a_team_is_the_drivers_department_in_truein(client):
    headers = _headers(client)
    with SessionLocal() as db:
        db.query(EeeTaxiDriverMaster).delete()
        db.add(EeeTaxiDriverMaster(id=1, rows=[
            {**DRIVERS[0].model_dump(), "department": "ETS"},
            {**DRIVERS[1].model_dump(), "department": "ADHOC"},
        ]))
        db.commit()
    _ready(client, headers)

    assert {name for name, _drivers in _picked(client, headers)["choices"]["teams"]} >= {"ETS", "ADHOC"}
    ets = _picked(client, headers, teams="ETS")
    assert {row["driver_name"] for row in ets["rows"]} == {"TEST DRIVER"}
    assert ets["totals"]["corporate_revenue"] == 1400          # his two trips, both clients


def test_the_excel_follows_the_chips_and_says_so(client):
    headers = _headers(client)
    _ready(client, headers)

    got = client.get(f"{API}/report/export", headers=headers,
                     params={"date_from": "2026-11-02", "date_to": "2026-11-03", "clients": "PWC"})
    assert got.status_code == 200
    assert "Driver_Revenue_2026-11-02_2026-11-03.xlsx" in got.headers["content-disposition"]
    whole = client.get(f"{API}/report/export", headers=headers, params={"month": "2026-11"})
    assert "Driver_Revenue_Nov-26.xlsx" in whole.headers["content-disposition"]     # a whole month keeps its name
    book = load_workbook(io.BytesIO(got.content))
    page = book[book.sheetnames[0]]
    assert page.max_row == 2                                   # the heading and the one driver left
    about = " ".join(str(row[0].value) for row in book["About"].iter_rows())
    assert "Clients: PWC" in about


def test_the_page_is_told_which_columns_go_with_a_platform(client):
    """The page narrows in the browser; it must drop exactly the columns the server would."""
    headers = _headers(client)
    _ready(client, headers)
    keys = _picked(client, headers)["narrow_keys"]
    assert keys["uber_name"] == "Uber" and keys["rapido_name"] == "Rapido"
    assert set(keys["platforms"]) == {"Uber", "Rapido"}
    assert "uber_earning" in keys["uber"] and "hours_online" in keys["uber"] and "cash_collected" in keys["uber"]
    assert keys["rapido"] == ["rapido_earning", "rapido_hours"]
    assert "corporate_revenue" not in keys["uber"]
