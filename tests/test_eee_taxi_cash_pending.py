"""Cash pending worked out from the MIS (the user, 8 Dec 2026): a driver's Cash to be Collected on MMT, Uber and
Rapido in the salary month (the 7th to the 6th) less what he handed in on the Cash Collection page."""
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from app.models import EeeTaxiDriver
from tests.conftest import seed_drivers
from app.database import SessionLocal
from app.main import app
from app.models import (EeeTaxiCashCollection, EeeTaxiDebitCreditType, EeeTaxiDriverEntry, EeeTaxiDriverMaster,
                        EeeTaxiMisTrip)
from app.services.eee_taxi_cash_pending import LIVE_FROM, collected, due, period, sync
from app.services.eee_taxi_driver_entries import CREDIT, DEBIT, TO_RECOVER, all_types, entries_by_driver
from app.services.eee_taxi_drivers import DriverRow

ONE, TWO, GONE = "EEED/VK/9001", "EEED/VK/9002", "EEED/VK/9003"
DRIVERS = [DriverRow(driver_id="d1", name="DRIVER ONE", truein_id=ONE, status="Active"),
           DriverRow(driver_id="d2", name="DRIVER TWO", truein_id=TWO, status="Active"),
           DriverRow(driver_id="d3", name="DRIVER GONE", truein_id=GONE, status="Deactive")]
MONTH = "2026-12"


def _trip(day: str, company: str, driver: str, cash: str, fare: str = "500") -> EeeTaxiMisTrip:
    data = {"date": day, "company_name": company, "driver_id": driver, "trip_fare": fare, "cash_to_receive": cash}
    return EeeTaxiMisTrip(trip_date=date.fromisoformat(day), company_name=company, data=data, created_by="t", updated_by="t")


def _paid(day: str, driver: str, client: str = "", **money) -> EeeTaxiCashCollection:
    return EeeTaxiCashCollection(collected_at=datetime.fromisoformat(day + "T10:00"), driver_id=driver, client=client,
                                 created_by="t", **money)


@pytest.fixture()
def db():
    with TestClient(app):
        with SessionLocal() as session:
            for model in (EeeTaxiDriverEntry, EeeTaxiDebitCreditType, EeeTaxiMisTrip, EeeTaxiCashCollection, EeeTaxiDriverMaster, EeeTaxiDriver):
                session.query(model).delete()
            seed_drivers(session, [driver.model_dump() for driver in DRIVERS])
            session.commit()
            all_types(session)   # seeds the master lines, the three cash pending lines among them
            session.commit()
            yield session
            for model in (EeeTaxiDriverEntry, EeeTaxiMisTrip, EeeTaxiCashCollection):
                session.query(model).delete()
            session.commit()


def test_the_salary_month_runs_from_the_7th_to_the_6th():
    """The user, 8 Dec 2026: 6 Nov to 6 Dec is November, and the 6th ends a period."""
    assert period("2026-12") == (date(2026, 12, 7), date(2027, 1, 6))
    assert period("2026-11") == (date(2026, 11, 7), date(2026, 12, 6))
    assert LIVE_FROM == "2026-12"


def test_due_adds_the_mis_cash_to_be_collected_by_driver_and_platform_within_the_period(db):
    db.add_all([_trip("2026-12-07", "MMT", ONE, "882"), _trip("2027-01-06", "MMT", ONE, "100"),
                _trip("2026-12-06", "MMT", ONE, "999"), _trip("2027-01-07", "MMT", ONE, "999"),
                _trip("2026-12-10", "Uber", ONE, "284.92"), _trip("2026-12-10", "Rapido", TWO, "937"),
                _trip("2026-12-10", "Tata Play", ONE, "777"), _trip("2026-12-10", "MMT", "", "50")])
    db.commit()
    found, unplaced = due(db, *period(MONTH))
    assert found == {("mmt", "EEEDVK9001"): 982, ("uber", "EEEDVK9001"): 284.92, ("rapido", "EEEDVK9002"): 937}
    assert unplaced == 1   # an MMT trip with no driver from the master


def test_collected_is_cash_online_and_expenses_against_the_rows_client(db):
    """The user, 8 Dec 2026: what the driver hands in is the cash, the online and the expenses he paid."""
    db.add_all([_paid("2026-12-08", ONE, "MMT", mmt_cash=500, mmt_online=200, parking_toll=50, misc_expense=10),
                _paid("2026-12-09", ONE, "Uber", uber_cash=100),
                _paid("2026-12-09", ONE, "Daily Rental", rental_cash=1500, parking_toll=40),
                # AppSheet's older form: money on several clients, the expenses go with the largest
                _paid("2026-12-10", TWO, "", uber_cash=100, rapido_cash=300, parking_toll=20),
                _paid("2026-12-06", ONE, "MMT", mmt_cash=999)])
    db.commit()
    assert collected(db, *period(MONTH)) == {("mmt", "EEEDVK9001"): 760, ("uber", "EEEDVK9001"): 100,
                                             ("uber", "EEEDVK9002"): 100, ("rapido", "EEEDVK9002"): 320}


def test_sync_writes_one_cash_pending_entry_a_driver_a_platform_and_keeps_it_up_to_date(db):
    db.add_all([_trip("2026-12-08", "MMT", ONE, "1000"), _trip("2026-12-08", "Uber", ONE, "300"),
                _trip("2026-12-08", "Rapido", GONE, "400"),
                _paid("2026-12-09", ONE, "MMT", mmt_cash=700), _paid("2026-12-09", ONE, "Uber", uber_cash=500)])
    db.commit()
    sync(db, MONTH)
    rows = {row.reason: row for row in db.query(EeeTaxiDriverEntry)}
    mmt, uber, rapido = rows["MMT Cash Pending"], rows["Uber Cash Pending"], rows["Rapido Cash Pending"]
    assert (mmt.amount_type, mmt.amount, mmt.driver_id, mmt.debit_month, mmt.section, mmt.source) == (DEBIT, 300, ONE, MONTH, "cash", "mis")
    assert (uber.amount_type, uber.amount) == (CREDIT, 200)   # handed in more than was to be collected
    assert (rapido.amount, rapido.settled_as, rapido.debit_month) == (400, TO_RECOVER, None)   # the driver has left
    kinds = sorted((e["kind"], e["amount"]) for e in entries_by_driver(db, MONTH)["EEEDVK9001"])
    assert kinds == [("cash_mmt", 300), ("cash_uber", 200)]

    db.add(_paid("2026-12-20", ONE, "MMT", mmt_cash=300))   # he hands in the rest
    db.commit()
    sync(db, MONTH)
    assert {row.reason for row in db.query(EeeTaxiDriverEntry)} == {"Uber Cash Pending", "Rapido Cash Pending"}
    sync(db, MONTH)
    assert db.query(EeeTaxiDriverEntry).count() == 2   # running it again adds nothing


def test_sync_leaves_a_settled_entry_and_other_entries_alone(db):
    db.add(_trip("2026-12-08", "MMT", ONE, "1000"))
    db.commit()
    sync(db, MONTH)
    entry = db.query(EeeTaxiDriverEntry).one()
    entry.settled_in, entry.settled_as = "sub1", "salary"
    db.add(EeeTaxiDriverEntry(entry_at=datetime(2026, 12, 9), driver_id=TWO, amount_type=DEBIT, reason="MMT Cash Pending",
                              amount=50, section="cash", debit_month=MONTH, source="manual", created_by="t", updated_by="t"))
    db.add(_paid("2026-12-09", ONE, "MMT", mmt_cash=1000))
    db.commit()
    sync(db, MONTH)
    amounts = sorted((row.source, row.amount) for row in db.query(EeeTaxiDriverEntry))
    assert amounts == [("manual", 50), ("mis", 1000)]


def test_months_before_december_2026_keep_what_was_loaded_from_the_ops_sheet(db):
    db.add(_trip("2026-11-20", "MMT", ONE, "1000"))
    db.commit()
    sync(db, "2026-11")
    assert db.query(EeeTaxiDriverEntry).count() == 0


def test_open_months_run_from_december_2026_to_the_one_today_is_in():
    from app.services.eee_taxi_cash_pending import open_months

    assert open_months(date(2026, 12, 6)) == []
    assert open_months(date(2026, 12, 7)) == ["2026-12"]
    assert open_months(date(2027, 2, 7)) == ["2026-12", "2027-01", "2027-02"]


def test_the_cash_pending_page_brings_the_worked_out_entries_up_to_date(db):
    from app.models import User, UserRole
    from app.services.auth import get_password_hash

    db.add(_trip("2026-12-08", "MMT", ONE, "1000"))
    db.query(User).filter(User.email == "cash-pending@test.com").delete()
    db.add(User(email="cash-pending@test.com", hashed_password=get_password_hash("Password123"), role=UserRole.USER,
                is_active=True, permissions=["eee_taxi"]))
    db.commit()
    with TestClient(app) as client:
        token = client.post("/api/auth/login", json={"email": "cash-pending@test.com", "password": "Password123"}).json()["access_token"]
        rows = client.get("/api/eee-taxi/driver-entries?section=cash", headers={"Authorization": f"Bearer {token}"}).json()["rows"]
    assert [(row["reason"], row["amount"]) for row in rows] == [("MMT Cash Pending", 1000)]


def test_cash_by_day_lists_each_drivers_day_on_a_client_with_what_he_owes_handed_in_and_still_pending(db):
    from app.services.eee_taxi_cash_pending import by_day

    db.add_all([_trip("2026-12-07", "MMT", ONE, "870"), _trip("2026-12-07", "MMT", ONE, "130"),
                _trip("2026-12-07", "Uber", ONE, "300"), _trip("2026-12-08", "MMT", TWO, "0"),
                _trip("2026-12-08", "MMT", "", "50"), _trip("2026-12-09", "MMT", ONE, "999"),
                _paid("2026-12-07", ONE, "MMT", mmt_cash=600, parking_toll=100),
                _paid("2026-12-08", TWO, "MMT", mmt_cash=40)])
    db.commit()
    rows = by_day(db, date(2026, 12, 7), date(2026, 12, 8), "MMT")
    assert [(r["date"], r["driver_name"], r["client"], r["to_collect"], r["collected"], r["pending"]) for r in rows] == [
        ("2026-12-07", "DRIVER ONE", "MMT", 1000, 700, 300),
        ("2026-12-08", "", "MMT", 50, 0, 50),            # no Driver ID in the MIS: shown, so it can be fixed
        ("2026-12-08", "DRIVER TWO", "MMT", 0, 40, -40),  # handed in with nothing to collect
    ]
    assert len(by_day(db, date(2026, 12, 7), date(2026, 12, 8), "")) == 4   # all clients: Uber's day as well


def test_cash_by_day_endpoint_checks_its_dates_and_client(db):
    from app.models import User, UserRole
    from app.services.auth import get_password_hash

    db.add(_trip("2026-12-07", "MMT", ONE, "870"))
    db.query(User).filter(User.email == "cash-day@test.com").delete()
    db.add(User(email="cash-day@test.com", hashed_password=get_password_hash("Password123"), role=UserRole.USER,
                is_active=True, permissions=["eee_taxi"]))
    db.commit()
    url = "/api/eee-taxi/driver-entries/cash-by-day"
    with TestClient(app) as client:
        token = client.post("/api/auth/login", json={"email": "cash-day@test.com", "password": "Password123"}).json()["access_token"]
        auth = {"Authorization": f"Bearer {token}"}
        ok = client.get(url, params={"date_from": "2026-12-07", "date_to": "2026-12-08", "client": "MMT"}, headers=auth)
        assert ok.status_code == 200 and ok.json()["rows"][0]["pending"] == 870
        assert client.get(url, params={"date_from": "2026-12-08", "date_to": "2026-12-07"}, headers=auth).status_code == 400
        assert client.get(url, params={"date_from": "2026-12-07", "date_to": "2026-12-08", "client": "Ola"}, headers=auth).status_code == 400
        assert client.get(url, params={"date_from": "2026-12-07", "date_to": "2026-12-08"}).status_code == 401


def test_a_daily_rental_driver_has_no_cash_pending_and_is_not_in_the_cash_report(db):
    """The user, 9 Dec 2026: a rental driver pays us a daily rent, the cash of his rides is his own and what he
    hands in is rent, so he would only make the totals wrong."""
    from app.services.eee_taxi_cash_pending import by_day

    renter = "EEED/TP/9004"
    drivers = DRIVERS + [DriverRow(driver_id="d4", name="DRIVER RENT", truein_id=renter, status="Active", department="Daily Rental")]
    seed_drivers(db, drivers)
    db.add_all([_trip("2026-12-08", "Uber", renter, "900"), _trip("2026-12-08", "Uber", ONE, "400"),
                _paid("2026-12-08", renter, "Uber", uber_cash=300), _paid("2026-12-08", renter, "Daily Rental", rental_cash=1500),
                _paid("2026-12-08", ONE, "Uber", uber_cash=100)])
    db.commit()

    rows = by_day(db, date(2026, 12, 7), date(2026, 12, 8))
    assert [(r["driver_id"], r["to_collect"], r["collected"], r["pending"]) for r in rows] == [(ONE, 400, 100, 300)]

    sync(db, MONTH)
    kept = db.query(EeeTaxiDriverEntry).filter(EeeTaxiDriverEntry.source == "mis").all()
    assert [(e.driver_id, e.amount) for e in kept] == [(ONE, 300)]


def test_an_entry_worked_out_before_for_a_rental_driver_goes_on_the_next_sync(db):
    renter = "EEED/TP/9004"
    db.add(_trip("2026-12-08", "Uber", renter, "900"))
    db.commit()
    sync(db, MONTH)   # he is not in the master yet: an entry is made
    assert db.query(EeeTaxiDriverEntry).filter(EeeTaxiDriverEntry.source == "mis").count() == 1

    seed_drivers(db, DRIVERS + [DriverRow(driver_id="d4", name="DRIVER RENT", truein_id=renter, status="Active", department="Daily Rental")])
    db.commit()
    assert sync(db, MONTH)["removed"] == 1
    assert db.query(EeeTaxiDriverEntry).filter(EeeTaxiDriverEntry.source == "mis").count() == 0


def test_the_form_opens_a_cash_credit_as_the_minus_it_is():
    """A credit is listed as -500 and was opened as 500: saved with only its remark changed, the server read the
    plus as a debit, so what the driver was owed became what he owes (found 31 Dec 2026)."""
    from pathlib import Path
    page = (Path(__file__).resolve().parents[1] / "app" / "static" / "eee_ops.js").read_text(encoding="utf-8")
    assert '$("#dcAmount").value = row ? dcSigned(row) : "";' in page
    assert 'if (asEntered) $("#dcAmount").value = dcSigned(row);' in page
