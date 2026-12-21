"""The home screen's figures (UI-6, 19 Dec 2026): one rights-filtered read a sign-in.

What matters here is not the arithmetic of any one figure — each is the same aggregate its own page shows —
but that **a module the user cannot see is absent from the reply**, that no figure can take the home screen
down with it, and that the two master counts are counted in the database rather than by loading the row.
"""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.main import app
from app.models import (EeeTaxiAssetDoc, EeeTaxiAssetItem, EeeTaxiAssetLine, EeeTaxiCashCollection,
                        EeeTaxiChallan, EeeTaxiDriverEntry, EeeTaxiDriverMaster, EeeTaxiGateEntry,
                        EeeTaxiVehicleDay, EeeTaxiVehicleState,
                        EeeTaxiKhataEntry, EeeTaxiSalaryMonth, EeeTaxiVehicleMaster, User, UserRole)
from app.services import eee_taxi_home_summary as home
from app.services.auth import get_password_hash
from app.services.eee_rights import to_permissions
from app.services.eee_taxi_drivers import DriverRow, save_driver_rows
from app.services.eee_taxi_mis_query import ist_today
from app.services.eee_taxi_vehicles import VehicleRow, save_vehicle_rows
from app.utils.clock import utcnow

API = "/api/eee-taxi/home/summary"
MINE = "%@home.test.com"
CABS = [VehicleRow(vehicle_no="DL01HS0001", make="TIGOR-EV"), VehicleRow(vehicle_no="DL01HS0002", make="TIGOR-EV"),
        VehicleRow(vehicle_no="DL01HS0003", make="CITREON -EC3")]
DRIVERS = [DriverRow(driver_id="h1", name="Home One", truein_id="EEED/VK/7001", mobile="9000007001", status="Active"),
           DriverRow(driver_id="h2", name="Home Two", truein_id="EEED/VK/7002", mobile="9000007002", status="Active")]
# Everything the summary counts, emptied before and after: the module squares of 21 Dec 2026 count the kit,
# the collections and the trackers too, and another suite's rows would read as this one's figures.
MODELS = (EeeTaxiGateEntry, EeeTaxiDriverEntry, EeeTaxiKhataEntry, EeeTaxiChallan, EeeTaxiSalaryMonth,
          EeeTaxiAssetLine, EeeTaxiAssetDoc, EeeTaxiAssetItem, EeeTaxiCashCollection, EeeTaxiVehicleDay,
          EeeTaxiVehicleState)


@pytest.fixture()
def client():
    with TestClient(app) as c:
        _wipe()
        with SessionLocal() as db:
            save_vehicle_rows(db, CABS, "test")
            save_driver_rows(db, DRIVERS, "test")
            db.commit()
        yield c
        _wipe()


def _wipe():
    with SessionLocal() as db:
        for model in MODELS:
            db.query(model).delete()
        db.query(User).filter(User.email.like(MINE)).delete(synchronize_session=False)
        # The master row keeps Truein's punches of the day for ten minutes, and another suite's copy would
        # give this one a "present" figure it never seeded. The rule here is order independence.
        master = db.get(EeeTaxiDriverMaster, 1)
        if master is not None:
            master.attendance, master.attendance_at = None, None
        db.commit()


def _user(client, email, rights, role=UserRole.USER):
    with SessionLocal() as db:
        db.query(User).filter(User.email == email).delete()
        db.add(User(email=email, hashed_password=get_password_hash("Password123"), role=role, is_active=True,
                    full_name=email.split("@")[0].title(), permissions=to_permissions(rights) if rights else ["eee_taxi"]))
        db.commit()
    token = client.post("/api/auth/login", json={"email": email, "password": "Password123"}).json()["access_token"]
    return {"Authorization": "Bearer " + token}


def _fill():
    """One of each thing the summary counts."""
    today = ist_today()
    with SessionLocal() as db:
        db.add(EeeTaxiGateEntry(vehicle_no="DL01HS0001", driver_key="h1", driver_id="EEED/VK/7001",
                                driver_name="Home One", status="out", out_at=utcnow(), out_by="guard", kms_out=100))
        db.add(EeeTaxiGateEntry(vehicle_no="DL01HS0002", driver_key="h2", driver_id="EEED/VK/7002",
                                driver_name="Home Two", status="in", out_at=utcnow() - timedelta(hours=5),
                                out_by="guard", in_at=utcnow(), in_by="guard", kms_out=100, kms_in=180))
        # Cash pending: a debit of 900 still open and a credit of 100 still open -> 800 pending.
        for amount, kind in ((900, "Debit"), (100, "Credit")):
            db.add(EeeTaxiDriverEntry(entry_at=utcnow(), branch="Vasant Kunj", driver_id="EEED/VK/7001",
                                      driver_name="Home One", amount_type=kind, sub_type="Not Fixed",
                                      reason_code="1026", reason="MMT Cash Pending", amount=amount, section="cash",
                                      debit_month=today.isoformat()[:7], created_by="test"))
        # One already taken from a salary: not pending any more.
        db.add(EeeTaxiDriverEntry(entry_at=utcnow(), branch="Vasant Kunj", driver_id="EEED/VK/7002",
                                  driver_name="Home Two", amount_type="Debit", sub_type="Not Fixed",
                                  reason_code="1026", reason="MMT Cash Pending", amount=5000, section="cash",
                                  debit_month=today.isoformat()[:7], settled_in="some-salary",
                                  settled_as="salary", created_by="test"))
        db.add(EeeTaxiKhataEntry(entry_date=today, kind="in", category="Opening balance", amount=50000,
                                 ref_type="opening", created_by="admin"))
        db.add(EeeTaxiKhataEntry(entry_date=today, kind="out", category="Fuel", amount=2000, created_by="admin"))
        db.add(EeeTaxiChallan(challan_no="CH-HOME-1", vehicle_no="DL01HS0001", offence_at=utcnow(),
                              offence="Over speeding", amount=1500, paid=False, created_by="test"))
        db.add(EeeTaxiChallan(challan_no="CH-HOME-2", vehicle_no="DL01HS0002", offence_at=utcnow(),
                              offence="Parking", amount=500, paid=True, created_by="test"))
        db.add(EeeTaxiSalaryMonth(month="2026-10", status="submitted", sheet={}, net_pay=1100000,
                                  submitted_by="hr", submitted_at=utcnow()))
        db.add(EeeTaxiSalaryMonth(month="2026-11", status="submitted", sheet={}, net_pay=1455764,
                                  submitted_by="hr", submitted_at=utcnow()))
        db.commit()


def test_a_user_sees_only_the_modules_they_may_see(client):
    _fill()
    headers = _user(client, "khata@home.test.com", {"accounts.khata": "s"})
    body = client.get(API, headers=headers).json()
    assert set(body) == {"month", "today", "accounts"}
    assert body["accounts"] == {"balance": 48000}        # 50,000 opening less 2,000 fuel
    assert body["month"] == ist_today().isoformat()[:7]


def test_each_figure_needs_its_own_page_not_the_module(client):
    """Accounts is two pages. A user with the khata and not the branch expenses gets the balance alone, so
    the block is built page by page and not module by module."""
    _fill()
    both = client.get(API, headers=_user(client, "acc@home.test.com",
                                         {"accounts.khata": "s", "accounts.expenses": "s"})).json()
    assert both["accounts"] == {"balance": 48000, "to_clear": 0}
    one = client.get(API, headers=_user(client, "khata2@home.test.com", {"accounts.khata": "s"})).json()
    assert one["accounts"] == {"balance": 48000}


def test_an_admin_gets_every_block(client):
    _fill()
    body = client.get(API, headers=_user(client, "boss@home.test.com", None, role=UserRole.ADMIN)).json()
    # 900 debit - 100 credit; the settled 5,000 is out of both, and the two entries are one driver. The rest
    # is a figure a page, for the module cards of 21 Dec 2026: nothing of the kit, the collections or the
    # trackers is seeded here, so those read 0 and only the gate and the cash entries carry anything.
    assert body["ops"] == {"out_now": 1, "back_today": 1, "cash_pending": 800, "cash_drivers": 1,
                           "debits_month": 0, "debit_entries": 0, "debits_waiting": 0,
                           "kit_value": 0, "kit_low": 0, "collected_today": 0, "collections_today": 0,
                           "on_road": 0, "km_today": 0}
    # the paid 500 is out of the penalty; the three cabs here have no expiry dates, so nothing expired
    assert body["maint"] == {"unpaid": 1, "penalty": 1500, "insurance_expired": 0,
                             "fitness_expired": 0, "tax_expired": 0, "issues": 0, "jobs_open": 0}
    # the last submitted month, not the first, with the people figures beside it (Truein is blank in
    # the tests, so "present" is absent and the two active drivers are both short of their documents)
    assert body["hr"] == {"month": "2026-11", "net_pay": 1455764, "active": 2, "docs_short": 2}
    assert body["masters"] == {"cabs": 3, "drivers": 2}
    assert body["accounts"] == {"balance": 48000, "to_clear": 0}
    assert "trips" in body["mis"] and "fare" in body["mis"]
    assert "waiting" in body["ebilling"]


def test_the_control_room_gets_its_own_figures(client):
    """The dashboard reads more than the module cards did: today beside the month, the fortnight for the
    chart, today's clients for the table, and the counts behind "Needs someone"."""
    _fill()
    body = client.get(API, headers=_user(client, "room@home.test.com", None, role=UserRole.ADMIN)).json()
    mis = body["mis"]
    assert {"trips", "fare", "fare_before", "trips_today", "fare_today", "days", "clients",
            "open_before_today"} <= set(mis)
    assert len(mis["days"]) == 14                       # a bar a day, empty days included
    assert mis["days"][-1][0] == ist_today().isoformat()
    assert all(len(one) == 2 for one in mis["days"])
    # Needs someone: the two cabs' papers are undated here, so nothing has expired; the files are short.
    assert body["hr"]["active"] == 2 and body["hr"]["docs_short"] == 2
    assert body["ops"]["cash_drivers"] == 1
    assert body["today"] == ist_today().isoformat()


def test_the_whole_reply_stays_small(client):
    """It is read on every sign-in, so it must not grow into a page of its own. UI-6's cap was 400 bytes of
    pure scalars; the Control room added the fortnight (14 pairs) and today's clients (8 at most), which on
    the real data is about 1.5 KB. Anything approaching this cap is a list that belongs on a page."""
    _fill()
    raw = client.get(API, headers=_user(client, "small@home.test.com", None, role=UserRole.ADMIN)).content
    assert len(raw) < 3000, len(raw)


def test_a_user_with_no_eee_taxi_right_is_refused(client):
    with SessionLocal() as db:
        db.query(User).filter(User.email == "pallia@home.test.com").delete()
        db.add(User(email="pallia@home.test.com", hashed_password=get_password_hash("Password123"),
                    role=UserRole.USER, is_active=True, permissions=["billing"]))
        db.commit()
    token = client.post("/api/auth/login", json={"email": "pallia@home.test.com", "password": "Password123"}).json()
    assert client.get(API, headers={"Authorization": "Bearer " + token["access_token"]}).status_code == 403


def test_a_block_that_cannot_be_read_costs_its_own_card_and_not_the_home(client, monkeypatch):
    _fill()
    monkeypatch.setattr(home, "_masters", lambda db, rights: (_ for _ in ()).throw(RuntimeError("boom")))
    with SessionLocal() as db:
        with pytest.raises(RuntimeError):
            home.summary(db, {"masters.vehicles": "s"})        # a whole block still raises: _safe is per figure
        monkeypatch.undo()
        monkeypatch.setattr(home, "_count_json", lambda db, model: 1 / 0)
        body = home.summary(db, {key: "s" for key in ("masters.vehicles", "accounts.khata")})
    assert "masters" not in body                                # the figure is left out ...
    assert body["accounts"] == {"balance": 48000}               # ... and everything else is still there


def test_the_master_counts_are_counted_in_the_database(client):
    """`json_array_length`, never a read of the row: it holds every cab and driver, and the home wants a
    number. A master with no row at all counts 0 rather than failing."""
    with SessionLocal() as db:
        assert home._count_json(db, EeeTaxiVehicleMaster) == len(CABS)
        assert home._count_json(db, EeeTaxiDriverMaster) == len(DRIVERS)
        db.query(EeeTaxiVehicleMaster).delete()
        db.commit()
        assert home._count_json(db, EeeTaxiVehicleMaster) == 0
