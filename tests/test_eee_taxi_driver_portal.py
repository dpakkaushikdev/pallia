"""A driver's own login and pages (the user, 15 Dec 2026): an admin makes the login and can read the password; the
driver sees his own rows only and nothing else of the business; he is told of a debit, a cash collection, kit and
a salary slip; the salary shows for submitted months only."""
import io
import json
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.database import SessionLocal, init_db
from app.main import app
from app.models import EeeTaxiCashCollection, EeeTaxiDriverEntry, EeeTaxiNotification, EeeTaxiSalaryMonth, User, UserRole
from app.services import eee_user_groups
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
        for model in (EeeTaxiNotification, EeeTaxiSalaryMonth):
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
        for model in (EeeTaxiNotification, EeeTaxiSalaryMonth):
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
                                  sheet={"rows": [{"truein_id": "EEED/VK/9821", "name": "Portal Driver", "days_present": 26, "attendance_pay": 20000,
                                                   "total": 23000, "debit": 150, "net_pay": 22850}], "totals": {}}))
        db.add(EeeTaxiSalaryMonth(month="2026-10", status="reopened", net_pay=0, submitted_by="hr@test.com", submitted_at=datetime.utcnow(),
                                  sheet={"rows": [{"truein_id": "EEED/VK/9821", "net_pay": 1}], "totals": {}}))
        db.commit()
        months = client.get(f"{ME}/salary", headers=driver).json()["months"]
        assert [m["month"] for m in months] == ["2026-11"] and months[0]["net_pay"] == 22850 and months[0]["month_text"] == "November 2026"
        slip = client.get(f"{ME}/salary/2026-11", headers=driver).json()
        assert {l["label"]: l["value"] for l in slip["lines"]}["Net pay"] == 22850 and "Debit" in {l["label"] for l in slip["lines"]}
        assert client.get(f"{ME}/salary/2026-10", headers=driver).status_code == 404
        assert client.get(f"{ME}/assets", headers=driver).json()["rows"] == []
        assert client.get(f"{ME}/cash-pending", headers=driver).json()["total"] == 0

        # The driver changes his password: the admin still reads the current one; a switched-off login cannot sign in.
        assert client.post("/api/auth/me/password", json={"current_password": "Driver@9821", "new_password": "DriverNew123"}, headers=driver).status_code == 204
        assert client.get(f"{DRIVERS}/p1/login", headers=admin).json()["password"] == "DriverNew123"
        client.put(f"{DRIVERS}/p1/login", json={"email": "portal9821@example.com", "password": "DriverNew123", "is_active": False}, headers=admin)
        assert client.post("/api/auth/login", json={"email": "portal9821@example.com", "password": "DriverNew123"}).status_code == 401
