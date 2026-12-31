"""MIS -> Day report (the user, 18 Dec 2026): one day in full, as the dispatcher's morning report."""
import io
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.models import EeeTaxiDriver, EeeTaxiVehicle
from tests.conftest import seed_drivers, seed_vehicles
from app.database import SessionLocal
from app.main import app
from app.models import EeeTaxiDriverMaster, EeeTaxiMisTrip, EeeTaxiVehicleMaster, User, UserRole
from app.services import truein
from app.services.auth import get_password_hash
from app.services.eee_taxi_contracts import day_lines
from app.services.eee_taxi_day_report import client_label, hours_number, shift_of, team_of
from app.services.eee_taxi_drivers import DriverRow
from app.services.eee_taxi_mis_query import ist_today
from tests.conftest import make_user

ENDPOINT = "/api/eee-taxi/mis"
DAY = ist_today() - timedelta(days=1)
DRIVERS = [
    {"driver_id": "d1", "name": "ETS DRIVER", "truein_id": "EEED/VK/9001", "mobile": "9000000001", "department": "ETS", "shift": "ETS MORNING 8AM", "status": "Active", "branch": "Vasant Kunj"},
    {"driver_id": "d2", "name": "NIGHT ADHOC", "truein_id": "EEED/VK/9002", "mobile": "9000000002", "department": "ADHOC", "shift": "ADHOC NIGHT 8PM", "status": "Active"},
    {"driver_id": "d3", "name": "RENTAL MAN", "truein_id": "EEED/VK/9003", "mobile": "9000000003", "department": "Daily Rental", "shift": "", "status": "Active"},
    {"driver_id": "d4", "name": "PRESENT IDLE", "truein_id": "EEED/VK/9004", "mobile": "9000000004", "department": "ETS", "shift": "ETS DAY", "status": "Active"},
]
PUNCHES = [
    {"emp_id": "EEED/VK/9001", "present_days": 1, "worked_hours": "10:30"},
    {"emp_id": "EEED/VK/9002", "present_days": 1, "worked_hours": "8:00"},
    {"emp_id": "EEED/VK/9004", "present_days": 1, "worked_hours": "9:00"},
]


def _trip(company, driver, **more):
    base = {"date": DAY.isoformat(), "company_name": company, "route_no": more.pop("route", "R"), "dispatcher_name": "Desk",
            "guest_name": "Guest", "driver_id": driver["truein_id"], "driver_name": driver["name"], "driver_contact": driver["mobile"],
            "cab_no": "HR55ZZ0001", "pickup_address": "Sector 37", "pickup_zone": "Gurgaon", "pickup_time": "09:00",
            "drop_location": "Cyber City", "drop_zone": "Gurgaon"}
    return {**base, **more}


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(truein, "has_timesheet_keys", lambda: True)
    monkeypatch.setattr(truein, "fetch_timesheet_summary", lambda start, end: list(PUNCHES))
    with TestClient(app) as c:
        with SessionLocal() as db:
            for model in (EeeTaxiMisTrip, EeeTaxiDriverMaster, EeeTaxiDriver, EeeTaxiVehicleMaster, EeeTaxiVehicle):
                db.query(model).delete()
            seed_drivers(db, DRIVERS)
            seed_vehicles(db, [{"vehicle_no": "HR55ZZ0001", "make": "TIGOR-EV"}])
            if db.query(User).filter(User.email == "day@test.com").first() is None:
                db.add(User(email="day@test.com", hashed_password=get_password_hash("Password123"), role=UserRole.ADMIN, is_active=True))
            db.commit()
        yield c
        with SessionLocal() as db:
            for model in (EeeTaxiMisTrip, EeeTaxiDriverMaster, EeeTaxiDriver, EeeTaxiVehicleMaster, EeeTaxiVehicle):
                db.query(model).delete()
            db.commit()


@pytest.fixture()
def headers(client):
    login = client.post("/api/auth/login", json={"email": "day@test.com", "password": "Password123"})
    return {"Authorization": "Bearer " + login.json()["access_token"]}


def _seed(client, headers):
    ets, night, rental = DRIVERS[0], DRIVERS[1], DRIVERS[2]
    closing = dict(drop_time="10:30", total_kms="20", trip_end_date=DAY.isoformat(), driver_hours="2")
    made = [
        client.post(ENDPOINT, json=_trip("B2C", ets, route="R1", trip_fare="1000", **closing), headers=headers),
        client.post(ENDPOINT, json=_trip("B2C", ets, route="R2", pickup_time="14:00", trip_fare="800", drop_time="15:00", total_kms="10", trip_end_date=DAY.isoformat(), driver_hours="2"), headers=headers),
        client.post(ENDPOINT, json=_trip("MMT", night, route="R3", pickup_time="21:00", trip_fare="600", drop_time="22:00", total_kms="30", trip_end_date=DAY.isoformat(), driver_hours="2"), headers=headers),
        client.post(ENDPOINT, json=_trip("B2C", rental, route="R4", trip_fare="500", **closing), headers=headers),
        client.post(ENDPOINT, json={"date": DAY.isoformat(), "company_name": "Uber", "driver_id": ets["truein_id"], "driver_name": ets["name"],
                                    "driver_contact": ets["mobile"], "trip_fare": "1500", "driver_hours": "6", "no_of_trips": "4"}, headers=headers),
    ]
    for resp in made:
        assert resp.status_code == 201, resp.text


def test_team_shift_and_hours_helpers():
    assert team_of(DriverRow(name="A", department="Daily Rental")) == "Rental"
    assert team_of(DriverRow(name="A", department="Part Time")) == "Part Time"
    assert team_of(DriverRow(name="A", department="TATA")) == "TATA"
    assert team_of(DriverRow(name="A", department="Something else")) == "Something else"
    assert shift_of(DriverRow(name="A", shift="ADHOC NIGHT 8PM")) == "Night" and shift_of(DriverRow(name="A", shift="ETS DAY")) == "Day"
    assert shift_of(DriverRow(name="A")) == ""
    assert hours_number("10:30") == 10.5 and hours_number("7") == 7 and hours_number("") == 0


def test_the_day_report_has_the_trips_the_drivers_and_the_punches(client, headers):
    _seed(client, headers)
    body = client.get(f"{ENDPOINT}/day", params={"date": DAY.isoformat()}, headers=headers).json()
    assert body["date"] == DAY.isoformat() and body["attendance"] == {"available": True, "reason": "", "people": 3, "present": 3}
    assert len(body["trips"]) == 5
    uber = next(t for t in body["trips"] if t["company"] == "Uber")
    assert uber["platform"] and uber["rides"] == 4 and uber["fare"] == 1500 and uber["hours"] == 0 and uber["online_hours"] == 6
    first = next(t for t in body["trips"] if t["route_no"] == "R1")
    # The hours of a corporate trip are the trip's own Driver Hours (2), not its 1.5 from pick-up to drop
    # (the user, 21 Dec 2026: "instead of duration we need to pick driver hour").
    assert (first["team"], first["shift"], first["hours"], first["kms"], first["closed"]) == ("ETS", "Day", 2.0, 20, True)
    rental = next(t for t in body["trips"] if t["route_no"] == "R4")
    assert rental["team"] == "Rental"
    by_id = {d["id"]: d for d in body["drivers"]}
    assert set(by_id) == {"EEED/VK/9001", "EEED/VK/9002", "EEED/VK/9003", "EEED/VK/9004"}   # the idle one is present in Truein
    assert by_id["EEED/VK/9001"]["key"] == "EEEDVK9001" == first["driver_key"]   # what the page adds a driver's trips up by
    assert by_id["EEED/VK/9001"]["present"] is True and by_id["EEED/VK/9001"]["truein_hours"] == 10.5
    assert by_id["EEED/VK/9003"]["present"] is None and by_id["EEED/VK/9003"]["truein_hours"] == 0   # ran, no punch in Truein
    assert by_id["EEED/VK/9004"]["present"] is True and by_id["EEED/VK/9002"]["shift"] == "Night"


def test_the_day_report_defaults_to_yesterday_and_refuses_the_future(client, headers):
    _seed(client, headers)
    assert client.get(f"{ENDPOINT}/day", headers=headers).json()["date"] == DAY.isoformat()
    tomorrow = (ist_today() + timedelta(days=1)).isoformat()
    assert client.get(f"{ENDPOINT}/day", params={"date": tomorrow}, headers=headers).status_code == 422


def test_the_report_still_comes_when_truein_cannot_be_read(client, headers, monkeypatch):
    _seed(client, headers)

    def down(start, end):
        raise truein.TrueinError("timed out")
    monkeypatch.setattr(truein, "fetch_timesheet_summary", down)
    body = client.get(f"{ENDPOINT}/day", params={"date": DAY.isoformat()}, headers=headers).json()
    assert body["attendance"]["available"] is False and "timed out" in body["attendance"]["reason"]
    assert len(body["trips"]) == 5 and all(d["present"] is None for d in body["drivers"])
    assert {d["id"] for d in body["drivers"]} == {"EEED/VK/9001", "EEED/VK/9002", "EEED/VK/9003"}   # the idle one is not known


def test_the_excel_has_the_summary_the_drivers_and_the_trips(client, headers):
    _seed(client, headers)
    resp = client.get(f"{ENDPOINT}/day/export", params={"date": DAY.isoformat()}, headers=headers)
    assert resp.status_code == 200 and f"Day_report_{DAY.isoformat()}.xlsx" in resp.headers["content-disposition"]
    book = load_workbook(io.BytesIO(resp.content))
    assert book.sheetnames == ["Summary", "Drivers", "Trips"]
    summary = book["Summary"]
    assert summary["A3"].value == "Corporate trips" and summary["A4"].value == 4      # the Uber day is not a corporate trip
    fix = day_lines(DAY)[0]["revenue"]   # Tata Play (fix): 10,00,000 over the days of the month, in the revenue (24 Dec 2026)
    assert summary["B4"].value == 4 and summary["D4"].value == round(4400 + fix, 2)   # Uber rides; revenue 1000+800+600+500+1500 + the fix
    assert summary["E4"].value == 3 and summary["F4"].value == 3                     # present in Truein; ran a corporate trip (rental included)
    clients = {row[0]: row for row in summary.iter_rows(min_row=7, values_only=True) if row[0]}
    assert clients["B2C"][1] == 3 and clients["B2C"][2] == 2300 and clients["Uber"][1] == 4
    assert clients["Tata Play (fix)"][1] == 48 and clients["Tata Play (fix)"][2] == fix and clients["Tata Play (fix)"][6] == 0
    # The Drivers sheet is the team's own Daily Driver Revenue sheet, in their own column order (the user,
    # 21 Dec 2026, with his sheet beside ours): Location first, Team and Shift last, no Mobile, no Present.
    people = book["Drivers"]
    heads = [cell.value for cell in people[1]]
    assert heads == ["Location", "Driver Id", "Driver Name", "Corp Trips", "Corp Revenue", "Corp Hours", "Uber",
                     "Uber Hour", "Rapido Earning", "Rapido Hours", "Total Working Hours", "Truein Hours",
                     "Total Revenue", "EPH", "Team", "Shift"]
    rows = list(people.iter_rows(min_row=2, values_only=True))
    drivers = {row[2]: dict(zip(heads, row)) for row in rows if row[0] != "Total"}
    ets = drivers["ETS DRIVER"]
    assert (ets["Corp Trips"], ets["Corp Revenue"], ets["Uber"], ets["Total Revenue"]) == (2, 1800, 1500, 3300)
    assert (ets["Location"], ets["Team"], ets["Shift"]) == ("VK", "ETS", "Day")   # Vasant Kunj in short
    # Both corporate trips carry Driver Hours 2, so four hours of duty, not the 2.5 of pick-up to drop.
    assert ets["Corp Hours"] == 4
    # Uber's hours online come from the MIS row's Driver Hours; the working hours are the corporate ones plus them.
    assert ets["Uber Hour"] == 6 and ets["Total Working Hours"] == round(ets["Corp Hours"] + 6, 2)
    assert ets["Truein Hours"] == 10.5
    # EPH is the team's formula, revenue over the Truein hours less the two-hour break (their own =M/(L-2)),
    # so it stays live in the file, and it is shown to one decimal place.
    assert ets["EPH"] == '=IF(L2>2,M2/(L2-2),"")'
    assert people.cell(row=2, column=14).number_format == "0.0"
    assert drivers["PRESENT IDLE"]["Corp Trips"] == 0 and drivers["PRESENT IDLE"]["Truein Hours"] == 9
    # The foot adds the columns up, as their sheet does, and carries no EPH of its own.
    total = dict(zip(heads, rows[-1]))
    assert total["Location"] == "Total" and total["Corp Trips"] == 4 and total["Total Revenue"] == 4400
    assert total["EPH"] in ("", None)
    # Its colours: 250 and over green, 200 to 249 yellow, under 200 red, and never on the total line.
    span = "N2:N" + str(people.max_row - 1)
    rules = people.conditional_formatting[span]
    assert [(r.operator, r.formula) for r in rules] == [
        (None, ["ISTEXT(N2)"]),     # a blank EPH is text, which Excel ranks above every number: it takes no colour
        ("greaterThanOrEqual", ["250"]), ("between", ["200", "249"]), ("lessThan", ["200"])]
    assert rules[0].stopIfTrue and rules[0].dxf is None
    assert book["Trips"].max_row == 6


def test_the_day_report_is_open_to_the_office_and_closed_to_everyone_else(client):
    """Reports are for all since 24 Dec 2026: no tick on the MIS is needed to read a day. A Pallia account is not the office."""
    with SessionLocal() as db:
        if db.query(User).filter(User.email == "nomis@test.com").first() is None:
            db.add(User(email="nomis@test.com", hashed_password=get_password_hash("Password123"), role=UserRole.USER, is_active=True,
                        permissions=["eee_taxi", "r:ops.cash_collection=s"]))
            db.commit()
    make_user("day-pallia@test.com", role="user", permissions=["accounts"])
    for email, answer in (("nomis@test.com", 200), ("day-pallia@test.com", 403)):
        token = client.post("/api/auth/login", json={"email": email, "password": "Password123"}).json()["access_token"]
        assert client.get(f"{ENDPOINT}/day", headers={"Authorization": f"Bearer {token}"}).status_code == answer, email
    assert client.get(f"{ENDPOINT}/day").status_code in (401, 403)


def test_page_is_registered():
    from pathlib import Path
    static = Path(__file__).resolve().parents[1] / "app" / "static"
    page = (static / "index.html").read_text(encoding="utf-8")
    for needle in ('id="pane-eee-day"', 'eee_day.js', 'tabId === "eee-day"', 'id="dyHead"', 'id="dyRows"', 'id="dyCards"'):
        assert needle in page, needle
    # Since UI-5 (19 Dec 2026) the one list of pages is SHELL_GROUPS; the hidden sidebar and its
    # EEE_TAB_PAGES map of tab -> right are gone, so the page's right is named there.
    shell = (static / "shell.js").read_text(encoding="utf-8")
    assert '...shellReport("eee-day")' in shell


def test_a_trip_with_no_driver_hours_falls_back_to_pick_up_to_drop(client):
    """Driver Hours has been required to close a trip only since 8 Dec 2026, so a trip saved before it has
    nothing else to go on (``_corp_hours``)."""
    from app.services.eee_taxi_day_report import _corp_hours
    data = {"pickup_time": "09:00", "drop_time": "10:30", "trip_end_date": DAY.isoformat(), "driver_hours": "3"}
    assert _corp_hours(DAY, data) == 3.0
    assert _corp_hours(DAY, {**data, "driver_hours": ""}) == 1.5
    assert _corp_hours(DAY, {**data, "driver_hours": "0"}) == 1.5


def test_the_fixed_tata_play_contract_is_a_client_line_a_day_and_the_mis_trips_read_ad_hoc(client, headers):
    """The user, 24 Dec 2026: "in client wise day report add tata play (fix) against the 10 lakh monthly revenue we
    will show 1000000 / no of days in that month as daily revenue and no of trips as 48 the other tata play from
    mis will show as Tata Play (Ad-hoc)"."""
    from calendar import monthrange
    from datetime import date

    _seed(client, headers)
    ets = DRIVERS[0]
    made = client.post(ENDPOINT, json=_trip("TATA Play", ets, route="T1", pickup_time="11:00", trip_fare="700", drop_time="12:00",
                                            total_kms="15", trip_end_date=DAY.isoformat(), driver_hours="2"), headers=headers)
    assert made.status_code == 201, made.text

    body = client.get(f"{ENDPOINT}/day", params={"date": DAY.isoformat()}, headers=headers).json()

    days = monthrange(DAY.year, DAY.month)[1]
    assert body["contracts"] == [{"client": "Tata Play (fix)", "trips": 48, "revenue": round(1_000_000 / days, 2),
                                  "monthly": 1_000_000, "days_in_month": days, "fixed": True}]
    tata = next(t for t in body["trips"] if t["route_no"] == "T1")
    assert tata["company"] == "Tata Play (Ad-hoc)" and tata["fare"] == 700
    assert client_label("TATA Play") == "Tata Play (Ad-hoc)" and client_label("B2C") == "B2C"
    # The contract began in January 2026: a day before it has no line; the daily figure follows the month's days.
    assert day_lines(date(2025, 12, 31)) == [] and day_lines(date(2026, 2, 10))[0]["revenue"] == round(1_000_000 / 28, 2)
    # The MIS itself is untouched: the trip is still the client's own name there.
    listed = client.get(ENDPOINT, params={"date_from": DAY.isoformat(), "date_to": DAY.isoformat()}, headers=headers).json()
    assert any(t["company_name"] == "TATA Play" for t in listed["trips"])


def test_a_maintenance_run_is_on_the_drivers_line_and_in_no_figure_of_the_day(client, headers):
    """The user, 24 Dec 2026: no income of ours, and still part of the driver's revenue."""
    _seed(client, headers)
    read = lambda: load_workbook(io.BytesIO(client.get(f"{ENDPOINT}/day/export", params={"date": DAY.isoformat()}, headers=headers).content))   # noqa: E731
    before = read()
    made = client.post(ENDPOINT, json=_trip("Maintenance", DRIVERS[0], route="WS", trip_fare="400", drop_time="12:00", total_kms="12",
                                            trip_end_date=DAY.isoformat(), driver_hours="3"), headers=headers)
    assert made.status_code == 201, made.text
    trips = client.get(f"{ENDPOINT}/day", params={"date": DAY.isoformat()}, headers=headers).json()["trips"]
    assert [t["company"] for t in trips if t["credit"]] == ["Maintenance"]
    after = read()
    rows = lambda book, name: list(book[name].iter_rows(values_only=True))   # noqa: E731
    old, new = rows(before, "Summary"), rows(after, "Summary")
    assert new[:len(old)] == old and new[-1][:3] == ("Maintenance runs, not income", 1, 400)
    line = lambda book: next(row for row in rows(book, "Drivers") if row[1] == "EEED/VK/9001")   # noqa: E731
    assert (line(after)[3], line(after)[4], line(after)[12]) == (line(before)[3] + 1, line(before)[4] + 400, line(before)[12] + 400)
