"""A driver's own login and pages (the user, 15 Dec 2026): an admin makes the login and can read the password; the
driver sees his own rows only and nothing else of the business; he is told of a debit, a cash collection, kit and
a salary slip; the salary shows for submitted months only."""
import calendar
import io
import json
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.database import SessionLocal, init_db
from app.main import app
from app.models import EeeTaxiCashCollection, EeeTaxiDriverEntry, EeeTaxiDriverLocation, EeeTaxiNotification, EeeTaxiSalaryMonth, User, UserRole
from app.services import eee_user_groups, truein
from app.services.auth import get_password_hash
from app.services.eee_taxi_drivers import DriverRow, save_driver_rows
from app.services.eee_taxi_mis_query import ist_today

DRIVER = DriverRow(driver_id="p1", name="Portal Driver", truein_id="EEED/VK/9821", mobile="9000009821", status="Active", department="ETS",
                   email="portal9821@example.com")
OTHER = DriverRow(driver_id="p2", name="Other Driver", truein_id="EEED/VK/9822", mobile="9000009822", status="Active", department="ETS")
DRIVERS, ME = "/api/eee-taxi/drivers", "/api/eee-taxi/me"


def _png() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (30, 30), (10, 120, 60)).save(out, format="PNG")
    return out.getvalue()


@pytest.fixture()
def db():
    init_db()
    with SessionLocal() as session:
        for model in (EeeTaxiNotification, EeeTaxiSalaryMonth, EeeTaxiDriverLocation):
            session.query(model).delete()
        session.query(EeeTaxiDriverEntry).filter(EeeTaxiDriverEntry.driver_id.in_(["EEED/VK/9821", "EEED/VK/9822"])).delete(synchronize_session=False)
        session.query(EeeTaxiCashCollection).filter(EeeTaxiCashCollection.driver_id.in_(["EEED/VK/9821", "EEED/VK/9822"])).delete(synchronize_session=False)
        session.query(User).filter(User.driver_id.isnot(None)).delete(synchronize_session=False)
        save_driver_rows(session, [DRIVER, OTHER], "test")
        eee_user_groups.seed(session)
        if session.query(User).filter(User.email == "portal-admin@test.com").first() is None:
            session.add(User(email="portal-admin@test.com", hashed_password=get_password_hash("Password123"), role=UserRole.ADMIN, is_active=True))
        session.commit()
        yield session
        session.rollback()
        for model in (EeeTaxiNotification, EeeTaxiSalaryMonth, EeeTaxiDriverLocation):
            session.query(model).delete()
        session.query(User).filter(User.driver_id.isnot(None)).delete(synchronize_session=False)
        session.commit()


def _login(client, email, password):
    reply = client.post("/api/auth/login", json={"email": email, "password": password})
    assert reply.status_code == 200, reply.text
    return {"Authorization": f"Bearer {reply.json()['access_token']}"}


def test_the_driver_login_his_pages_and_his_notifications(db):
    with TestClient(app) as client:
        admin = _login(client, "portal-admin@test.com", "Password123")

        # The admin makes the login; the password is readable; the e-mail must be free.
        no_login = client.get(f"{DRIVERS}/p1/login", headers=admin).json()
        assert no_login == {**no_login, "exists": False, "email": "portal9821@example.com", "password": ""}
        made = client.put(f"{DRIVERS}/p1/login", json={"email": "Portal9821@example.com", "password": "Driver@9821"}, headers=admin)
        assert made.status_code == 200, made.text
        assert made.json()["exists"] and made.json()["password"] == "Driver@9821" and made.json()["email"] == "portal9821@example.com"
        taken = client.put(f"{DRIVERS}/p2/login", json={"email": "portal9821@example.com", "password": "Other@9822"}, headers=admin)
        assert taken.status_code == 400 and "another account" in taken.json()["detail"]
        assert client.get(f"{DRIVERS}/p1/login").status_code == 401

        # The driver signs in: his own pages open, the business's pages do not.
        driver = _login(client, "portal9821@example.com", "Driver@9821")
        me = client.get("/api/auth/me", headers=driver).json()
        assert me["driver_id"] == "EEED/VK/9821" and me["group_name"] == "Driver" and not any(me["rights"].values())
        assert client.get(DRIVERS, headers=driver).status_code == 403
        assert client.get("/api/eee-taxi/driver-entries", headers=driver).status_code == 403
        home = client.get(f"{ME}/home", headers=driver).json()
        assert home["driver"]["name"] == "Portal Driver" and home["unseen"] == 0 and home["notifications"] == []
        assert client.get(f"{ME}/home", headers=admin).status_code == 403   # not a driver's login

        # A debit entered by the office: the driver is told, sees it with its document, and only his own.
        line = next(t for t in client.get("/api/eee-taxi/driver-entries", headers=admin).json()["lookups"]["types"] if t.get("active", True) and not t.get("section"))
        for who in ("EEED/VK/9821", "EEED/VK/9822"):
            data = {"entry_date": ist_today().isoformat(), "branch": "Vasant Kunj", "driver_id": who, "reason_code": line["code"], "amount": 150, "remarks": "Late"}
            made = client.post("/api/eee-taxi/driver-entries", data={"data": json.dumps(data)}, files={"evidence": ("proof.png", _png(), "image/png")}, headers=admin)
            assert made.status_code == 201, made.text
        mine = client.get(f"{ME}/entries", headers=driver).json()
        assert len(mine["rows"]) == 1 and mine["rows"][0]["driver_id"] == "EEED/VK/9821" and mine["rows"][0]["evidence"]
        assert client.get(f"{ME}/entries/{mine['rows'][0]['id']}/evidence", headers=driver).status_code == 200
        other_entry = next(r for r in client.get("/api/eee-taxi/driver-entries", headers=admin).json()["rows"] if r["driver_id"] == "EEED/VK/9822")
        assert client.get(f"{ME}/entries/{other_entry['id']}/evidence", headers=driver).status_code == 404
        home = client.get(f"{ME}/home", headers=driver).json()
        assert home["unseen"] == 1 and home["notifications"][0]["kind"] in ("debit", "credit") and home["notifications"][0]["title"].startswith(("Debit of Rs", "Credit of Rs"))
        assert client.post(f"{ME}/notifications/seen", headers=driver).json() == {"seen": 1}
        assert client.get(f"{ME}/home", headers=driver).json()["unseen"] == 0

        # A cash collection recorded for him: told, and listed under his collections.
        cash = {"collected_date": ist_today().isoformat(), "branch": "Vasant Kunj", "driver_id": "EEED/VK/9821", "client": "Uber", "cash": 500}
        assert client.post("/api/eee-taxi/cash-collections", data={"data": json.dumps(cash)}, headers=admin).status_code == 201
        collections = client.get(f"{ME}/cash-collections", headers=driver).json()
        assert collections["totals"] == {"cash": 500, "online": 0, "rows": 1}
        assert client.get(f"{ME}/home", headers=driver).json()["notifications"][0]["kind"] == "cash_collection"

        # The salary: submitted months only.
        db.add(EeeTaxiSalaryMonth(month="2026-11", status="submitted", net_pay=20000, submitted_by="hr@test.com", submitted_at=datetime.utcnow(),
                                  proof_name="paid.pdf", proof_type="application/pdf",
                                  sheet={"rows": [{"truein_id": "EEED/VK/9821", "name": "Portal Driver", "present_days": 26, "attendance_pay": 20000,
                                                   "total": 23000, "debit": 150, "net_pay": 22850}], "totals": {}}))
        db.add(EeeTaxiSalaryMonth(month="2026-10", status="reopened", net_pay=0, submitted_by="hr@test.com", submitted_at=datetime.utcnow(),
                                  sheet={"rows": [{"truein_id": "EEED/VK/9821", "net_pay": 1}], "totals": {}}))
        db.commit()
        months = client.get(f"{ME}/salary", headers=driver).json()["months"]
        assert [m["month"] for m in months] == ["2026-11"] and months[0]["net_pay"] == 22850 and months[0]["month_text"] == "November 2026"
        slip = client.get(f"{ME}/salary/2026-11", headers=driver).json()
        assert {l["label"]: l["value"] for l in slip["lines"]}["Net pay"] == 22850 and "Debit" in {l["label"] for l in slip["lines"]}
        assert client.get(f"{ME}/salary/2026-10", headers=driver).status_code == 404

        # And the slip as the company's own PDF (22 Dec 2026), built when he asks for it and named for him.
        pdf = client.get(f"{ME}/salary/2026-11/slip", headers=driver)
        assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
        assert pdf.content.startswith(b"%PDF") and "Portal%20Driver" in pdf.headers["content-disposition"]
        assert client.get(f"{ME}/salary/2026-10/slip", headers=driver).status_code == 404
        assert client.get(f"{ME}/salary/2026-11/slip").status_code == 401
        assert client.get(f"{ME}/assets", headers=driver).json()["rows"] == []
        assert client.get(f"{ME}/cash-pending", headers=driver).json()["total"] == 0

        # Cash pending is not a debit (the user, 28 Dec 2026): each amount stands on one card and one page alone.
        for reason, amount, settled in (("Uber Cash Pending", 1419, None), ("MMT Cash Pending", 600, "recover")):
            db.add(EeeTaxiDriverEntry(entry_at=datetime.utcnow(), branch="", driver_id="EEED/VK/9821", driver_name="Portal Driver", amount_type="Debit", sub_type="Not Fixed",
                                      reason=reason, amount=amount, section="cash", debit_month=ist_today().isoformat()[:7], settled_as=settled, source="mis", created_by="t"))
        db.commit()
        money, debit = client.get(f"{ME}/home", headers=driver).json()["money"], mine["rows"][0]["amount"]
        assert (money["cash_pending"], money["cash_recoverable"], money["open_debit"], money["recoverable"]) == (1419, 600, debit, 0)
        body, cash = client.get(f"{ME}/entries", headers=driver).json(), client.get(f"{ME}/cash-pending", headers=driver).json()
        assert [row["amount"] for row in body["rows"]] == [debit] and body["totals"]["open_debit"] == debit
        assert sorted(row["amount"] for row in cash["rows"]) == [600, 1419] and (cash["total"], cash["recoverable"]) == (1419, 600)

        # The driver changes his password: the admin still reads the current one; a switched-off login cannot sign in.
        assert client.post("/api/auth/me/password", json={"current_password": "Driver@9821", "new_password": "DriverNew123"}, headers=driver).status_code == 204
        assert client.get(f"{DRIVERS}/p1/login", headers=admin).json()["password"] == "DriverNew123"
        client.put(f"{DRIVERS}/p1/login", json={"email": "portal9821@example.com", "password": "DriverNew123", "is_active": False}, headers=admin)
        assert client.post("/api/auth/login", json={"email": "portal9821@example.com", "password": "DriverNew123"}).status_code == 401


def test_the_driver_home_has_his_day_his_attendance_and_his_location(db, monkeypatch):
    """The home dashboard (the user, 15 Dec 2026): today's punch, the money position, this month and last month
    from Truein with a cell a day and no pay figure, and the phone's location, which the office reads."""
    with TestClient(app) as client:
        admin = _login(client, "portal-admin@test.com", "Password123")
        client.put(f"{DRIVERS}/p1/login", json={"email": "portal9821@example.com", "password": "Driver@9821"}, headers=admin)
        driver = _login(client, "portal9821@example.com", "Driver@9821")
        home = client.get(f"{ME}/home", headers=driver).json()
        assert home["today"]["in"] == "" and home["money"] == {"cash_pending": 0, "cash_recoverable": 0, "open_debit": 0, "open_credit": 0, "recoverable": 0}
        assert home["last_slip"] is None and home["kit_pieces"] == 0 and home["location"] is None

        # Truein not connected (the tests blank its keys): the home still answers, and attendance says why.
        body = client.get(f"{ME}/attendance", headers=driver).json()
        assert body["available"] is False and body["months"] == [] and "Truein" in body["reason"]

        # Truein answering: this month so far and last month, on his own row only.
        today = ist_today()
        this_start = today.replace(day=1)
        last_end = this_start - timedelta(days=1)
        last_start = last_end.replace(day=1)

        def summary(start, end):
            present = 10 if start == this_start else 24
            return [{"emp_id": OTHER.truein_id, "name": OTHER.name, "present_days": 3, "absent_days": 0, "worked_hours": "36:00", "category": "12 hours", "department": "ETS"},
                    {"emp_id": DRIVER.truein_id, "name": DRIVER.name, "present_days": present, "absent_days": 2, "worked_hours": f"{present * 12 + 2}:30", "category": "12 hours", "department": "ETS"}]

        punches = [{"empId": DRIVER.truein_id, "punchTime": f"{this_start} 08:00:00", "status": "In"},
                   {"empId": DRIVER.truein_id, "punchTime": f"{this_start} 20:00:00", "status": "Out"},
                   {"empId": DRIVER.truein_id, "punchTime": f"{last_start} 08:30:00", "status": "In"}]   # never clocked out
        monkeypatch.setattr(truein, "has_timesheet_keys", lambda: True)
        monkeypatch.setattr(truein, "fetch_shifts", lambda: [])
        monkeypatch.setattr(truein, "fetch_timesheet_summary", summary)
        monkeypatch.setattr(truein, "fetch_punch_log", lambda start, end: punches)
        body = client.get(f"{ME}/attendance", headers=driver).json()
        assert body["available"] is True
        this_month, last_month = body["months"]
        assert this_month["month"] == this_start.isoformat()[:7] and this_month["present"] == 10 and this_month["absent"] == 2
        assert this_month["days_to_work"] == calendar.monthrange(today.year, today.month)[1] - 4 and this_month["shift_hours"] == 12
        assert this_month["hours_worked"] == 122.5 and this_month["days_so_far"] == today.day and this_month["full"] is False
        assert len(this_month["days"]) == calendar.monthrange(today.year, today.month)[1]
        assert this_month["days"][0] == {"date": this_start.isoformat(), "in": "08:00", "out": "20:00", "state": "paired"}
        assert this_month["days"][-1]["state"] == ("future" if today.day < len(this_month["days"]) else "today")
        assert last_month["present"] == 24 and last_month["full"] is True and last_month["missed"] == [{"date": last_start.isoformat(), "in_time": "08:30"}]
        assert last_month["days"][0]["state"] == "missed" and this_month["missed"] == []
        for month in body["months"]:   # attendance only: the running salary is never sent to the driver
            assert not {"net_pay", "attendance_pay", "total", "hour_rate", "ot_pay"} & set(month)

        # His phone's position: kept, read back on the home, and shown to the office on the driver master.
        sent = client.post(f"{ME}/location", json={"lat": 28.5245, "lng": 77.1855, "accuracy_m": 20.4}, headers=driver)
        assert sent.status_code == 200 and sent.json()["location"]["accuracy_m"] == 20
        assert client.post(f"{ME}/location", json={"lat": 95, "lng": 77}, headers=driver).status_code == 422
        assert client.post(f"{ME}/location", json={"lat": 0, "lng": 0}, headers=driver).status_code == 422
        home = client.get(f"{ME}/home", headers=driver).json()
        assert home["location"]["lat"] == 28.5245 and home["location"]["map_url"].endswith("28.5245,77.1855")
        spots = client.get(DRIVERS, headers=admin).json()["locations"]
        assert spots[DRIVER.truein_id]["lng"] == 77.1855 and OTHER.truein_id not in spots
        assert client.post(f"{ME}/location", json={"lat": 1, "lng": 1}, headers=admin).status_code == 403   # not a driver's login


def test_the_driver_home_has_his_trips_his_revenue_his_licence_and_his_incentives(db, monkeypatch):
    """The user, 20 Dec 2026 ("driver dashboard changes, yes go"): the home answers what he is driving today
    and how his month is going. Never a rupee of the running salary: the incentives come as the sheet's words."""

    from app.models import EeeTaxiMisTrip

    today = ist_today()
    rows = [EeeTaxiMisTrip(id="portal-trip-1", company_name="PWC", trip_date=today, source="manual", created_by="test",
                           data={"driver_id": "eeed-vk-9821", "trip_fare": "1500", "pickup_time": "09:30", "guest_name": "A Guest",
                                 "pickup_zone": "Gurgaon", "drop_zone": "Airport", "cab_no": "DL52GD3001", "drop_time": ""}),
            EeeTaxiMisTrip(id="portal-trip-2", company_name="Uber", trip_date=today, source="manual", created_by="test",
                           data={"driver_id": DRIVER.truein_id, "trip_fare": "820.50", "no_of_trips": "6", "driver_hours": "5"}),
            EeeTaxiMisTrip(id="portal-trip-3", company_name="EY", trip_date=today.replace(day=1), source="manual", created_by="test",
                           data={"driver_id": DRIVER.truein_id, "trip_fare": "900"}),
            EeeTaxiMisTrip(id="portal-trip-4", company_name="EY", trip_date=today, source="manual", created_by="test",
                           data={"driver_id": OTHER.truein_id, "trip_fare": "5000"})]        # another driver's
    db.query(EeeTaxiMisTrip).filter(EeeTaxiMisTrip.id.like("portal-trip-%")).delete(synchronize_session=False)
    db.add_all(rows)
    licence = {**DRIVER.model_dump(), "dl_number": "DL-0420110012345", "dl_expiry": (today.replace(year=today.year + 1)).strftime("%d/%m/%Y")}
    save_driver_rows(db, [DriverRow(**licence), OTHER], "test")
    db.commit()
    try:
        with TestClient(app) as client:
            admin = _login(client, "portal-admin@test.com", "Password123")
            client.put(f"{DRIVERS}/p1/login", json={"email": "portal9821@example.com", "password": "Driver@9821"}, headers=admin)
            driver = _login(client, "portal9821@example.com", "Driver@9821")
            home = client.get(f"{ME}/home", headers=driver).json()

            # His duties today, his own only, the typed id in any spelling, pick-up order.
            trips = home["trips_today"]
            assert [(t["company"], t["pickup_time"], t["closed"], t["platform"]) for t in trips] == [("PWC", "09:30", False, False), ("Uber", "", True, True)]
            assert (trips[0]["guest"], trips[0]["from"], trips[0]["to"], trips[0]["cab"]) == ("A Guest", "Gurgaon", "Airport", "DL52GD3001")
            # His revenue this month: corporate plus the Uber day, by the salary sheet's own reading; EY of the 1st is in, the other driver's is not.
            assert home["month"]["revenue"] == 3220.5 and home["month"]["trips"] == 8   # 1 PWC + 6 Uber rides + 1 EY
            assert (home["month"]["from"], home["month"]["to"]) == (today.replace(day=1).isoformat(), today.isoformat())
            assert home["driver"]["dl_number"] == "DL-0420110012345" and home["driver"]["dl_expiry"] == licence["dl_expiry"]

            # The incentives ride on the attendance month, as words only.
            summary = lambda start, end: [{"emp_id": DRIVER.truein_id, "name": DRIVER.name, "present_days": 10, "absent_days": 2,
                                           "worked_hours": "122:30", "category": "12 hours", "department": "ETS"}]
            monkeypatch.setattr(truein, "has_timesheet_keys", lambda: True)
            monkeypatch.setattr(truein, "fetch_shifts", lambda: [])
            monkeypatch.setattr(truein, "fetch_timesheet_summary", summary)
            monkeypatch.setattr(truein, "fetch_punch_log", lambda start, end: [])
            months = client.get(f"{ME}/attendance", headers=driver).json()["months"]
            words = months[0]["incentives"]
            assert set(words) == {"attendance", "quality", "senior", "top"}
            assert all(isinstance(word, str) for word in words.values())
            # Whatever the sheet says is what he sees: with 2 absent of 12 days gone it already reads Missed.
            assert words["attendance"] in {"Earned", "Not earned", "On track", "Missed", "Full month needed", "Not known"}
            for month in months:
                assert not {"incentive", "quality", "senior", "top", "net_pay"} & set(month)   # the amounts never leave
    finally:
        db.query(EeeTaxiMisTrip).filter(EeeTaxiMisTrip.id.like("portal-trip-%")).delete(synchronize_session=False)
        db.commit()
