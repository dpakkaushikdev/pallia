"""The card a driver's name or a cab's number opens (Q-14, 25 Dec 2026), and the lists that can be asked for one of them.

What matters is that a line of the card says what the page it opens will show, that nobody learns from the card what a page
would refuse them, and that nobody else's rows are in the list it opens.
"""
import re
from datetime import date, datetime, timedelta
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
from app.services import eee_taxi_cash_pending as cash_pending
from app.services.auth import get_password_hash
from app.services.eee_rights import PAGE_KEYS, to_permissions
from app.services.eee_taxi_driver_entries import all_types, now_ist
from app.services.eee_taxi_drivers import DriverRow, save_driver_rows
from app.services.eee_taxi_mis_query import ist_today
from app.services.eee_taxi_vehicles import VehicleRow, save_vehicle_rows

API = "/api/eee-taxi"
ONE, TWO, RENTER, GONE = "EEED/VK/8001", "EEED/VK/8002", "EEED/VK/8003", "EEED/VK/8004"
CAB, OTHER, SOLD = "DL01AB0001", "DL01AB0002", "HR55ZZ9999"
DRIVERS = [DriverRow(driver_id="a1", name="ABOUT ONE", truein_id=ONE, mobile="9000008001", status="Active", department="ETS", branch="Vasant Kunj"),
           DriverRow(driver_id="a2", name="ABOUT TWO", truein_id=TWO, mobile="9000008002", status="Active", department="ETS"),
           DriverRow(driver_id="a3", name="ABOUT RENTER", truein_id=RENTER, status="Active", department="Daily Rental"),
           DriverRow(driver_id="a4", name="ABOUT GONE", truein_id=GONE, status="Deactive", department="ETS")]
CABS = [VehicleRow(vehicle_no=CAB, make="TIGOR-EV", insurance_expiry="03/01/2026", customer="AD-HOC"), VehicleRow(vehicle_no=OTHER, make="CITREON -EC3")]
MODELS = (EeeTaxiAssetLine, EeeTaxiAssetDoc, EeeTaxiAssetItem, EeeTaxiCashCollection, EeeTaxiChallan, EeeTaxiDriverDoc, EeeTaxiDriverEntry, EeeTaxiGateEntry,
          EeeTaxiJobCard, EeeTaxiMaintRequest, EeeTaxiMisTrip, EeeTaxiRentalDriver, EeeTaxiSalaryMonth, EeeTaxiVehicleDay, EeeTaxiVehicleDoc,
          EeeTaxiVehicleState, EeeTaxiDebitCreditType)
MINE = "%@about.test.com"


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
    return _user(client, {page: "s" for page in PAGE_KEYS}, "boss@about.test.com")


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


def _driver(client, headers, truein_id=ONE):
    found = client.get(f"{API}/about/driver", params={"id": truein_id}, headers=headers)
    assert found.status_code == 200, found.text
    return found.json()


def _cab(client, headers, plate=CAB):
    found = client.get(f"{API}/about/cab", params={"no": plate}, headers=headers)
    assert found.status_code == 200, found.text
    return found.json()


# ---- a line says what the page it opens will show ----

def test_the_trips_line_is_the_mis_opened_on_that_driver_or_cab(client, boss):
    """However the ID was typed, a run to the workshop named apart, and nobody else's trip."""
    today, first = ist_today(), ist_today().replace(day=1)
    _add(_trip(today), _trip(today, driver="eeed vk (8001)", fare="700", cab=OTHER), _trip(today, company="Maintenance", fare="300"),
         _trip(today, driver=TWO, fare="9999", cab=OTHER), _trip(first - timedelta(days=1), fare="5000"), _trip(today, driver="", fare="50", cab=""))
    for who, card in (({"driver": ONE}, _driver(client, boss)), ({"cab": CAB}, _cab(client, boss)), ({"cab": "dl 01 ab-0002"}, _cab(client, boss, OTHER))):
        assert card["month"] == [first.isoformat(), today.isoformat()]
        listed = client.get(f"{API}/mis", params={"date_from": first, "date_to": today, **who}, headers=boss).json()
        line, summary = card["pages"]["mis.trips"], listed["summary"]
        assert line["n"] == summary["trips"] == len(listed["trips"]) > 0
        assert line["fare"] == summary["trip_fare"] - summary["maintenance_fare"]
        assert (line["runs"], line["run_fare"]) == (summary["maintenance_trips"], summary["maintenance_fare"])
    assert _driver(client, boss)["pages"]["mis.trips"] == {"n": 3, "open": 3, "fare": 1500, "runs": 1, "run_fare": 300}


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


def test_the_debit_and_credit_lines_are_the_pages_of_their_sections(client, boss):
    old = datetime(2026, 5, 4)
    _add(_entry(ONE, 200), _entry(ONE, 1500), _entry(ONE, 300, kind="Credit"), _entry(ONE, 900, when=old),
         _entry(ONE, 5000, "maintenance", debit_month=None, reason="Third Accident"), _entry(ONE, 700, "uniform", settled_as="recover"),
         _entry(TWO, 9999), _entry(TWO, 9999, "maintenance"))
    pages = _driver(client, boss)["pages"]
    assert pages["ops.debit_credit"] == {"n": 4, "debit": 1700, "credit": 300, "recoverable": 0}   # May was paid before the web app
    assert pages["maint.debit"] == {"n": 1, "debit": 5000, "credit": 0, "recoverable": 0}
    assert pages["ops.uniform_kit"] == {"n": 1, "debit": 0, "credit": 0, "recoverable": 700, "pieces": 0}
    for section, page in (("", "ops.debit_credit"), ("maintenance", "maint.debit"), ("uniform", "ops.uniform_kit")):
        listed = client.get(f"{API}/driver-entries", params={"section": section, "driver": ONE}, headers=boss).json()
        assert len(listed["rows"]) == pages[page]["n"] and {row["driver_id"] for row in listed["rows"]} == {ONE}
    # Dated, what stands outside the dates is that driver's too.
    dated = client.get(f"{API}/driver-entries", params={"driver": ONE, "date_from": "2026-05-01", "date_to": "2026-05-31"}, headers=boss).json()
    assert len(dated["rows"]) == 1 and {row["driver_id"] for row in dated["open_rows"]} == {ONE}


def test_the_cash_pending_line_is_the_page_once_it_has_brought_itself_up_to_date(client, boss, monkeypatch):
    """The card writes nothing, and still says what the page will say after working the MIS out again."""
    monkeypatch.setattr(cash_pending, "now_ist", lambda: datetime(2027, 1, 20, 12))
    monkeypatch.setattr("app.api.eee_taxi_driver_entries.now_ist", lambda: datetime(2027, 1, 20, 12))
    december, january = date(2026, 12, 10), date(2027, 1, 10)
    _add(_trip(december, "MMT", cash_to_receive="1000"), _trip(january, "MMT", cash_to_receive="450.5"), _trip(january, "Uber", cash_to_receive="300"),
         _trip(january, "Rapido", driver=GONE, cash_to_receive="222"), _trip(january, "MMT", driver=RENTER, cash_to_receive="5000"),
         _paid(december, ONE, mmt_cash=600, parking_toll=50), _paid(january, ONE, "Uber", uber_cash=500), _paid(january, TWO, mmt_cash=80),
         _entry(ONE, 1200, "cash", debit_month="2026-11", reason="Rapido Cash Pending"), _entry(ONE, 90, "cash", kind="Credit", debit_month="2026-11", reason="MMT Cash Pending"),
         _entry(ONE, 7000, "cash", debit_month="2026-11", reason="MMT Cash Pending", settled_in="sub", settled_as="salary"))
    before = {who: _driver(client, boss, who)["pages"]["ops.cash_pending"] for who in (ONE, TWO, RENTER, GONE)}
    with SessionLocal() as db:
        assert db.query(EeeTaxiDriverEntry).filter(EeeTaxiDriverEntry.source == "mis").count() == 0   # nothing was written
    for who, line in before.items():
        listed = client.get(f"{API}/driver-entries", params={"section": "cash", "driver": who}, headers=boss).json()["rows"]
        standing = sum(row["amount"] if row["amount_type"] == "Debit" else -row["amount"] for row in listed if row["status"] != "settled")
        assert sum(line["platforms"].values()) == standing, who
    assert before[ONE]["platforms"] == {"mmt": 350 + 450 - 90, "uber": -200, "rapido": 1200, "other": 0}
    assert before[TWO]["platforms"]["mmt"] == -80 and before[GONE]["platforms"]["rapido"] == 222
    assert before[RENTER] == {"platforms": {"mmt": 0, "uber": 0, "rapido": 0, "other": 0}, "rental": True}
    assert _driver(client, boss)["pages"]["ops.cash_pending"] == before[ONE]   # and the same after the page has written them


def test_the_cash_line_and_its_list_and_its_excel_are_that_drivers_this_month(client, boss):
    today, first = ist_today(), ist_today().replace(day=1)
    _add(_paid(today, ONE, mmt_cash=500, mmt_online=100, parking_toll=40), _paid(first, ONE, "Uber", uber_cash=60, misc_expense=5),
         _paid(first - timedelta(days=2), ONE, mmt_cash=9999), _paid(today, TWO, mmt_cash=7777))
    assert _driver(client, boss)["pages"]["ops.cash_collection"] == {"n": 2, "amount": 705}
    asked = {"date_from": first, "date_to": today, "driver": ONE}
    listed = client.get(f"{API}/cash-collections", params=asked, headers=boss).json()["rows"]
    assert len(listed) == 2 and {row["driver_id"] for row in listed} == {ONE}
    sheet = load_workbook(BytesIO(client.get(f"{API}/cash-collections/export", params=asked, headers=boss).content)).active
    ids = [cell.value for row in sheet.iter_rows() for cell in row if cell.value in (ONE, TWO)]
    assert ids == [ONE, ONE]


def test_the_challans_of_a_driver_and_of_a_cab(client, boss):
    """A cab sold since keeps its challans, and one with no date is of every date."""
    def challan(no, cab, driver=None, amount=500, **more):
        return EeeTaxiChallan(challan_no=no, vehicle_no=cab, driver_id=driver, amount=amount, created_by="t", **{"paid": False, **more})
    _add(challan("A1", CAB, ONE), challan("A2", CAB, TWO, 2000, paid=True), challan("A3", OTHER, ONE, 1000, driver_debit=True, paid=True),
         challan("A4", CAB, None, 700, offence_at=datetime(2025, 1, 1)), challan("A5", SOLD, None, 300))
    assert _driver(client, boss)["pages"]["maint.challan"] == {"n": 2, "unpaid": 1, "unpaid_amount": 500, "not_debited": 1, "not_debited_amount": 500}
    assert _cab(client, boss)["pages"]["maint.challan"]["n"] == 3 and _cab(client, boss)["pages"]["maint.challan"]["unpaid_amount"] == 1200
    sold = _cab(client, boss, SOLD)
    assert sold["known"] is False and sold["pages"]["maint.challan"]["n"] == 1 and sold["pages"]["masters.vehicles"] == {}
    for who, numbers in (({"driver": ONE}, {"A1", "A3"}), ({"cab": "dl 01 ab 0001"}, {"A1", "A2", "A4"}), ({"cab": SOLD}, {"A5"})):
        assert {row["challan_no"] for row in client.get(f"{API}/challans", params=who, headers=boss).json()["rows"]} == numbers


def test_the_job_cards_of_a_cab_are_of_every_date(client, boss):
    old = datetime(2026, 3, 1)
    _add(EeeTaxiJobCard(number="JC-2026-0001", vehicle_no=CAB, driver_id=ONE, status="closed", opened_at=old, closed_at=old),
         EeeTaxiJobCard(number="JC-2026-0002", vehicle_no=CAB, status="workshop"), EeeTaxiJobCard(number="JC-2026-0003", vehicle_no=OTHER, status="open"),
         EeeTaxiMaintRequest(vehicle_no=CAB, complaint="Brakes", status="pending", driver_id=ONE), EeeTaxiMaintRequest(vehicle_no=OTHER, complaint="AC", status="pending"))
    assert _cab(client, boss)["pages"]["maint.jobs"] == {"n": 2, "open": 1, "number": "JC-2026-0002", "issues": 1, "waiting": 1}
    assert _driver(client, boss)["pages"]["maint.jobs"] == {"n": 1, "open": 0, "number": "", "issues": 1, "waiting": 1}
    every = client.get(f"{API}/maint", params={"cab": CAB, "date_from": "", "date_to": ""}, headers=boss).json()
    assert [card["number"] for card in every["jobs"]] == ["JC-2026-0002", "JC-2026-0001"] and len(every["requests"]) == 1
    assert (every["from"], every["to"]) == ("", "")
    month = client.get(f"{API}/maint", headers=boss).json()   # with nothing asked, the month so far and everybody's, as before
    assert month["from"] == ist_today().replace(day=1).isoformat()
    assert {card["number"] for card in month["jobs"]} == {"JC-2026-0002", "JC-2026-0003"}


# ---- who has which cab ----

def test_who_has_the_cab_is_the_gates_word_then_the_days_trips_then_the_rent(client, boss):
    today = ist_today()
    assert _driver(client, boss)["with"] is None and _cab(client, boss)["with"] is None
    _add(EeeTaxiRentalDriver(driver_key="EEEDVK8003", driver_id=RENTER, vehicle_no=CAB, created_by="t"))
    assert _driver(client, boss, RENTER)["with"] == {"why": "rent", "cab": CAB}
    assert _cab(client, boss)["with"] == {"why": "rent", "cab": CAB, "driver_id": RENTER, "driver_name": "ABOUT RENTER"}
    _add(_trip(today, pickup_time="08:00", drop_time="09:00"), _trip(today, cab=OTHER, pickup_time="07:00"))
    assert _driver(client, boss)["with"]["cab"] == OTHER   # the trip still open, though it began before the other
    assert _cab(client, boss)["with"]["driver_id"] == ONE and _cab(client, boss)["with"]["why"] == "trip"
    _add(EeeTaxiGateEntry(vehicle_no=CAB, driver_key="a2", driver_id=TWO, driver_name="ABOUT TWO", status="out", out_at=now_ist()))
    card = _cab(client, boss)
    assert (card["with"]["why"], card["with"]["driver_id"]) == ("out", TWO) and card["with"]["since"]
    assert (_driver(client, boss, TWO)["with"]["why"], _driver(client, boss, TWO)["with"]["cab"]) == ("out", CAB)


def test_the_documents_of_a_driver_and_of_a_cab(client, boss):
    _add(EeeTaxiDriverDoc(driver_key="EEEDVK8001", kind="photo", proof_type="image/jpeg", created_by="t"),
         EeeTaxiDriverDoc(driver_key="EEEDVK8001", kind="pan", proof_type="application/pdf", created_by="t"), EeeTaxiVehicleDoc(vehicle_no=CAB, kind="rc"))
    card = _driver(client, boss)
    assert card["photo"] and card["pages"]["hr.hiring"]["n"] == 2
    assert card["pages"]["hr.hiring"]["missing"] == ["Aadhaar card, front", "Driving licence, front", "Police verification", "Bank proof", "Signed document"]
    line = _cab(client, boss)["pages"]["masters.vehicles"]
    assert line["dates"]["insurance_expiry"] == "03/01/2026" and line["missing"] == ["Insurance", "Fitness certificate", "Road tax receipt"]


def test_every_line_the_server_reads_has_a_place_on_the_card_and_words(client, boss):
    """A figure worked out and drawn nowhere is read for nothing (the gate's was); one with no words breaks the card."""
    code = (Path(__file__).parent.parent / "app" / "static" / "eee_about.js").read_text(encoding="utf-8")
    drawn = {kind: set(re.findall(r'"([\w.]+)"', pages)) for kind, pages in re.findall(r"^  (driver|cab): \[([^\]]*)\]", code, re.M)}
    said = set(re.findall(r'^  "([\w.]+)": ', code[code.index("const AB_SAYS"):], re.M))
    assert set(_driver(client, boss)["pages"]) == drawn["driver"]
    assert set(_cab(client, boss)["pages"]) | {"maint.master"} == drawn["cab"]   # the vehicle master is one page under two names
    assert drawn["driver"] | drawn["cab"] == said


# ---- rights ----

def test_a_page_the_user_may_not_see_is_not_on_the_card(client):
    _add(_trip(ist_today()), _entry(ONE, 200), EeeTaxiChallan(challan_no="B1", vehicle_no=CAB, driver_id=ONE, amount=500, created_by="t"),
         EeeTaxiDriverDoc(driver_key="EEEDVK8001", kind="photo", proof_type="image/jpeg", created_by="t"))
    guard = _user(client, {"ops.in_out": "sa"})
    card = _driver(client, guard)
    assert card["pages"] == {} and card["photo"] is None and card["with"] is None   # no word of the day's trips either
    assert card["name"] == "ABOUT ONE"
    assert _cab(client, guard)["pages"] == {}
    upkeep = _user(client, {"maint.challan": "s", "maint.master": "s"})
    assert set(_driver(client, upkeep)["pages"]) == {"maint.challan"} and _driver(client, upkeep)["photo"]
    assert set(_cab(client, upkeep)["pages"]) == {"maint.challan", "maint.master"}
    # The lists are refused as before: asking for one driver opens no door.
    for path in ("mis", "driver-entries", "cash-collections", "driver-entries?section=cash"):
        assert client.get(f"{API}/{path}", params={"driver": ONE}, headers=upkeep).status_code == 403, path


def test_a_drivers_own_login_opens_no_card(client):
    his = _user(client, None, "his@about.test.com", driver_id=ONE)
    for path, asked in (("driver", {"id": ONE}), ("driver", {"id": TWO}), ("cab", {"no": CAB})):
        assert client.get(f"{API}/about/{path}", params=asked, headers=his).status_code == 403


def test_nobody_is_not_a_driver_and_a_driver_not_in_the_master_still_has_a_card(client, boss):
    assert client.get(f"{API}/about/driver", params={"id": "N/A"}, headers=boss).status_code == 404
    assert client.get(f"{API}/about/cab", params={"no": "--"}, headers=boss).status_code == 404
    _add(_entry("EEED/VK/0001", 400))
    card = _driver(client, boss, "EEED/VK/0001")
    assert (card["known"], card["name"], card["id"]) == (False, "", "EEED/VK/0001") and card["pages"]["ops.debit_credit"]["n"] == 1


def test_one_figure_that_cannot_be_read_costs_its_own_line(client, boss, monkeypatch):
    _add(_entry(ONE, 200))
    monkeypatch.setattr(about, "trips_with", lambda *args, **kwargs: 1 / 0)
    pages = _driver(client, boss)["pages"]
    assert pages["mis.trips"] == {"failed": True} and pages["ops.debit_credit"]["debit"] == 200
