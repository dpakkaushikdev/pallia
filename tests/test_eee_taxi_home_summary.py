"""The home screen's figures (UI-6, 19 Dec 2026): one rights-filtered read a sign-in.

What matters here is not the arithmetic of any one figure — each is the same aggregate its own page shows —
but that **a module the user cannot see is absent from the reply**, that no figure can take the home screen
down with it, and that the two master counts are counted in the database rather than by loading the row.
"""
import inspect
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from tests.conftest import clear_vehicles
from app.database import SessionLocal
from app.main import app
from app.models import (EeeTaxiAssetDoc, EeeTaxiAssetItem, EeeTaxiAssetLine, EeeTaxiCashCollection,
                        EeeTaxiChallan, EeeTaxiDriverEntry, EeeTaxiDriverMaster, EeeTaxiGateEntry,
                        EeeTaxiMisTrip, EeeTaxiVehicleDay, EeeTaxiVehicleState,
                        EeeTaxiKhataEntry, EeeTaxiSalaryMonth, User, UserRole)
from app.services import eee_taxi_home_summary as home
from app.services.auth import get_password_hash
from app.services.eee_rights import to_permissions
from app.services.eee_taxi_drivers import DriverRow, save_driver_rows
from app.services.eee_taxi_mis_query import fare_by_driver, ist_today
from app.services.eee_taxi_vehicles import VehicleRow, save_vehicle_rows
from app.utils.clock import utcnow

API = "/api/eee-taxi/home/summary"
PERIOD_API = "/api/eee-taxi/home/period"
MINE = "%@home.test.com"
CABS = [VehicleRow(vehicle_no="DL01HS0001", make="TIGOR-EV"), VehicleRow(vehicle_no="DL01HS0002", make="TIGOR-EV"),
        VehicleRow(vehicle_no="DL01HS0003", make="CITREON -EC3")]
DRIVERS = [DriverRow(driver_id="h1", name="Home One", truein_id="EEED/VK/7001", mobile="9000007001", status="Active"),
           DriverRow(driver_id="h2", name="Home Two", truein_id="EEED/VK/7002", mobile="9000007002", status="Active")]
# Everything the summary counts, emptied before and after: the module squares of 21 Dec 2026 count the kit,
# the collections and the trackers too, and another suite's rows would read as this one's figures.
MODELS = (EeeTaxiGateEntry, EeeTaxiDriverEntry, EeeTaxiKhataEntry, EeeTaxiChallan, EeeTaxiSalaryMonth,
          EeeTaxiAssetLine, EeeTaxiAssetDoc, EeeTaxiAssetItem, EeeTaxiCashCollection, EeeTaxiVehicleDay,
          EeeTaxiVehicleState, EeeTaxiMisTrip)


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


def _trip(company, day, fare, *, driver="", name="", hours="", kms="", closed=True):
    """One MIS row. A corporate duty counts as closed once it carries a fare, a drop, kms, an end date and
    the driver's hours; Uber and Rapido rows are a driver-day with its rides."""
    data = {"company_name": company, "trip_fare": str(fare), "driver_id": driver, "driver_name": name,
            "driver_hours": hours, "total_kms": kms}
    if company in ("Uber", "Rapido"):
        data["no_of_trips"] = "4"
    elif closed:
        data.update({"drop_time": "18:00", "trip_end_date": day.isoformat(), "pickup_time": "09:00"})
    return EeeTaxiMisTrip(company_name=company, trip_date=day, data=data, created_by="test")


def _trips():
    """Today's duties, none of them closed yet, and a closed one yesterday, with Uber beside them."""
    today, yesterday = ist_today(), ist_today() - timedelta(days=1)
    with SessionLocal() as db:
        db.add(_trip("PWC", today, 0, driver="EEED/VK/7001", name="Home One", closed=False))
        db.add(_trip("PWC", today, 0, driver="EEED/VK/7002", name="Home Two", closed=False))
        db.add(_trip("EY", yesterday, 2000, driver="EEED/VK/7001", name="Home One", hours="8", kms="40"))
        db.add(_trip("PWC", yesterday, 1000, driver="EEED/VK/7002", name="Home Two", hours="6", kms="20"))
        db.add(_trip("Uber", yesterday, 500, driver="EEED/VK/7002", name="Home Two", hours="5"))
        db.commit()


def test_a_user_sees_only_the_modules_they_may_see(client):
    _fill()
    headers = _user(client, "khata@home.test.com", {"accounts.khata": "s"})
    body = client.get(API, headers=headers).json()
    assert set(body) == {"month", "today", "accounts"}
    assert body["accounts"] == {"balance": 48000, "asked": 0}        # 50,000 opening less 2,000 fuel
    assert body["month"] == ist_today().isoformat()[:7]


def test_each_figure_needs_its_own_page_not_the_module(client):
    """Accounts is two pages. A user with the khata and not the Expense Book gets the balance alone, so
    the block is built page by page and not module by module."""
    _fill()
    both = client.get(API, headers=_user(client, "acc@home.test.com",
                                         {"accounts.khata": "s", "accounts.expenses": "s"})).json()
    assert both["accounts"] == {"balance": 48000, "asked": 0, "to_clear": 0, "to_pay": 0}
    one = client.get(API, headers=_user(client, "khata2@home.test.com", {"accounts.khata": "s"})).json()
    assert one["accounts"] == {"balance": 48000, "asked": 0}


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
    assert body["accounts"] == {"balance": 48000, "asked": 0, "to_clear": 0, "to_pay": 0}
    assert "trips" in body["mis"] and "fare" in body["mis"]
    assert "waiting" in body["ebilling"]


def test_the_control_room_gets_its_own_figures(client):
    """The dashboard reads more than the module cards did: today's clients for the table, the counts
    behind "Needs someone", and the chip the home opens on, so a sign-in is still one request."""
    _fill()
    body = client.get(API, headers=_user(client, "room@home.test.com", None, role=UserRole.ADMIN)).json()
    mis = body["mis"]
    # Today is back in the summary (22 Dec 2026): it feeds the band across the top, which no chip moves.
    assert set(mis) == {"trips", "fare", "trips_today", "closed_today", "fare_today", "open_before_today"}
    # The chart, the clients and the top drivers are the period's, which a chip replaces.
    assert not {"days", "clients"} & set(mis)
    assert body["period"]["period"] == home.DEFAULT_PERIOD
    assert {"clients", "top", "days", "before_days", "hours", "revenue"} <= set(body["period"])
    assert len(body["period"]["hours"]) == 24
    assert len(body["period"]["before_days"]) == len(body["period"]["days"])
    # Needs someone: the two cabs' papers are undated here, so nothing has expired; the files are short.
    assert body["hr"]["active"] == 2 and body["hr"]["docs_short"] == 2
    assert body["ops"]["cash_drivers"] == 1
    assert body["today"] == ist_today().isoformat()


# ── the period chips (22 Dec 2026) ─────────────────────────────────────────────
#
# The user: "also need yesterday, today, last mnth, this month filter but make sure some things matter for
# today only ... driver presence, revenue by client, need fix wont change with filter". So the chips move
# one block and nothing else, and the figures pinned to now stay where they are.


def test_a_chip_is_a_whole_period_measured_against_the_one_before_it():
    today = date(2026, 12, 22)
    assert home.period_range("today", today)[:2] == (today, today)
    assert home.period_range("today", today)[2:4] == (date(2026, 12, 21), date(2026, 12, 21))
    assert home.period_range("yesterday", today)[:2] == (date(2026, 12, 21), date(2026, 12, 21))
    # the month so far, against the same days of last month, so it reads alike on the 5th and the 25th
    assert home.period_range("month", today)[:4] == (date(2026, 12, 1), today,
                                                     date(2026, 11, 1), date(2026, 11, 22))
    assert home.period_range("last_month", today)[:4] == (date(2026, 11, 1), date(2026, 11, 30),
                                                          date(2026, 10, 1), date(2026, 10, 31))
    # 31 October has no 31 November to compare against: the shorter month ends the stretch
    assert home.period_range("month", date(2026, 3, 31))[2:4] == (date(2026, 2, 1), date(2026, 2, 28))


def test_the_revenue_is_corporate_uber_and_rapido_together(client):
    """The home used to print the corporate figure alone and call it the revenue, which left Uber and
    Rapido out of the headline. Each stream is counted apart and they are added."""
    _trips()
    body = client.get(f"{PERIOD_API}?period=yesterday",
                      headers=_user(client, "rev@home.test.com", None, role=UserRole.ADMIN)).json()
    assert body["period"] == "yesterday" and body["label"] == "Yesterday"
    assert (body["corp"], body["uber"], body["rapido"]) == (3000, 500, 0)
    assert body["revenue"] == 3500
    assert body["corp_trips"] == 2 and body["closed"] == 2    # both corporate duties are closed
    assert body["trips"] == 6                                 # two duties and the Uber row's four rides


def test_a_duty_closed_the_next_day_reads_as_open_and_not_as_nothing_earned(client):
    """The user, 22 Dec 2026: today's clients never showed any revenue, because a duty is closed the next
    day. The figures now say how many are closed, so a zero explains itself."""
    _trips()
    headers = _user(client, "open@home.test.com", None, role=UserRole.ADMIN)
    today = client.get(f"{PERIOD_API}?period=today", headers=headers).json()
    assert today["corp_trips"] == 2 and today["closed"] == 0 and today["revenue"] == 0
    assert today["clients"] == [{"name": "PWC", "trips": 2, "closed": 0, "fare": 0, "kms": 0}]


def test_the_chart_always_has_a_fortnight_behind_a_one_day_chip(client):
    """One bar says nothing, so a day chip still gets the days before it."""
    _trips()
    headers = _user(client, "chart@home.test.com", None, role=UserRole.ADMIN)
    day = client.get(f"{PERIOD_API}?period=today", headers=headers).json()
    assert len(day["days"]) == home.CHART_DAYS
    assert day["days"][-1][0] == ist_today().isoformat()
    assert all(len(one) == 2 for one in day["days"])
    month = client.get(f"{PERIOD_API}?period=last_month", headers=headers).json()
    first, last, *_ = home.period_range("last_month", ist_today())
    assert len(month["days"]) == max(home.CHART_DAYS, (last - first).days + 1)


def test_the_clients_of_the_period_come_off_the_revenue_read(client):
    """The user, 22 Dec 2026: "today by client isnt moving with any filter ?". The clients are the period's
    own, and they cost no query of their own: the same grouped read gives the revenue and the breakdown."""
    _trips()
    headers = _user(client, "cl@home.test.com", None, role=UserRole.ADMIN)
    rows = client.get(f"{PERIOD_API}?period=yesterday", headers=headers).json()["clients"]
    assert [(one["name"], one["fare"], one["trips"]) for one in rows] == [
        ("EY", 2000, 1), ("PWC", 1000, 1), ("Uber", 500, 4)]      # best first, Uber by its rides
    assert len(rows) <= home.TOP_CLIENTS


def test_the_top_earners_are_corp_uber_and_rapido_by_driver(client):
    """Three names, hired cabs left out, the same figure the top revenue incentive goes by."""
    _trips()
    body = client.get(f"{PERIOD_API}?period=yesterday",
                      headers=_user(client, "top@home.test.com", None, role=UserRole.ADMIN)).json()
    assert [(one["name"], one["revenue"]) for one in body["top"]] == [("Home Two", 1500), ("Home One", 2000)][::-1]
    assert body["top"][0]["trips"] == 1 and body["top"][0]["hours"] == 8
    # His face comes with him: the hiring photo's id, which is all the browser needs (eee_faces.js).
    assert all("photo" in one for one in body["top"])


def test_a_run_to_the_workshop_is_the_drivers_revenue_and_never_the_companys(client):
    """The user, 24 Dec 2026, on the client "Maintenance": "it doesnt generate any revenue for us but we show it as a part
    of driver revenue so that he wont lose the revenue based incentive"."""
    _trips()
    headers = _user(client, "upkeep@home.test.com", None, role=UserRole.ADMIN)
    before = client.get(f"{PERIOD_API}?period=yesterday", headers=headers).json()
    day = ist_today() - timedelta(days=1)
    with SessionLocal() as db:
        db.add(_trip("Maintenance", day, 700, driver="EEED/VK/7001", name="Home One", hours="4", kms="15"))
        db.commit()
        credited = fare_by_driver(db, day, day)["EEEDVK7001"]["fare"]      # what the salary sheet and its incentives read
    after = client.get(f"{PERIOD_API}?period=yesterday", headers=headers).json()
    for key in ("revenue", "corp", "trips", "corp_trips", "closed", "kms", "clients", "days", "hours", "cabs_ran"):
        assert after[key] == before[key], key
    mine = {one["name"]: one["revenue"] for one in after["top"]}
    assert mine["Home One"] == {one["name"]: one["revenue"] for one in before["top"]}["Home One"] + 700 == credited


def test_a_user_who_may_not_see_the_trips_gets_no_period_at_all(client):
    """Every figure a chip moves is a figure of MIS Trips, so the chips are not drawn for anyone else."""
    headers = _user(client, "nomis@home.test.com", {"accounts.khata": "s"})
    assert client.get(f"{PERIOD_API}?period=month", headers=headers).json() == {}
    assert "period" not in client.get(API, headers=headers).json()


def test_an_unknown_period_is_refused(client):
    headers = _user(client, "bad@home.test.com", None, role=UserRole.ADMIN)
    assert client.get(f"{PERIOD_API}?period=forever", headers=headers).status_code == 400


def test_the_whole_reply_stays_small(client):
    """It is read on every sign-in, so it must not grow into a page of its own. UI-6's cap was 400 bytes of
    pure scalars; the Control room added today's clients, and 22 Dec 2026 the opening period chip (a bar a
    day, up to 31, and three names). Anything approaching this cap is a list that belongs on a page."""
    _fill()
    _trips()
    raw = client.get(API, headers=_user(client, "small@home.test.com", None, role=UserRole.ADMIN)).content
    assert len(raw) < 4000, len(raw)


def test_a_chip_of_its_own_is_no_bigger(client):
    """A chip press is one small request, kept in the browser for the visit, so pressing back and forth
    costs nothing. It must never grow into a page either."""
    _trips()
    raw = client.get(f"{PERIOD_API}?period=month",
                     headers=_user(client, "chip@home.test.com", None, role=UserRole.ADMIN)).content
    assert len(raw) < 2000, len(raw)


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
        monkeypatch.setattr(home.VEHICLES, "count", lambda db: 1 / 0)
        body = home.summary(db, {key: "s" for key in ("masters.vehicles", "accounts.khata")})
    assert "masters" not in body                                # the figure is left out ...
    assert body["accounts"] == {"balance": 48000, "asked": 0}               # ... and everything else is still there


def test_the_master_counts_are_counted_in_the_database(client):
    """A count of the master's rows, never a read of them: the home wants a number. A master nobody has saved
    counts 0 rather than failing."""
    from app.services.eee_taxi_drivers import DRIVERS as DRIVER_MASTER
    from app.services.eee_taxi_vehicles import VEHICLES
    with SessionLocal() as db:
        assert home._masters(db, {"masters.vehicles": "s", "masters.drivers": "s"}) == {"cabs": len(CABS), "drivers": len(DRIVERS)}
        assert home._masters(db, {"masters.drivers": "s"}) == {"drivers": len(DRIVERS)}     # no right, no count
        clear_vehicles(db)
        db.commit()
        assert VEHICLES.count(db) == 0 and DRIVER_MASTER.count(db) == len(DRIVERS)
    code = inspect.getsource(home._masters)
    assert "count(db)" in code and "get_vehicle_rows" not in code and "get_driver_rows" not in code
