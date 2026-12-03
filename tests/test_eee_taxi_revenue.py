"""EEE-Taxi Uber & Rapido earnings and the Driver Revenue report."""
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
from app.services.eee_taxi_drivers import DriverRow
from app.services.eee_taxi_earnings import RAPIDO, UBER, Found, driver_key, month_range, place, read_uber_file, uber_days
from app.services.eee_taxi_revenue_report import REPORT_COLUMNS
from scripts.load_revenue_workbook import fix_day, read_sheet, sheet_month

API = "/api/eee-taxi/revenue"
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
UBER_NAME = "20261102-20261103-driver_performance-Test_Company.csv"


def test_ubers_file_gives_the_day_from_its_name_and_a_row_for_each_driver_who_was_online():
    assert uber_days(UBER_NAME) == (date(2026, 11, 2), 1)
    assert uber_days("20261101-20261108-driver_performance.csv") == (date(2026, 11, 1), 7)
    assert uber_days("performance.csv") is None and uber_days("20269999-20261103-x.csv") is None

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


# ---- the API ----

def _clear(db):
    db.query(EeeTaxiPlatformEarning).delete()
    db.query(EeeTaxiMisTrip).filter(EeeTaxiMisTrip.id.like("revenue-test-%")).delete(synchronize_session=False)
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


def _upload(client, headers, dry_run=False, name=UBER_NAME, content=UBER_FILE, day=""):
    return client.post(f"{API}/uber/upload", headers=headers, files={"file": (name, content, "text/csv")},
                       data={"dry_run": "true" if dry_run else "false", "day": day})


def _rapido(**more):
    return {"platform": "rapido", "day": "2026-11-02", "driver_id": "EEED/VK/9001", "earnings": 937, "hours": 3.27, "trips": 4, **more}


def test_earnings_are_for_eee_taxi_users(client):
    assert client.get(f"{API}/earnings?month=2026-11").status_code == 401
    other = _headers(client, "revenue-other@test.com", permissions=("billing",))
    assert client.get(f"{API}/earnings?month=2026-11", headers=other).status_code == 403
    assert client.get(f"{API}/report?month=2026-11", headers=other).status_code == 403
    assert _upload(client, other).status_code == 403


def test_ubers_file_is_checked_first_then_saved_and_a_second_upload_changes_nothing(client):
    headers = _headers(client)

    check = _upload(client, headers, dry_run=True).json()

    assert (check["dry_run"], check["day"], check["day_from_name"], check["read"], check["added"]) == (True, "2026-11-02", True, 2, 2)
    assert check["amount"] == 1065.8 and check["not_in_master"] == ["SOMEONE (9111111111)"]
    assert client.get(f"{API}/earnings?month=2026-11", headers=headers).json()["rows"] == []   # only a check

    saved = _upload(client, headers).json()
    again = _upload(client, headers).json()
    changed = _upload(client, headers, content=UBER_FILE.replace(b"785.87", b"800.00")).json()

    assert (saved["added"], again["added"], again["same"], changed["updated"], changed["same"]) == (2, 0, 2, 1, 1)
    body = client.get(f"{API}/earnings?month=2026-11", headers=headers).json()
    rows = {row["driver_name"]: row for row in body["rows"]}
    assert rows["TEST DRIVER"]["driver_id"] == "EEED/VK/9001" and rows["TEST DRIVER"]["earnings"] == 800.0
    assert (rows["SOMEONE"]["driver_id"], rows["SOMEONE"]["driver_phone"], rows["SOMEONE"]["trips"]) == ("", "9111111111", 1)
    assert [driver["id"] for driver in body["drivers"]] == ["EEED/VK/9002", "EEED/VK/9001"]


def test_a_driver_saved_before_the_master_had_him_is_one_row_once_the_master_does(client):
    headers = _headers(client)
    _upload(client, headers)   # SOMEONE (9111111111) is not in the master: kept by phone
    with SessionLocal() as db:
        master = db.get(EeeTaxiDriverMaster, 1)
        master.rows = [*master.rows, DriverRow(name="SOME ONE", truein_id="EEED/VK/9005", mobile="9111111111", status="Active").model_dump()]
        db.commit()

    again = _upload(client, headers).json()
    typed = client.post(f"{API}/earnings", json=_rapido(platform="uber", driver_id="EEED/VK/9005"), headers=headers)

    assert (again["added"], again["updated"], again["same"], again["not_in_master"]) == (0, 1, 1, [])
    rows = client.get(f"{API}/earnings?month=2026-11", headers=headers).json()["rows"]
    assert sorted((row["driver_name"], row["driver_id"]) for row in rows) == [("SOME ONE", "EEED/VK/9005"), ("TEST DRIVER", "EEED/VK/9001")]
    assert typed.status_code == 409   # he has his Uber row for the day already


def test_a_file_that_is_not_one_day_of_uber_is_refused(client):
    headers = _headers(client)

    week = _upload(client, headers, name="20261101-20261108-driver_performance.csv")
    no_day = _upload(client, headers, name="performance.csv")
    picked = _upload(client, headers, name="performance.csv", day="2026-11-05", dry_run=True)

    assert week.status_code == 400 and "7 days" in week.json()["detail"]
    assert no_day.status_code == 400 and "Pick the date" in no_day.json()["detail"]
    assert picked.status_code == 200 and (picked.json()["day"], picked.json()["day_from_name"]) == ("2026-11-05", False)
    assert _upload(client, headers, name="notes.pdf").status_code == 400
    assert _upload(client, headers, content=b"Name,Amount\nA,1\n").status_code == 400
    assert _upload(client, headers, day="2999-01-01").status_code == 400
    assert _upload(client, headers, content=UBER_HEAD.encode()).status_code == 400   # nobody online
    odd = _upload(client, headers, content=UBER_FILE.replace(b"785.87", b"Rs 785"))
    assert odd.status_code == 400 and "Row 2" in odd.json()["detail"] and "not a number" in odd.json()["detail"]


def test_rapido_is_typed_in_for_a_driver_of_the_master_once_a_day(client):
    headers = _headers(client)

    added = client.post(f"{API}/earnings", json=_rapido(), headers=headers)

    assert added.status_code == 201
    row = added.json()
    assert (row["driver_name"], row["driver_phone"], row["earnings"], row["hours"], row["trips"]) == ("TEST DRIVER", "9000000001", 937.0, 3.27, 4)
    assert client.post(f"{API}/earnings", json=_rapido(), headers=headers).status_code == 409             # the same day again
    assert client.post(f"{API}/earnings", json=_rapido(platform="uber"), headers=headers).status_code == 201   # Uber is its own row
    assert client.post(f"{API}/earnings", json=_rapido(driver_id="EEED/VK/1"), headers=headers).status_code == 400
    assert client.post(f"{API}/earnings", json=_rapido(day="2999-01-01"), headers=headers).status_code == 400
    assert client.post(f"{API}/earnings", json=_rapido(earnings=-1), headers=headers).status_code == 422
    assert client.post(f"{API}/earnings", json=_rapido(hours=30), headers=headers).status_code == 422

    changed = client.put(f"{API}/earnings/{row['id']}", json=_rapido(earnings=950, day="2026-11-03"), headers=headers)

    assert changed.status_code == 200 and (changed.json()["earnings"], changed.json()["day"]) == (950.0, "2026-11-03")
    assert client.delete(f"{API}/earnings/{row['id']}", headers=headers).status_code == 204
    assert client.put(f"{API}/earnings/{row['id']}", json=_rapido(), headers=headers).status_code == 404
    assert client.get(f"{API}/earnings?month=soon", headers=headers).status_code == 400


def _trip(number, driver_id, fare, day="2026-11-02", **more):
    return EeeTaxiMisTrip(id=f"revenue-test-{number}", company_name="MMT", trip_date=date.fromisoformat(day), source="manual",
                          created_by="test", data={"driver_id": driver_id, "trip_fare": fare, **more})


def test_the_report_has_a_row_a_driver_a_day_with_uber_rapido_and_the_mis_together(client):
    headers = _headers(client)
    _upload(client, headers)
    client.post(f"{API}/earnings", json=_rapido(), headers=headers)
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
    assert (mine["corporate_revenue"], mine["corporate_trips"], mine["corporate_hour"]) == (1500.5, 2, 4.5)
    assert (mine["total_hours"], mine["total_revenue"], mine["eph"]) == (12.38, 3223.37, 260.37)
    assert (mine["bench"], mine["ot"], mine["bench_hour"], mine["truein_hours"], mine["ot_after"]) == (None, None, None, None, None)
    assert mine["updated_by"] == "revenue-user@test.com"
    second = rows[("2026-11-02", "SECOND DRIVER")]
    assert (second["driver_code"], second["corporate_revenue"], second["corporate_hour"], second["uber_earning"]) == ("EEED/VK/9002", 700, 0, 0)
    assert rows[("2026-11-02", "SOMEONE")]["driver_code"] == "" and rows[("2026-11-03", "SECOND DRIVER")]["corporate_hour"] == 0   # a year-long trip
    assert body["hired_left_out"] == {"trips": 1, "fare": 9000.0}
    assert body["totals"]["corporate_revenue"] == 2500.5 and body["totals"]["uber_earning"] == 1065.8 and body["totals"]["drivers"] == 3
    assert (body["totals"]["uber_days"], body["totals"]["rapido_days"], body["totals"]["no_code"]) == (1, 1, 1)
    assert [heading for _, heading in body["columns"]] == [heading for _, heading in REPORT_COLUMNS]


def _earned(platform, day, key, earnings, trips=None):
    return EeeTaxiPlatformEarning(platform=platform, day=date.fromisoformat(day), driver_key=key, earnings=earnings, hours=1,
                                  trips=trips, source="manual", created_by="test")


def test_the_mis_dashboard_adds_up_uber_and_rapido_for_its_year_and_month(client):
    headers = _headers(client)
    with SessionLocal() as db:
        db.add_all([
            _earned(UBER, "2026-11-02", "A", 800.50, 5), _earned(UBER, "2026-11-30", "B", 200, 2),
            _earned(UBER, "2026-12-01", "A", 100, 1), _earned(UBER, "2025-11-05", "A", 50, 1),
            _earned(RAPIDO, "2026-11-02", "A", 300, 4), _earned(RAPIDO, "2026-11-03", "A", 150),   # no trip count kept
        ])
        db.commit()
    read = lambda **params: client.get("/api/eee-taxi/mis/dashboard", params=params, headers=headers).json()   # noqa: E731

    november = read(year=2026, month=11)

    assert november["uber"] == {"earnings": 1000.5, "trips": 7, "entries": 2, "no_trip_count": 0}
    assert november["rapido"] == {"earnings": 450.0, "trips": 4, "entries": 2, "no_trip_count": 1}
    assert (read(year=2026)["uber"]["earnings"], read(month=11)["uber"]["earnings"], read()["uber"]["earnings"]) == (1100.5, 1050.5, 1150.5)
    assert read(year=2024)["rapido"] == {"earnings": 0.0, "trips": 0, "entries": 0, "no_trip_count": 0}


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
