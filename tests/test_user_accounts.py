"""User accounts: an admin adds a user, and that user can sign in with the password the admin saved."""
import pytest
from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.main import app
from app.models import User, UserRole
from app.services.auth import get_password_hash

ADMIN = "accounts-admin@test.com"
NEW_USER = {"email": "new.user@test.com", "full_name": "New User", "password": "Welcome@123", "role": "user",
            "business": "eee_taxi", "permissions": ["eee_taxi"]}


def _remove_users():
    with SessionLocal() as db:
        db.query(User).filter(User.email.in_([ADMIN, NEW_USER["email"]])).delete(synchronize_session=False)
        db.commit()


@pytest.fixture()
def client():
    with TestClient(app) as c:
        _remove_users()
        yield c
        _remove_users()


@pytest.fixture()
def admin(client):
    with SessionLocal() as db:
        db.add(User(email=ADMIN, hashed_password=get_password_hash("Password123"), role=UserRole.ADMIN, is_active=True))
        db.commit()
    token = client.post("/api/auth/login", json={"email": ADMIN, "password": "Password123"}).json()["access_token"]
    return {"Authorization": "Bearer " + token}


def _login(client, password, email=NEW_USER["email"]):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def test_a_user_the_admin_adds_can_sign_in(client, admin):
    created = client.post("/api/auth/register", json=NEW_USER, headers=admin)

    assert created.status_code == 201, created.text
    assert _login(client, "Welcome@123").status_code == 200
    assert _login(client, "Welcome@123", email="  New.User@Test.com ").status_code == 200   # typed with capitals
    assert _login(client, "welcome@123").status_code == 401                                  # the password is exact


def test_editing_a_user_keeps_the_password_unless_a_new_one_is_given(client, admin):
    user_id = client.post("/api/auth/register", json=NEW_USER, headers=admin).json()["id"]
    edit = {"full_name": "Renamed", "permissions": ["eee_taxi"], "business": "eee_taxi"}

    kept = client.patch(f"/api/auth/users/{user_id}", json=edit, headers=admin)
    assert kept.status_code == 200, kept.text
    assert _login(client, "Welcome@123").status_code == 200

    changed = client.patch(f"/api/auth/users/{user_id}", json={**edit, "password": "Changed@456"}, headers=admin)
    assert changed.status_code == 200, changed.text
    assert _login(client, "Changed@456").status_code == 200
    assert _login(client, "Welcome@123").status_code == 401


def test_a_password_of_numbers_only_works(client, admin):
    created = client.post("/api/auth/register", json={**NEW_USER, "password": "9000000001"}, headers=admin)

    assert created.status_code == 201, created.text
    assert _login(client, "9000000001").status_code == 200


@pytest.mark.parametrize("password", ["Welcome@123 ", " Welcome@123", "Welcome@123\t", "   ", "90000 00001"])
def test_a_password_with_a_space_in_it_is_refused(client, admin, password):
    """A mobile number typed as '90000 00001', or a password copied with a space nobody sees, locks the user out:
    behind the dots nobody can tell whether the space was typed again at sign-in."""
    refused = client.post("/api/auth/register", json={**NEW_USER, "password": password}, headers=admin)

    assert refused.status_code == 400, refused.text
    assert "space" in refused.json()["detail"]

    user_id = client.post("/api/auth/register", json=NEW_USER, headers=admin).json()["id"]
    refused = client.patch(f"/api/auth/users/{user_id}", json={"password": password}, headers=admin)

    assert refused.status_code == 400, refused.text
    assert _login(client, "Welcome@123").status_code == 200   # the old password still works


def test_eight_wrong_passwords_lock_the_account_for_fifteen_minutes(client, admin):
    from datetime import timedelta
    from app.utils.clock import utcnow
    with SessionLocal() as db:
        db.add(User(email=NEW_USER["email"], hashed_password=get_password_hash("Welcome@123"), role=UserRole.USER, is_active=True, permissions=["eee_taxi"]))
        db.commit()
    for _ in range(8):
        assert _login(client, "wrong").status_code == 401          # the eighth locks
    locked = _login(client, "Welcome@123")
    assert locked.status_code == 429 and "Try again in 15 minutes" in locked.json()["detail"] and locked.headers["retry-after"] == "900"
    with SessionLocal() as db:                                     # the lock passes
        user = db.query(User).filter(User.email == NEW_USER["email"]).one()
        assert user.locked_until is not None and user.failed_logins == 0
        user.locked_until = utcnow() - timedelta(minutes=1)
        db.commit()
    assert _login(client, "wrong").status_code == 401              # a miss after the lock counts afresh
    assert _login(client, "Welcome@123").status_code == 200
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == NEW_USER["email"]).one()
        assert (user.failed_logins, user.locked_until) == (0, None)
    assert _login(client, "nobody", email="nobody@test.com").status_code == 401   # an unknown e-mail is never told apart


def test_a_signed_in_user_renews_the_token_and_a_driver_keeps_his_for_a_month(client, admin):
    """24 Dec 2026: an 8-hour token signed a dispatcher out in the middle of a filter; the page now renews it while
    in use. A driver's phone keeps its token for DRIVER_TOKEN_DAYS, as a phone app does."""
    from jose import jwt
    from app.config import settings
    assert client.post("/api/auth/refresh").status_code == 401                  # nobody signed in: nothing to renew
    fresh = client.post("/api/auth/refresh", headers=admin)
    assert fresh.status_code == 200 and fresh.json()["access_token"]
    renewed = {"Authorization": "Bearer " + fresh.json()["access_token"]}
    assert client.get("/api/auth/me", headers=renewed).json()["email"] == ADMIN
    hours = (jwt.decode(fresh.json()["access_token"], settings.auth_jwt_secret, algorithms=["HS256"])["exp"]
             - jwt.decode(admin["Authorization"][7:], settings.auth_jwt_secret, algorithms=["HS256"])["exp"]) / 3600
    assert 0 <= hours < 1                                                        # a full 8 hours again, counted from now
    with SessionLocal() as db:
        db.query(User).filter(User.email == "driver-token@test.com").delete()
        db.add(User(email="driver-token@test.com", hashed_password=get_password_hash("Password123"), role=UserRole.USER, is_active=True,
                    permissions=["eee_taxi"], driver_id="EEED/VK/7777"))
        db.commit()
    try:
        token = client.post("/api/auth/login", json={"email": "driver-token@test.com", "password": "Password123"}).json()["access_token"]
        claims = jwt.decode(token, settings.auth_jwt_secret, algorithms=["HS256"])
        import time
        assert claims["exp"] - time.time() > settings.driver_token_days * 86400 - 3600
    finally:
        with SessionLocal() as db:
            db.query(User).filter(User.email == "driver-token@test.com").delete()
            db.commit()
