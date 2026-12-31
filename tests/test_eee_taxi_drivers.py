"""Driver master: protected row edits, and the one-time Master.xlsx load."""

import pytest
from fastapi.testclient import TestClient

from tests.conftest import clear_drivers
from app.database import SessionLocal
from app.main import app
from app.models import EeeTaxiRateCard, User, UserRole
from app.services.auth import get_password_hash
from app.services.eee_taxi_drivers import DriverRows, get_driver_rows


ENDPOINT = "/api/eee-taxi/drivers"
DRIVER = {"driver_id": "abc12345", "name": "TEST DRIVER", "truein_id": "EEED/VK/9999", "mobile": "9000000001"}


def _clear():
    with SessionLocal() as db:
        clear_drivers(db)
        db.query(EeeTaxiRateCard).delete()
        db.commit()


@pytest.fixture()
def client():
    with TestClient(app) as c:
        _clear()
        yield c
        _clear()


def _headers(client):
    with SessionLocal() as db:
        if db.query(User).filter(User.email == "drivers@test.com").first() is None:
            db.add(User(email="drivers@test.com", hashed_password=get_password_hash("Password123"),
                        role=UserRole.ADMIN, is_active=True))
            db.commit()
    login = client.post("/api/auth/login", json={"email": "drivers@test.com", "password": "Password123"})
    headers = {"Authorization": "Bearer " + login.json()["access_token"]}
    client.post("/api/eee-taxi/rates/password", json={"new_password": "DriverEdit1"}, headers=headers)
    return headers


def test_driver_master_requires_login_and_password(client):
    assert client.get(ENDPOINT).status_code == 401
    headers = _headers(client)
    assert client.get(ENDPOINT, headers=headers).json()["rows"] == []
    saved = client.put(ENDPOINT, json={"rows": [DRIVER]}, headers=headers)   # no password since 18 Dec 2026
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["rows"][0]["name"] == "TEST DRIVER" and body["rows"][0]["truein_id"] == "EEED/VK/9999"
    assert body["updated_by"] == "drivers@test.com"


def test_add_edit_and_delete_one_driver_at_a_time(client):
    headers = _headers(client)
    client.put(ENDPOINT, json={"rows": [DRIVER], "edit_password": "DriverEdit1"}, headers=headers)
    added = client.put(ENDPOINT, json={"rows": [DRIVER, {"name": "New Driver", "mobile": "9999999999"}],
                                       "edit_password": "DriverEdit1"}, headers=headers).json()["rows"]
    assert len(added) == 2 and added[1]["driver_id"]  # new rows get an id
    edited = [added[0], dict(added[1], mobile="8888888888")]
    rows = client.put(ENDPOINT, json={"rows": edited, "edit_password": "DriverEdit1"}, headers=headers).json()["rows"]
    assert rows[1]["mobile"] == "8888888888" and rows[1]["driver_id"] == added[1]["driver_id"]
    rows = client.put(ENDPOINT, json={"rows": [rows[1]], "edit_password": "DriverEdit1"}, headers=headers).json()["rows"]
    assert [r["name"] for r in rows] == ["New Driver"]


@pytest.mark.parametrize("rows", [
    [DRIVER, dict(DRIVER, name="Other")],          # duplicate driver id
    [dict(DRIVER, name="  ")],                     # blank name
    [dict(DRIVER, aadhar_number="123412341234")],  # sensitive fields are not accepted
])
def test_invalid_driver_rows_are_rejected(rows):
    with pytest.raises(ValueError):
        DriverRows(rows=rows)


def test_empty_master_can_be_saved(client):
    headers = _headers(client)
    client.put(ENDPOINT, json={"rows": [DRIVER], "edit_password": "DriverEdit1"}, headers=headers)
    assert client.put(ENDPOINT, json={"rows": [], "edit_password": "DriverEdit1"}, headers=headers).json()["rows"] == []
    with SessionLocal() as db:
        assert get_driver_rows(db) == []


@pytest.mark.parametrize("given, kept", [("Active", "Active"), ("active ", "Active"), ("Deactive", "Deactive"),
                                         ("Inactive", "Deactive"), ("INACTIVE", "Deactive"), ("", "")])
def test_driver_status_is_active_or_deactive(given, kept):
    assert DriverRows(rows=[{**DRIVER, "status": given}]).rows[0].status == kept


def test_driver_status_rejects_other_values():
    with pytest.raises(ValueError, match="Active or Deactive"):
        DriverRows(rows=[{**DRIVER, "status": "On leave"}])


def test_the_part_time_share_is_saved_with_the_master(client):
    headers = _headers(client)
    saved = client.put(ENDPOINT, json={"rows": [{**DRIVER, "part_time_share": 38}], "edit_password": "DriverEdit1"}, headers=headers)
    assert saved.status_code == 200 and saved.json()["rows"][0]["part_time_share"] == 38
    assert client.get(ENDPOINT, headers=headers).json()["rows"][0]["part_time_share"] == 38
