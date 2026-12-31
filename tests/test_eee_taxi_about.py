"""One driver's and one cab's dashboard, on the Overview of the two masters (25 Dec 2026), and the lists that can be asked for
one of them (Q-14).

What matters is that a figure of the dashboard is the figure of the page behind it, that nobody learns from the dashboard
what a page would refuse them, that nobody else's rows are in a list opened on one driver or cab, and that a part which
cannot be read costs itself and no more. What the tiles and cards say of these replies is test_driver_and_cab_dashboards.py.
"""
import re
from datetime import date, datetime, time, timedelta
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.database import SessionLocal
from app.main import app
from app.models import (EeeTaxiAssetDoc, EeeTaxiAssetItem, EeeTaxiAssetLine, EeeTaxiCashCollection, EeeTaxiChallan, EeeTaxiDebitCreditType,
                        EeeTaxiDriverDoc, EeeTaxiDriverEntry, EeeTaxiDriverMaster, EeeTaxiGateEntry, EeeTaxiJobCard, EeeTaxiMaintRequest,
                        EeeTaxiMisTrip, EeeTaxiRentalDriver, EeeTaxiSalaryMonth, EeeTaxiVehicleDay, EeeTaxiVehicleDoc, EeeTaxiVehicleState, User,
                        UserRole)
from app.services import eee_taxi_about as about
from app.services import eee_taxi_about_month as months
from app.services import eee_taxi_cash_pending as cash_pending
from app.services import truein
from app.services.auth import get_password_hash
from app.services.eee_rights import PAGE_KEYS, to_permissions
from app.services.eee_taxi_business import next_month
from app.services.eee_taxi_driver_entries import all_types, now_ist
from app.services.eee_taxi_drivers import DriverRow, save_driver_rows
from app.services.eee_taxi_mis import id_key
from app.services.eee_taxi_mis_query import fare_by_driver, ist_today
from app.services.eee_taxi_notifications import month_text
from app.services.eee_taxi_vehicles import VehicleRow, save_vehicle_rows
from app.utils.clock import utcnow

API = "/api/eee-taxi"
STATIC = Path(__file__).parent.parent / "app" / "static"
ONE, TWO, RENTER, GONE = "EEED/VK/8001", "EEED/VK/8002", "EEED/VK/8003", "EEED/VK/8004"
CAB, OTHER, SOLD = "DL01AB0001", "DL01AB0002", "HR55ZZ9999"
DRIVERS = [DriverRow(driver_id="a1", name="ABOUT ONE", truein_id=ONE, mobile="9000008001", status="Active", department="ETS", branch="Vasant Kunj",
                     category="12 hours", gender="M", date_of_joining="01/01/2024"),
           DriverRow(driver_id="a2", name="ABOUT TWO", truein_id=TWO, mobile="9000008002", status="Active", department="ETS", category="12 hours"),
           DriverRow(driver_id="a3", name="ABOUT RENTER", truein_id=RENTER, status="Active", department="Daily Rental"),
           DriverRow(driver_id="a4", name="ABOUT GONE", truein_id=GONE, status="Deactive", department="ETS")]
CABS = [VehicleRow(vehicle_no=CAB, make="TIGOR-EV", insurance_expiry="03/01/2026", customer="AD-HOC"), VehicleRow(vehicle_no=OTHER, make="CITREON -EC3")]
MODELS = (EeeTaxiAssetLine, EeeTaxiAssetDoc, EeeTaxiAssetItem, EeeTaxiCashCollection, EeeTaxiChallan, EeeTaxiDriverDoc, EeeTaxiDriverEntry, EeeTaxiGateEntry,
          EeeTaxiJobCard, EeeTaxiMaintRequest, EeeTaxiMisTrip, EeeTaxiRentalDriver, EeeTaxiSalaryMonth, EeeTaxiVehicleDay, EeeTaxiVehicleDoc,
          EeeTaxiVehicleState, EeeTaxiDebitCreditType)
MINE = "%@about.test.com"
EVERY_PAGE = {page: "s" for page in PAGE_KEYS}
SPAN = {"month", "from", "to", "was_from", "was_to", "running"}   # what every month's reply says of itself


def _wipe():
    with SessionLocal() as db:
        for model in MODELS:
            db.query(model).delete()
        db.query(User).filter(User.email.like(MINE)).delete(synchronize_session=False)
        master = db.get(EeeTaxiDriverMaster, 1)
        if master is not None:
            master.attendance, master.attendance_at = None, None
        db.commit()


@pytest.fixture()
def client():
    with TestClient(app) as c:
        _wipe()
        with SessionLocal() as db:
            save_vehicle_rows(db, CABS, "test")
            save_driver_rows(db, DRIVERS, "test")
            all_types(db)
            db.commit()
        yield c
        _wipe()


def _user(client, rights, email="who@about.test.com", role=UserRole.USER, **fields):
    with SessionLocal() as db:
        db.query(User).filter(User.email == email).delete()
        db.add(User(email=email, hashed_password=get_password_hash("Password123"), role=role, is_active=True, full_name="Who",
                    permissions=to_permissions(rights) if rights else ["eee_taxi"], **fields))
        db.commit()
    token = client.post("/api/auth/login", json={"email": email, "password": "Password123"}).json()["access_token"]
    return {"Authorization": "Bearer " + token}


@pytest.fixture()
def boss(client):
    return _user(client, EVERY_PAGE, "boss@about.test.com")


def _trip(day, company="PWC", driver=ONE, cab=CAB, fare="800", **more):
    data = {"date": day.isoformat(), "company_name": company, "driver_id": driver, "driver_name": "ABOUT ONE", "cab_no": cab, "trip_fare": fare, **more}
    return EeeTaxiMisTrip(trip_date=day, company_name=company, data=data, created_by="t", updated_by="t")


def _entry(driver, amount, section="", kind="Debit", **more):
    when = more.pop("when", datetime.combine(ist_today(), datetime.min.time()))
    return EeeTaxiDriverEntry(entry_at=when, branch="Vasant Kunj", driver_id=driver, driver_name="x", amount_type=kind, sub_type="Not Fixed",
                              reason=more.pop("reason", "Penalty"), amount=amount, section=section or None, source="manual", created_by="t", updated_by="t", **more)


def _paid(day, driver, client_name="MMT", **money):
    return EeeTaxiCashCollection(collected_at=datetime.combine(day, datetime.min.time()) + timedelta(hours=10), driver_id=driver, driver_name="x",
                                 client=client_name, created_by="t", **money)


def _add(*rows):
    with SessionLocal() as db:
        db.add_all(rows)
        db.commit()


def _get(client, headers, path, **asked):
    return client.get(f"{API}/about/{path}", params=asked, headers=headers)


def _driver(client, headers, truein_id=ONE):
    found = _get(client, headers, "driver", id=truein_id)
    assert found.status_code == 200, found.text
    return found.json()


def _cab(client, headers, plate=CAB):
    found = _get(client, headers, "cab", no=plate)
    assert found.status_code == 200, found.text
    return found.json()


def _months():
    """Today, the first of this month, and the first and last day of the month before."""
    today = ist_today()
    first = today.replace(day=1)
    last = first - timedelta(days=1)
    return today, first, last.replace(day=1), last


def _truein_answers(monkeypatch, present=24, error=""):
    """Truein, as far as the attendance and the salary sheet ask it."""
    def summary(start, end):
        if error:
            raise truein.TrueinError(error)
        return [{"emp_id": who, "name": name, "present_days": present, "absent_days": 2, "worked_hours": f"{present * 12}:00", "category": "12 hours",
                 "department": "ETS"} for who, name in ((ONE, "ABOUT ONE"), (TWO, "ABOUT TWO"))]
    monkeypatch.setattr(truein, "has_timesheet_keys", lambda: True)
    monkeypatch.setattr(truein, "fetch_shifts", lambda: [])
    monkeypatch.setattr(truein, "fetch_timesheet_summary", summary)
    monkeypatch.setattr(truein, "fetch_punch_log", lambda start, end: [])


# ---- what was earned ----

def _a_month_of_trips():
    """One driver's and one cab's month, with everything that must be left out of it beside it."""
    today, first, before, _ = _months()
    _add(_trip(today, total_kms="20"), _trip(today, driver="eeed vk (8001)", fare="700", cab=OTHER), _trip(today, company="Maintenance", fare="300"),
         _trip(today, "Uber", fare="500", cab="", no_of_trips="6", driver_hours="5"),
         _trip(today, driver="", fare="6000", hired="Yes"),                    # a hired cab under our plate's name: nobody's
         _trip(today, driver=TWO, fare="9998", cab=OTHER), _trip(before, fare="5000"),
         _trip(today + timedelta(days=1), fare="4000"),                         # booked for tomorrow: not earned yet
         _trip(today, driver="", fare="50", cab=""))                            # the name with no Driver ID: nobody's here
    return today, first, before


def test_what_a_driver_earned_is_the_fare_under_their_driver_id_as_the_salary_reads_it(client, boss):
    """However the ID was typed, the run to the workshop with it and a day on Uber by its rides; no hired cab, nobody else's
    trip, none with a name and no Driver ID, and nothing dated after today."""
    today, first, before = _a_month_of_trips()
    card = _driver(client, boss)
    month, now = card["month"], card["month"]["trips"]["now"]
    assert (card["id"], card["known"]) == (ONE, True)
    assert (month["month"], month["from"], month["to"], month["running"]) == (today.isoformat()[:7], first.isoformat(), today.isoformat(), True)
    # A month still running is measured against the same days of the month before.
    assert (month["was_from"], month["was_to"]) == (before.isoformat(), min(first - timedelta(days=1), before + (today - first)).isoformat())
    assert (now["n"], now["rides"], now["open"], now["fare"], now["days"], now["hours"]) == (9, 6, 3, 2300, 1, 5.0)
    assert (now["km"], now["km_trips"], now["km_fare"]) == (20, 1, 800)
    assert len(now["daily"]) == today.day and now["daily"][-1] == sum(now["daily"]) == 2300
    assert (month["trips"]["was"]["fare"], month["trips"]["was"]["n"]) == (5000, 1)
    assert [(one["name"], one["fare"], one["n"], one["platform"]) for one in month["trips"]["clients"]] == [
        ("PWC", 1500, 2, False), ("Uber", 500, 6, True), ("Maintenance", 300, 1, False)]
    assert month["trips"]["cabs"] == [{"cab": CAB, "days": 1, "n": 2}, {"cab": OTHER, "days": 1, "n": 1}]
    assert month["team"] == {"place": 2, "of": 2, "average": (2300 + 9998) // 2}
    # The twelve months of the strip, this one last.
    assert len(card["year"]) == 12 and card["year"][-1] == {"month": today.isoformat()[:7], "fare": 2300}
    assert card["year"][-2] == {"month": before.isoformat()[:7], "fare": 5000} and not any(one["fare"] for one in card["year"][:-2])
    # The same money as the salary sheet reads, and as Trip MIS adds up when it is opened on this driver.
    with SessionLocal() as db:
        assert fare_by_driver(db, first, today)[id_key(ONE)] == {"fare": now["fare"], "trips": now["n"]}
    listed = client.get(f"{API}/mis", params={"date_from": first, "date_to": today, "driver": ONE}, headers=boss).json()
    assert listed["summary"]["trip_fare"] == now["fare"] and len(listed["trips"]) == 4
    # Driver Revenue alone also places a trip with no Driver ID by the name on it: the 50 of the last trip above.
    report = client.get(f"{API}/revenue/report", params={"date_from": first, "date_to": today}, headers=boss).json()
    assert sum(row["total_revenue"] for row in report["rows"] if id_key(row["driver_code"]) == id_key(ONE)) == now["fare"] + 50


def test_what_a_cab_earned_is_the_companys_income_as_on_the_vehicle_masters_overview(client, boss):
    """Without the run to the workshop, which is the driver's revenue and nobody's income; a day on Uber names no cab."""
    today, first, before = _a_month_of_trips()
    card = _cab(client, boss)
    month, now = card["month"], card["month"]["trips"]["now"]
    assert (card["id"], card["known"]) == (CAB, True)
    assert (now["n"], now["rides"], now["fare"], now["km"], now["km_fare"], now["days"]) == (1, 0, 800, 20, 800, 1)
    assert month["trips"]["drivers"] == [{"id": ONE, "name": "ABOUT ONE", "photo": None, "fare": 800, "n": 1, "days": 1}]
    assert [one["name"] for one in month["trips"]["clients"]] == ["PWC"]
    assert month["team"] == {"place": 2, "of": 2, "average": (800 + 9998 + 700) // 2, "a_km": 40.0}
    assert card["year"][-1]["fare"] == 800 and card["year"][-2]["fare"] == 5000
    overview = client.get(f"{API}/vehicles/overview", headers=boss).json()
    assert overview["revenue"][CAB]["fare"] == now["fare"]
    other = _cab(client, boss, "dl 01 ab-0002")   # however the number was typed
    assert other["id"] == OTHER and other["month"]["trips"]["now"]["fare"] == 9998 + 700 == overview["revenue"][OTHER]["fare"]
    assert other["month"]["team"]["place"] == 1 and len(other["month"]["trips"]["drivers"]) == 2


def test_a_month_that_is_over_is_measured_against_the_whole_of_the_one_before(client, boss):
    today, first, start, last = _months()
    older_last = start - timedelta(days=1)
    _add(_trip(last, fare="1000"), _trip(start, fare="500"), _trip(older_last, fare="70"), _trip(older_last.replace(day=1), fare="30"), _trip(today, fare="9000"))
    month = _get(client, boss, "driver/month", id=ONE, month=start.isoformat()[:7]).json()
    assert (month["month"], month["from"], month["to"], month["running"]) == (start.isoformat()[:7], start.isoformat(), last.isoformat(), False)
    assert (month["was_from"], month["was_to"]) == (older_last.replace(day=1).isoformat(), older_last.isoformat())
    assert (month["trips"]["now"]["fare"], month["trips"]["was"]["fare"], len(month["trips"]["now"]["daily"])) == (1500, 100, last.day)
    of_cab = _get(client, boss, "cab/month", no=CAB, month=start.isoformat()[:7]).json()
    assert (of_cab["trips"]["now"]["fare"], of_cab["running"], of_cab["to"]) == (1500, False, last.isoformat())
    # A month is one that has begun, written 2026-12.
    for path, who in (("driver/month", {"id": ONE}), ("driver/attendance", {"id": ONE}), ("cab/month", {"no": CAB})):
        assert _get(client, boss, path, month=next_month(first).isoformat()[:7], **who).status_code == 400, path
        assert _get(client, boss, path, month="2026-13", **who).status_code == 400, path
        assert _get(client, boss, path, month="december", **who).status_code == 422, path
        assert _get(client, boss, path, **who).status_code == 422, path


def test_every_read_of_the_mis_keeps_to_the_driver_or_the_cab(client, boss):
    """The list, its tabs, the pipeline, a column's values, the summary table and the Excel."""
    today = ist_today()
    _add(_trip(today), _trip(today, driver=TWO, cab=OTHER, company="EY"), _trip(today + timedelta(days=3)), _trip(today + timedelta(days=3), driver=TWO, cab=OTHER))
    with SessionLocal() as db:
        db.query(EeeTaxiMisTrip).filter(EeeTaxiMisTrip.trip_date > today).update({"in_pipeline": True})
        db.commit()
    dates = {"date_from": today, "date_to": today}
    for who in ({"driver": ONE}, {"cab": CAB}):
        assert client.get(f"{API}/mis", params={**dates, **who}, headers=boss).json()["summary"]["pipeline"] == 1
        booked = client.get(f"{API}/mis", params={**dates, **who, "view": "pipeline"}, headers=boss).json()["trips"]
        assert [trip["driver_id"] for trip in booked] == [ONE]
        values = client.get(f"{API}/mis/values", params={**dates, **who, "column": "company_name"}, headers=boss).json()["values"]
        assert values == [{"value": "PWC", "count": 1}]
        groups = client.get(f"{API}/mis/summary", params={**dates, **who, "group": "company_name"}, headers=boss).json()["groups"]
        assert [group["name"] for group in groups] == ["PWC"]
        sheet = load_workbook(BytesIO(client.get(f"{API}/mis/export", params={**dates, **who}, headers=boss).content)).active
        assert sum("PWC" in [cell.value for cell in row] for row in sheet.iter_rows()) == 1
        assert not any("EY" in [cell.value for cell in row] for row in sheet.iter_rows())
    # An ID that is none lists nothing, never the trips with no driver.
    _add(_trip(today, driver=""))
    assert client.get(f"{API}/mis", params={**dates, "driver": "N/A"}, headers=boss).json()["trips"] == []


# ---- what stands now ----

def test_todays_punch_and_duties(client, boss):
    today = ist_today()
    assert _driver(client, boss)["now"]["punch"] is None   # nobody's punches of today have been copied from Truein yet
    with SessionLocal() as db:
        master = db.get(EeeTaxiDriverMaster, 1)
        master.attendance, master.attendance_at = {"day": today.isoformat(), "staff": {id_key(ONE): {"in": "08:10", "out": ""}}}, utcnow()
        db.commit()
    _add(_trip(today, pickup_time="23:40"), _trip(today, pickup_time="06:15"), _trip(today, "Uber", fare="100", no_of_trips="2"), _trip(today, driver=TWO, pickup_time="09:00"))
    now = _driver(client, boss)["now"]
    assert now["punch"] == {"in": "08:10", "out": ""} and now["rental"] is False
    assert now["duties"] == {"n": 3, "open": 2, "pickups": ["06:15", "23:40"]}   # a day on Uber is no duty still to close
    assert _driver(client, boss, GONE)["now"]["punch"] == {}                     # the punches are read, and theirs is not among them


def test_the_debits_and_credits_are_those_of_the_pages_the_user_sees(client, boss):
    old = datetime(2026, 5, 4)
    _add(_entry(ONE, 200), _entry(ONE, 1500), _entry(ONE, 300, kind="Credit"), _entry(ONE, 900, when=old),
         _entry(ONE, 5000, "maintenance", debit_month=None, reason="Third Accident"), _entry(ONE, 700, "uniform", settled_as="recover"),
         _entry(TWO, 9999), _entry(TWO, 9999, "maintenance"))
    card = _driver(client, boss)
    found = card["now"]["entries"]
    # May was paid before the web app: debited. The uniform's has no pay to come off: recoverable.
    assert {key: found[key] for key in ("n", "debit", "credit", "recoverable", "debited")} == {"n": 6, "debit": 6700, "credit": 300, "recoverable": 700, "debited": 900}
    assert len(found["rows"]) == about.NEWEST and "2026-05-04" not in {row["date"] for row in found["rows"]}
    assert {row["page"] for row in found["rows"]} <= set(about.ENTRY_PAGES.values())
    # What this month's salary takes: by the date, and a maintenance or uniform debit only once it has a debit month.
    assert card["month"]["entries"] == {"n": 3, "debit": 1700, "credit": 300, "left": 1700}
    few = _driver(client, _user(client, {"masters.drivers": "s", "ops.debit_credit": "s"}))["now"]["entries"]
    assert {key: few[key] for key in ("n", "debit", "credit", "recoverable", "debited")} == {"n": 4, "debit": 1700, "credit": 300, "recoverable": 0, "debited": 900}
    assert {row["page"] for row in few["rows"]} == {"ops.debit_credit"}
    # Each page, opened on this driver, lists those entries and nobody else's.
    for section, n in (("", 4), ("maintenance", 1), ("uniform", 1)):
        listed = client.get(f"{API}/driver-entries", params={"section": section, "driver": ONE}, headers=boss).json()
        assert len(listed["rows"]) == n and {row["driver_id"] for row in listed["rows"]} == {ONE}
    # Dated, what stands outside the dates is that driver's too.
    dated = client.get(f"{API}/driver-entries", params={"driver": ONE, "date_from": "2026-05-01", "date_to": "2026-05-31"}, headers=boss).json()
    assert len(dated["rows"]) == 1 and {row["driver_id"] for row in dated["open_rows"]} == {ONE}


def test_the_cash_not_handed_in_is_what_the_cash_pending_page_will_say(client, boss, monkeypatch):
    """The dashboard writes nothing, and still says what the page will say after working the MIS out again."""
    monkeypatch.setattr(cash_pending, "now_ist", lambda: datetime(2027, 1, 20, 12))
    monkeypatch.setattr("app.api.eee_taxi_driver_entries.now_ist", lambda: datetime(2027, 1, 20, 12))
    december, january = date(2026, 12, 10), date(2027, 1, 10)
    _add(_trip(december, "MMT", cash_to_receive="1000"), _trip(january, "MMT", cash_to_receive="450.5"), _trip(january, "Uber", cash_to_receive="300"),
         _trip(january, "Rapido", driver=GONE, cash_to_receive="222"), _trip(january, "MMT", driver=RENTER, cash_to_receive="5000"),
         _paid(december, ONE, mmt_cash=600, parking_toll=50), _paid(january, ONE, "Uber", uber_cash=500), _paid(january, TWO, mmt_cash=80),
         _entry(ONE, 1200, "cash", debit_month="2026-11", reason="Rapido Cash Pending"), _entry(ONE, 90, "cash", kind="Credit", debit_month="2026-11", reason="MMT Cash Pending"),
         _entry(ONE, 7000, "cash", debit_month="2026-11", reason="MMT Cash Pending", settled_in="sub", settled_as="salary"))
    before = {who: _driver(client, boss, who)["now"] for who in (ONE, TWO, RENTER, GONE)}
    with SessionLocal() as db:
        assert db.query(EeeTaxiDriverEntry).filter(EeeTaxiDriverEntry.source == "mis").count() == 0   # nothing was written
    for who, now in before.items():
        listed = client.get(f"{API}/driver-entries", params={"section": "cash", "driver": who}, headers=boss).json()["rows"]
        standing = sum(row["amount"] if row["amount_type"] == "Debit" else -row["amount"] for row in listed if row["status"] != "settled")
        assert sum(now["cash"].values()) == standing, who
    assert before[ONE]["cash"] == {"mmt": 350 + 450 - 90, "uber": -200, "rapido": 1200, "other": 0}
    assert before[TWO]["cash"]["mmt"] == -80 and before[GONE]["cash"]["rapido"] == 222
    assert before[RENTER]["cash"] == {"mmt": 0, "uber": 0, "rapido": 0, "other": 0} and before[RENTER]["rental"] is True
    assert _driver(client, boss)["now"]["cash"] == before[ONE]["cash"]   # and the same after the page has written them


def test_the_cash_of_a_month_is_of_the_7th_to_the_6th(client):
    """To collect against handed in, platform by platform. Before December 2026 the ops team worked it out on their own
    sheet, and only what was left is known."""
    today = date(2027, 1, 20)
    loaded = datetime(2026, 11, 28)
    _add(_trip(date(2026, 12, 10), "MMT", cash_to_receive="1000"), _trip(date(2027, 1, 10), "MMT", cash_to_receive="450.5"), _trip(date(2027, 1, 10), "Uber", cash_to_receive="300"),
         _trip(date(2027, 1, 25), "MMT", cash_to_receive="9000"), _trip(date(2027, 1, 10), "MMT", driver=TWO, cash_to_receive="5000"),
         _paid(date(2026, 12, 10), ONE, mmt_cash=600, parking_toll=50), _paid(date(2027, 1, 10), ONE, "Uber", uber_cash=500), _paid(date(2027, 1, 10), TWO, mmt_cash=80),
         _entry(ONE, 1200, "cash", when=loaded, debit_month="2026-11", reason="Rapido Cash Pending"),
         _entry(ONE, 90, "cash", kind="Credit", when=loaded, debit_month="2026-11", reason="MMT Cash Pending"),
         _entry(ONE, 7000, "cash", when=loaded, debit_month="2026-11", reason="MMT Cash Pending", settled_in="sub", settled_as="salary"))
    with SessionLocal() as db:
        def cash(who, month):
            return months.driver_month(db, EVERY_PAGE, who, date.fromisoformat(month + "-01"), today)["cash"]
        # The month still running: the period that is running, up to today.
        assert cash(ONE, "2027-01") == {"from": "2027-01-07", "to": "2027-01-20", "loaded": False, "rows": [
            {"name": "MMT", "owed": 450, "handed": 0, "left": 450}, {"name": "Uber", "owed": 300, "handed": 500, "left": -200}]}
        assert cash(ONE, "2026-12") == {"from": "2026-12-07", "to": "2027-01-06", "loaded": False, "rows": [{"name": "MMT", "owed": 1000, "handed": 650, "left": 350}]}
        assert cash(ONE, "2026-11") == {"from": "2026-11-07", "to": "2026-12-06", "loaded": True, "rows": [{"name": "MMT", "left": 6910}, {"name": "Rapido", "left": 1200}]}
        assert cash(RENTER, "2027-01") == {"rental": True}   # pays the rent, and hands in no cash of rides


def test_the_last_visit_to_the_counter_and_the_list_and_excel_of_one_driver(client, boss):
    today, first, _, _ = _months()
    _add(_paid(today, ONE, mmt_cash=500, mmt_online=100, parking_toll=40), _paid(first - timedelta(days=2), ONE, mmt_cash=9999), _paid(today, TWO, mmt_cash=7777))
    assert _driver(client, boss)["month"]["handed_in"] == {"date": today.isoformat(), "amount": 640}
    assert _driver(client, boss, GONE)["month"]["handed_in"] is None
    asked = {"date_from": first, "date_to": today, "driver": ONE}
    listed = client.get(f"{API}/cash-collections", params=asked, headers=boss).json()["rows"]
    assert len(listed) == 1 and {row["driver_id"] for row in listed} == {ONE}
    sheet = load_workbook(BytesIO(client.get(f"{API}/cash-collections/export", params=asked, headers=boss).content)).active
    assert [cell.value for row in sheet.iter_rows() for cell in row if cell.value in (ONE, TWO)] == [ONE]


def test_the_challans_of_a_driver_and_of_a_cab(client, boss):
    """A driver's are a debit to come, a cab's a penalty to pay. A cab sold since keeps its challans, and one with no date is
    of every date and of no month."""
    today = ist_today()
    this = today.isoformat()[:7]

    def challan(no, cab, driver=None, amount=500, **more):
        return EeeTaxiChallan(challan_no=no, vehicle_no=cab, driver_id=driver, amount=amount, created_by="t", **{"paid": False, **more})
    _add(challan("A1", CAB, ONE, offence_at=datetime.combine(today, time(9)), debit_month=this), challan("A2", CAB, TWO, 2000, paid=True),
         challan("A3", OTHER, ONE, 1000, driver_debit=True, paid=True), challan("A4", CAB, None, 700, offence_at=datetime(2025, 1, 1)),
         challan("A5", SOLD, None, 300), challan("A6", CAB, ONE, 250))
    card = _driver(client, boss)
    found = card["now"]["challans"]
    assert {key: value for key, value in found.items() if key != "rows"} == {
        "n": 3, "amount": 1750, "unpaid": 2, "unpaid_amount": 750, "left": 2, "left_amount": 750, "to_debit": 1, "to_debit_amount": 500}
    assert len(found["rows"]) == 3 and (found["rows"][0]["cab"], found["rows"][0]["debit_month"], found["rows"][0]["date"]) == (CAB, this, today.isoformat())
    assert card["month"]["challans"] == {"n": 1, "amount": 500, "left": 1, "left_amount": 500, "unpaid": 1}
    of_cab = _cab(client, boss)["now"]["challans"]
    assert (of_cab["n"], of_cab["amount"], of_cab["unpaid"], of_cab["unpaid_amount"]) == (4, 3450, 3, 1450)
    assert len(of_cab["rows"]) == about.NEWEST and of_cab["rows"][0]["date"] == today.isoformat()   # the newest first
    sold = _cab(client, boss, SOLD)
    assert sold["known"] is False and sold["now"]["challans"]["n"] == 1
    for who, numbers in (({"driver": ONE}, {"A1", "A3", "A6"}), ({"cab": "dl 01 ab 0001"}, {"A1", "A2", "A4", "A6"}), ({"cab": SOLD}, {"A5"})):
        assert {row["challan_no"] for row in client.get(f"{API}/challans", params=who, headers=boss).json()["rows"]} == numbers


def test_the_job_cards_of_every_date_and_the_repairs_of_a_month(client, boss):
    old = datetime(2026, 3, 1)
    _add(EeeTaxiJobCard(number="JC-2026-0001", vehicle_no=CAB, driver_id=ONE, status="closed", opened_at=old, closed_at=old + timedelta(days=2), cost_total=2400,
                        complaint="Brake pads"),
         EeeTaxiJobCard(number="JC-2026-0002", vehicle_no=CAB, status="workshop", complaint="AC not cooling"), EeeTaxiJobCard(number="JC-2026-0003", vehicle_no=OTHER, status="open"),
         EeeTaxiMaintRequest(vehicle_no=CAB, complaint="Brakes", status="pending", driver_id=ONE), EeeTaxiMaintRequest(vehicle_no=OTHER, complaint="AC", status="pending"))
    jobs = _cab(client, boss)["now"]["jobs"]
    assert (jobs["n"], jobs["open"], jobs["waiting"], jobs["cost"], jobs["last_closed"]) == (2, 1, 1, 2400, "2026-03-03")
    assert jobs["first_open"]["number"] == "JC-2026-0002" and [row["number"] for row in jobs["rows"]] == ["JC-2026-0002", "JC-2026-0001"]
    assert (jobs["rows"][1]["complaint"], jobs["rows"][1]["cost"], jobs["rows"][1]["days"], jobs["rows"][1]["open"]) == ("Brake pads", 2400, 2.0, False)
    mine = _driver(client, boss)["now"]["jobs"]
    assert (mine["n"], mine["open"], mine["first_open"], mine["waiting"], mine["last_closed"]) == (1, 0, None, 1, "2026-03-03")
    # A month's repairs are the job cards opened in it.
    assert _get(client, boss, "cab/month", no=CAB, month="2026-03").json()["repairs"] == {"n": 1, "cost": 2400, "days": 2.0}
    assert _cab(client, boss)["month"]["repairs"]["n"] == 1 and _cab(client, boss, OTHER)["month"]["repairs"]["n"] == 1
    # The page behind them, opened on the cab, is of every date.
    every = client.get(f"{API}/maint", params={"cab": CAB, "date_from": "", "date_to": ""}, headers=boss).json()
    assert [card["number"] for card in every["jobs"]] == ["JC-2026-0002", "JC-2026-0001"] and len(every["requests"]) == 1
    assert (every["from"], every["to"]) == ("", "")
    month = client.get(f"{API}/maint", headers=boss).json()   # with nothing asked, the month so far and everybody's, as before
    assert month["from"] == ist_today().replace(day=1).isoformat()
    assert {card["number"] for card in month["jobs"]} == {"JC-2026-0002", "JC-2026-0003"}


def test_who_has_the_cab_is_the_gates_word_then_the_days_trips_then_the_rent(client, boss):
    today = ist_today()
    assert _driver(client, boss)["now"]["with"] is None and _cab(client, boss)["now"]["with"] is None
    _add(EeeTaxiRentalDriver(driver_key="EEEDVK8003", driver_id=RENTER, vehicle_no=CAB, created_by="t"))
    assert _driver(client, boss, RENTER)["now"]["with"] == {"why": "rent", "cab": CAB}
    assert _cab(client, boss)["now"]["with"] == {"why": "rent", "cab": CAB, "driver_id": RENTER, "driver_name": "ABOUT RENTER"}
    _add(_trip(today, pickup_time="08:00", drop_time="09:00"), _trip(today, cab=OTHER, pickup_time="07:00"))
    assert _driver(client, boss)["now"]["with"]["cab"] == OTHER   # the trip still open, though it began before the other
    assert _cab(client, boss)["now"]["with"]["driver_id"] == ONE and _cab(client, boss)["now"]["with"]["why"] == "trip"
    _add(EeeTaxiGateEntry(vehicle_no=CAB, driver_key="a2", driver_id=TWO, driver_name="ABOUT TWO", status="out", out_at=now_ist()))
    found = _cab(client, boss)["now"]["with"]
    assert (found["why"], found["driver_id"]) == ("out", TWO) and found["since"]
    assert (_driver(client, boss, TWO)["now"]["with"]["why"], _driver(client, boss, TWO)["now"]["with"]["cab"]) == ("out", CAB)


def test_the_hiring_documents_and_the_kit_of_a_driver(client, boss):
    """A cab's documents are not sent: the vehicle master's own page has read them, and the dashboard takes them from it."""
    _add(EeeTaxiDriverDoc(driver_key="EEEDVK8001", kind="photo", proof_type="image/jpeg", created_by="t"),
         EeeTaxiDriverDoc(driver_key="EEEDVK8001", kind="pan", proof_type="application/pdf", created_by="t"), EeeTaxiVehicleDoc(vehicle_no=CAB, kind="rc"))
    with SessionLocal() as db:
        shirt, torch = EeeTaxiAssetItem(name="Shirt", category="Uniform"), EeeTaxiAssetItem(name="Torch", category="Car kit")
        mine = [EeeTaxiAssetDoc(kind="issue", doc_date=date(2026, 6, 2), driver_id=ONE, driver_name="x", created_by="t"),
                EeeTaxiAssetDoc(kind="issue", doc_date=date(2026, 9, 14), driver_id=ONE, driver_name="x", history=True, created_by="t")]
        others = EeeTaxiAssetDoc(kind="issue", doc_date=date(2026, 10, 1), driver_id=TWO, driver_name="x", created_by="t")
        db.add_all([shirt, torch, *mine, others])
        db.flush()
        db.add_all([EeeTaxiAssetLine(doc_id=mine[0].id, item_id=shirt.id, quantity=2, amount=1660), EeeTaxiAssetLine(doc_id=mine[1].id, item_id=shirt.id, quantity=1, amount=0),
                    EeeTaxiAssetLine(doc_id=mine[1].id, item_id=torch.id, quantity=1, amount=65), EeeTaxiAssetLine(doc_id=others.id, item_id=torch.id, quantity=9, amount=1)])
        db.commit()
    now = _driver(client, boss)["now"]
    assert now["papers"] == {"n": 2, "missing": ["Aadhaar card, front", "Driving licence, front", "Police verification", "Bank proof", "Signed document"]}
    assert now["kit"] == {"pieces": [["Shirt", 3], ["Torch", 1]], "last": "2026-09-14"}   # AppSheet's history with it
    assert not {"papers", "kit"} & set(_cab(client, boss)["now"])


def test_the_tracker_tells_a_month_only_when_it_has_every_day_of_it(client, boss):
    """The fleet's day table begins on 15 December 2026: a few days of a month are not the month, and the km typed in the
    trips stand in. Today's own figure comes in during the day, so the day still running may be missing."""
    first, today = date(2026, 12, 1), date(2026, 12, 10)
    with SessionLocal() as db:
        assert months._tracker(db, CAB, first, today, today) is None
        db.add_all([EeeTaxiVehicleDay(vehicle_no=OTHER, day=first + timedelta(days=n), distance_km=10) for n in range(9)]
                   + [EeeTaxiVehicleDay(vehicle_no=CAB, day=first + timedelta(days=n), distance_km=50.4) for n in (0, 1, 4)])
        db.commit()
        assert months._tracker(db, CAB, first, today, today) == {"km": 151, "days": 3}
        assert months._tracker(db, CAB, first, today - timedelta(days=1), today) == {"km": 151, "days": 3}   # a stretch that is over needs every day
        assert months._tracker(db, SOLD, first, today, today) == {"km": 0, "days": 0}                         # read, and it did not move
        db.query(EeeTaxiVehicleDay).filter(EeeTaxiVehicleDay.day == date(2026, 12, 3)).delete()
        db.commit()
        assert months._tracker(db, CAB, first, today, today) is None
        assert months._tracker(db, CAB, date(2027, 1, 1), date(2027, 1, 1), date(2027, 1, 1)) is None   # the first of a month, nothing in yet
    assert set(_cab(client, boss)["month"]["tracker"]) == {"now", "was"}


# ---- the attendance and the pay, which ask Truein ----

def test_the_attendance_and_the_pay_are_the_salary_pages_own(client, boss, monkeypatch):
    """One place works the sheet out (eee_taxi_salary_live), so the dashboard and the Salary page cannot say different pay."""
    _truein_answers(monkeypatch)
    today, first, start, last = _months()
    month = start.isoformat()[:7]
    _add(_trip(start, fare="70000"), _entry(ONE, 400, when=datetime.combine(start, time(10))), _entry(TWO, 5000, when=datetime.combine(start, time(10))))
    got = _get(client, boss, "driver/attendance", id=ONE, month=month).json()
    sheet = client.get(f"{API}/hr/salary", params={"from": start, "to": last}, headers=boss).json()
    mine = next(row for row in sheet["rows"] if row["truein_id"] == ONE)
    assert got["salary"] == {"row": mine, "submitted": False, "full": True} and got["last"] is None and got["month"] == month
    assert mine["debit"] == 400 and mine["net_pay"] == mine["total"] - 400 and mine["present_days"] == 24
    found = got["attendance"]
    assert (found["month"], found["present"], found["full"], found["log"], len(found["days"])) == (month, 24, True, True, last.day)
    assert found["days_to_work"] == mine["target_days"] and set(found["incentives"]) == {"attendance", "quality", "senior", "top"}
    # The month still running: its days so far, and an incentive is decided on a whole month.
    running = _get(client, boss, "driver/attendance", id=ONE, month=first.isoformat()[:7]).json()
    # Never whole while today is in it, the month's last day included: today's punches are not all in.
    assert (running["attendance"]["full"], running["salary"]["full"], running["salary"]["submitted"]) == (False, False, False)
    # Whoever sees one of the two pages gets that one.
    days_only = _user(client, {"masters.drivers": "s", "hr.attendance": "s"}, "days@about.test.com")
    assert set(_get(client, days_only, "driver/attendance", id=ONE, month=month).json()) == {"month", "attendance"}
    pay_only = _user(client, {"masters.drivers": "s", "hr.salary": "s"}, "pay@about.test.com")
    assert set(_get(client, pay_only, "driver/attendance", id=ONE, month=month).json()) == {"month", "last", "salary"}


def test_truein_not_answering_costs_those_two_cards_and_a_submitted_month_needs_no_truein(client, boss, monkeypatch):
    today, first, start, last = _months()
    month, why = start.isoformat()[:7], "Attendance could not be read from Truein. Truein is not answering"
    _truein_answers(monkeypatch, error="Truein is not answering")
    assert _get(client, boss, "driver/attendance", id=ONE, month=month).json() == {"month": month, "last": None, "attendance": {"unread": why}, "salary": {"unread": why}}
    card = _driver(client, boss)   # and everything that does not ask Truein is there
    assert card["month"]["trips"]["now"]["n"] == 0 and card["now"]["punch"] is None
    kept = {"truein_id": ONE, "name": "ABOUT ONE", "net_pay": 12345}
    _add(EeeTaxiSalaryMonth(month=month, status="submitted", sheet={"rows": [kept, {"truein_id": TWO, "net_pay": 1}], "full_month": True}, net_pay=12346,
                            submitted_by="hr@about.test.com"))
    got = _get(client, boss, "driver/attendance", id=ONE, month=month).json()
    assert got["salary"] == {"row": kept, "submitted": True, "full": True} and got["attendance"] == {"unread": why}
    assert got["last"] is None   # the last submitted month other than the one on show
    running = _get(client, boss, "driver/attendance", id=ONE, month=first.isoformat()[:7]).json()
    assert running["last"] == {"month": month, "month_text": month_text(month), "net_pay": 12345} and running["salary"] == {"unread": why}
    # Without the keys the reason is that, and the submitted month still shows.
    monkeypatch.setattr(truein, "has_timesheet_keys", lambda: False)
    keys = "The Truein attendance keys are not set on the server, so attendance cannot be read."
    assert _get(client, boss, "driver/attendance", id=ONE, month=first.isoformat()[:7]).json()["attendance"] == {"unread": keys}
    assert _get(client, boss, "driver/attendance", id=ONE, month=month).json()["salary"]["row"] == kept


# ---- rights ----

def test_a_part_the_user_may_not_see_is_not_in_the_reply(client, monkeypatch):
    today = ist_today()
    this = today.isoformat()[:7]
    _add(_trip(today), _entry(ONE, 200), EeeTaxiChallan(challan_no="B1", vehicle_no=CAB, driver_id=ONE, amount=500, created_by="t"),
         EeeTaxiDriverDoc(driver_key="EEEDVK8001", kind="photo", proof_type="image/jpeg", created_by="t"),
         EeeTaxiGateEntry(vehicle_no=CAB, driver_key="a1", driver_id=ONE, driver_name="ABOUT ONE", status="out", out_at=now_ist()))
    every = (("driver", {"id": ONE}), ("driver/month", {"id": ONE, "month": this}), ("driver/attendance", {"id": ONE, "month": this}),
             ("cab", {"no": CAB}), ("cab/month", {"no": CAB, "month": this}))
    # A dashboard is its master's: the guard, who sees neither, opens none.
    guard = _user(client, {"ops.in_out": "sa"}, "guard@about.test.com")
    for path, asked in every:
        assert _get(client, guard, path, **asked).status_code == 403, path
    # With the driver master alone: who they are and what they earned, which every office account may open in the Reports.
    master = _user(client, {"masters.drivers": "s"}, "master@about.test.com")
    card = _driver(client, master)
    assert set(card["now"]) == {"rental", "with", "punch"} and card["now"]["with"] is None   # the gate's word is the gate's page's
    assert set(card["month"]) - SPAN == {"trips", "team"} and card["month"]["trips"]["now"]["fare"] == 800
    monkeypatch.setattr(truein, "has_timesheet_keys", lambda: 1 / 0)   # Truein is not asked for somebody who may see neither page
    assert _get(client, master, "driver/attendance", id=ONE, month=this).json() == {"month": this}
    for path, asked in every[3:]:
        assert _get(client, master, path, **asked).status_code == 403, path
    # The maintenance team, by the master under Maintenance.
    upkeep = _user(client, {"maint.challan": "s", "maint.master": "s"}, "upkeep@about.test.com")
    of_cab = _cab(client, upkeep)
    assert set(of_cab["now"]) == {"with", "challans"} and of_cab["now"]["with"]["why"] == "trip"   # the day's trips tell, the gate does not
    assert set(of_cab["month"]) - SPAN == {"trips", "team", "tracker", "challans"}
    assert of_cab["month"]["trips"]["drivers"][0]["photo"]   # the Challan page's own right fetches a driver's face
    alone = _user(client, {"maint.master": "s"}, "alone@about.test.com")
    assert _cab(client, alone)["month"]["trips"]["drivers"][0]["photo"] is None   # and without such a page there is none to fetch
    for path, asked in every[:3]:
        assert _get(client, upkeep, path, **asked).status_code == 403, path
    # The lists are refused as before: asking for one driver opens no door.
    for path in ("mis", "driver-entries", "cash-collections", "driver-entries?section=cash"):
        assert client.get(f"{API}/{path}", params={"driver": ONE}, headers=upkeep).status_code == 403, path


def test_a_drivers_own_login_opens_no_dashboard(client):
    his = _user(client, None, "his@about.test.com", driver_id=ONE)
    this = ist_today().isoformat()[:7]
    for path, asked in (("driver", {"id": ONE}), ("driver", {"id": TWO}), ("driver/month", {"id": ONE, "month": this}), ("driver/attendance", {"id": ONE, "month": this}),
                        ("cab", {"no": CAB}), ("cab/month", {"no": CAB, "month": this})):
        assert _get(client, his, path, **asked).status_code == 403, path


def test_nobody_is_not_a_driver_and_one_the_master_does_not_have_still_has_a_dashboard(client, boss):
    assert _get(client, boss, "driver", id="N/A").status_code == 404
    assert _get(client, boss, "cab", no="--").status_code == 404
    _add(_entry("EEED/VK/0001", 400), _trip(ist_today(), driver="EEED/VK/0001", fare="900"))
    card = _driver(client, boss, "EEED/VK/0001")
    assert (card["known"], card["id"]) == (False, "EEED/VK/0001") and card["now"]["entries"]["n"] == 1
    assert card["month"]["trips"]["now"]["fare"] == 900 and card["month"]["team"]["place"] == 1
    # Truein knows nobody the master does not have.
    assert _get(client, boss, "driver/attendance", id="EEED/VK/0001", month=ist_today().isoformat()[:7]).status_code == 404


def test_one_part_that_cannot_be_read_costs_itself_and_no_more(client, boss, monkeypatch):
    _add(_entry(ONE, 200), _trip(ist_today()))
    monkeypatch.setattr(about, "_jobs", lambda *args, **kwargs: 1 / 0)
    monkeypatch.setattr(months, "_place", lambda *args, **kwargs: 1 / 0)
    card = _driver(client, boss)
    assert card["now"]["jobs"] == {"failed": True} and card["now"]["entries"]["debit"] == 200
    assert card["month"]["team"] == {"failed": True} and card["month"]["trips"]["now"]["fare"] == 800
    monkeypatch.setattr(months, "_year", lambda *args, **kwargs: 1 / 0)
    assert _cab(client, boss)["year"] == [] and _cab(client, boss)["now"]["jobs"] == {"failed": True}


def test_every_part_the_server_sends_is_drawn(client, boss):
    """A part read and drawn nowhere is read for nothing (the gate's was, on the card these dashboards replaced)."""
    cards = (STATIC / "eee_about_cards.js").read_text(encoding="utf-8")
    driver, cab = _driver(client, boss), _cab(client, boss)
    for name in set(driver["now"]) | set(cab["now"]):
        assert re.search(rf"\bnow\.{name}\b|\{{[^}}\n]*\b{name}\b[^}}\n]*\}} = v\.main\.now", cards), name
    for name in (set(driver["month"]) | set(cab["month"])) - SPAN:
        assert re.search(rf"\bm\.{name}\b", cards), name
    for name in SPAN:
        assert re.search(rf"\bm\.{name}\b", cards), name
