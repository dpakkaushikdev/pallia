"""Driver logins for every Active driver at once (the user, 15 Dec 2026), with the password rule: the first three
letters of the name in capitals, @, the date of birth as ddmmyy."""
import pytest
from fastapi.testclient import TestClient

from app.database import SessionLocal, init_db
from app.main import app
from app.models import User, UserRole
from app.services import eee_user_groups
from app.services.auth import get_password_hash
from app.services.eee_taxi_driver_logins import rule_password
from app.services.eee_taxi_drivers import DriverRow, save_driver_rows

DRIVERS = "/api/eee-taxi/drivers"
ROWS = [
    DriverRow(driver_id="b1", name="Aman Mishra", truein_id="EEED/VK/9831", mobile="9000009831", status="Active", department="ETS",
              email="Aman9831@example.com", date_of_birth="09/01/1998"),
    DriverRow(driver_id="b2", name="Shama -", truein_id="EEED/VK/9832", mobile="9000009832", status="Active", department="ETS",
              email="shama9832@example.com", date_of_birth="21/03/2000"),
    DriverRow(driver_id="b3", name="No Mail", truein_id="EEED/VK/9833", mobile="9000009833", status="Active", department="ETS",
              date_of_birth="01/02/1990"),
    DriverRow(driver_id="b4", name="No Birthday", truein_id="EEED/VK/9834", mobile="9000009834", status="Active", department="ETS",
              email="nobirthday@example.com"),
    DriverRow(driver_id="b5", name="Taken Mail", truein_id="EEED/VK/9835", mobile="9000009835", status="Active", department="ETS",
              email="logins-admin@test.com", date_of_birth="05/05/1995"),
    DriverRow(driver_id="b6", name="Gone Driver", truein_id="EEED/VK/9836", mobile="9000009836", status="Deactive", department="ETS",
              email="gone9836@example.com", date_of_birth="05/05/1995"),
]


@pytest.fixture()
def db():
    init_db()
    with SessionLocal() as session:
        session.query(User).filter(User.driver_id.isnot(None)).delete(synchronize_session=False)
        save_driver_rows(session, ROWS, "test")
        eee_user_groups.seed(session)
        if session.query(User).filter(User.email == "logins-admin@test.com").first() is None:
            session.add(User(email="logins-admin@test.com", hashed_password=get_password_hash("Password123"), role=UserRole.ADMIN, is_active=True))
        session.commit()
        yield session
        session.rollback()
        session.query(User).filter(User.driver_id.isnot(None)).delete(synchronize_session=False)
        session.commit()


def _login(client, email, password):
    reply = client.post("/api/auth/login", json={"email": email, "password": password})
    assert reply.status_code == 200, reply.text
    return {"Authorization": f"Bearer {reply.json()['access_token']}"}


def test_the_password_rule():
    assert rule_password("Aman Mishra", "09/01/1998") == "AMA@090198"
    assert rule_password("Shama -", "21/03/2000") == "SHA@210300"
    assert rule_password("mukesh kumar", "2026-12-05") == "MUK@051226"
    assert rule_password("Al", "09/01/1998") is None       # fewer than three letters
    assert rule_password("Aman Mishra", "") is None         # no date of birth
    assert rule_password("Aman Mishra", "1998") is None


def test_logins_for_every_active_driver_at_once(db):
    with TestClient(app) as client:
        admin = _login(client, "logins-admin@test.com", "Password123")
        assert client.get(f"{DRIVERS}/logins/plan").status_code == 401

        # The plan: who gets a login and with what; who is skipped and why; the Deactive driver is not in it.
        plan = client.get(f"{DRIVERS}/logins/plan", headers=admin).json()
        assert plan["existing"] == 0
        assert [(d["truein_id"], d["email"], d["password"]) for d in plan["make"]] == [
            ("EEED/VK/9831", "aman9831@example.com", "AMA@090198"), ("EEED/VK/9832", "shama9832@example.com", "SHA@210300")]
        assert {d["truein_id"]: d["reason"] for d in plan["skipped"]} == {
            "EEED/VK/9833": "No e-mail in Truein", "EEED/VK/9834": "No date of birth in Truein",
            "EEED/VK/9835": "The e-mail is already another account's"}
        # The single login's reading offers the rule's password too.
        assert client.get(f"{DRIVERS}/b1/login", headers=admin).json()["suggested"] == "AMA@090198"

        made = client.post(f"{DRIVERS}/logins", headers=admin).json()
        assert [d["truein_id"] for d in made["made"]] == ["EEED/VK/9831", "EEED/VK/9832"] and made["existing"] == 0
        assert len(made["skipped"]) == 3

        # The driver signs in with the rule's password; the admin reads it on the Users page; a second run makes none.
        _login(client, "aman9831@example.com", "AMA@090198")
        users = {u["email"]: u for u in client.get("/api/auth/users", headers=admin).json()}
        assert users["aman9831@example.com"]["driver_id"] == "EEED/VK/9831"
        assert users["aman9831@example.com"]["driver_password"] == "AMA@090198"
        assert users["aman9831@example.com"]["group_name"] == "Driver" and users["aman9831@example.com"]["full_name"] == "Aman Mishra"
        again = client.post(f"{DRIVERS}/logins", headers=admin).json()
        assert again["made"] == [] and again["existing"] == 2

        # The admin changes a driver's password from the Users page and still reads it.
        user_id = users["shama9832@example.com"]["id"]
        changed = client.patch(f"/api/auth/users/{user_id}", json={"password": "Shama@2026"}, headers=admin)
        assert changed.status_code == 200 and changed.json()["driver_password"] == "Shama@2026"
        _login(client, "shama9832@example.com", "Shama@2026")


def test_one_person_has_one_kind_of_login(db):
    """24 Dec 2026: a driver's login given the Dispatcher user type looped the home and took the app down. A
    driver's login is of the Driver type alone with no page rights; the Driver type goes to no office account.
    Office work is an account of its own, with another e-mail."""
    with TestClient(app) as client:
        admin = _login(client, "logins-admin@test.com", "Password123")
        client.post(f"{DRIVERS}/logins", headers=admin)
        users = {u["email"]: u for u in client.get("/api/auth/users", headers=admin).json()}
        aman = users["aman9831@example.com"]
        groups = {g["name"]: g for g in client.get("/api/auth/groups", headers=admin).json()}
        dispatcher, driver = groups["Dispatcher"]["id"], groups["Driver"]["id"]

        # The driver's login cannot be made a dispatcher, nor given a page tick beyond his type.
        refused = client.patch(f"/api/auth/users/{aman['id']}", headers=admin, json={"group_id": dispatcher})
        assert refused.status_code == 400 and "driver's login" in refused.json()["detail"]
        refused = client.patch(f"/api/auth/users/{aman['id']}", headers=admin, json={"group_id": driver, "rights": {"mis.trips": "s"}})
        assert refused.status_code == 400
        # Its own type again, with nothing beyond it, is fine (the Edit form always sends the type back).
        assert client.patch(f"/api/auth/users/{aman['id']}", headers=admin, json={"group_id": driver, "rights": {}}).status_code == 200
        # Nor is it made an Admin, nor given the older module ticks: both went round the rule until 31 Dec 2026.
        for body in ({"role": "admin"}, {"permissions": ["eee_taxi", "eee_hr"]}):
            refused = client.patch(f"/api/auth/users/{aman['id']}", headers=admin, json=body)
            assert refused.status_code == 400 and "driver's login" in refused.json()["detail"]
        # The Driver type keeps its name and has no page, or the logins of its drivers would stop being drivers'.
        kept = {"name": "Driver", "note": "", "rights": {}}
        assert client.put(f"/api/auth/groups/{driver}", headers=admin, json={**kept, "name": "Chauffeur"}).status_code == 400
        assert client.put(f"/api/auth/groups/{driver}", headers=admin, json={**kept, "rights": {"mis.trips": "s"}}).status_code == 400
        assert client.put(f"/api/auth/groups/{driver}", headers=admin, json={**kept, "note": "Their own app"}).status_code == 200
        # An office account cannot be given the Driver type, on making it or afterwards.
        made = client.post("/api/auth/register", headers=admin, json={
            "email": "office-not-driver@test.com", "password": "Password123", "group_id": driver})
        assert made.status_code == 400 and "Driver type is only for a driver's own login" in made.json()["detail"]
        office = client.post("/api/auth/register", headers=admin, json={
            "email": "office-not-driver@test.com", "password": "Password123", "group_id": dispatcher}).json()
        assert client.patch(f"/api/auth/users/{office['id']}", headers=admin, json={"group_id": driver}).status_code == 400
        with SessionLocal() as session:
            session.query(User).filter(User.email == "office-not-driver@test.com").delete()
            session.commit()
