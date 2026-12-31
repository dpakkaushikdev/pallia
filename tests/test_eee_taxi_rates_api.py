"""API tests for the EEE-Taxi rate card (runs against a throwaway SQLite DB)."""
from __future__ import annotations

import csv
import io

from pathlib import Path

import pytest

from tests.conftest import make_user
from fastapi.testclient import TestClient

from app.main import app  # conftest.py points DATABASE_URL at a temp DB first

TRIP_CSV = (
    "Date,Cab No,DS no/Route No,Guest Name,Pickup Address,Drop Location,"
    "Pick up Time,Drop Time,Trip Duration,Total kms,Package,Trip Fare,MCD,Parking,Toll,Entity,Entity Gst,Company Name\n"
    "09/01/2026,DL1,R1,G,A,B,10:00 AM,3:00 PM,5:00,45,950,950,0,0,0,PRICE WATERHOUSE LLP,06AAEFP3641G1ZG,PWC\n"
).encode()


def _login(client: TestClient, email: str, password: str) -> dict:
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        make_user("admin@test.com")
        yield c


@pytest.fixture(scope="module")
def admin(client):
    return _login(client, "admin@test.com", "Password123")


@pytest.fixture(scope="module")
def user(client, admin):
    client.post(
        "/api/auth/register",
        json={"email": "user@test.com", "password": "Password123", "role": "user", "permissions": ["api"]},
        headers=admin,
    )
    return _login(client, "user@test.com", "Password123")


def _calc_fare(client: TestClient, headers: dict) -> str:   # the EEE-Taxi routes all need a signed-in user
    resp = client.post("/api/eee-taxi/calculate", files={"csv_file": ("t.csv", TRIP_CSV, "text/csv")}, headers=headers)
    assert resp.status_code == 200, resp.text
    row = next(csv.DictReader(io.StringIO(resp.content.decode("utf-8-sig"))))
    return row["Calc_Trip_Fare"]


def test_rates_require_login(client):
    assert client.get("/api/eee-taxi/rates").status_code == 401


def test_defaults_before_any_change(client, admin):
    data = client.get("/api/eee-taxi/rates", headers=admin).json()
    assert data["rates"]["small_fare"] == 950
    # A card nobody has saved is still a row, seeded from the code's figures and marked so (24 Dec 2026).
    from app.services.rate_cards import SEEDED_BY
    assert data["updated_by"] == SEEDED_BY and data["updated_at"]


def test_calculation_uses_default_rates(client, admin):
    # 950 + 1 extra hr * 200 + 5 extra km * 17
    assert _calc_fare(client, admin) == "1235"


def _put(client, headers, rates):
    return client.put("/api/eee-taxi/rates", json={"rates": rates}, headers=headers)


def test_saving_needs_edit_on_the_page_and_no_password(client, admin):
    """The user, 18 Dec 2026: "no need to keep any password on master just user based access"."""
    rates = client.get("/api/eee-taxi/rates", headers=admin).json()["rates"]
    assert _put(client, admin, rates).status_code == 200


def test_there_is_no_edit_password_anywhere(client, admin):
    """The user, 31 Dec 2026: "no one needs passwords to edit any master or modules , edit rights are user specific"."""
    assert "has_edit_password" not in client.get("/api/eee-taxi/rates", headers=admin).json()
    for path in ("password", "password/reset", "unlock"):
        assert client.post(f"/api/eee-taxi/rates/{path}", json={"password": "x", "new_password": "EditPass1"}, headers=admin).status_code in (404, 405)
    root = Path(__file__).resolve().parents[1] / "app"
    for path in [*(root / "static").glob("*.js"), root / "static" / "index.html", *(root / "api").glob("*.py"), *(root / "services").glob("*.py")]:
        text = path.read_text(encoding="utf-8")
        assert "edit_password" not in text and "Edit with password" not in text, f"{path.name} still asks for an edit password"


def test_non_admin_cannot_change_rates(client, user, admin):
    rates = client.get("/api/eee-taxi/rates", headers=admin).json()["rates"]
    assert _put(client, user, rates).status_code == 403


def test_invalid_rates_are_rejected(client, admin):
    rates = client.get("/api/eee-taxi/rates", headers=admin).json()["rates"]
    assert _put(client, admin, {**rates, "large_fare": rates["small_fare"]}).status_code == 422


def test_saved_rates_drive_calculation(client, admin):
    rates = client.get("/api/eee-taxi/rates", headers=admin).json()["rates"]
    resp = _put(client, admin, {**rates, "extra_km_rate": "20"})
    assert resp.status_code == 200
    assert resp.json()["updated_by"] == "admin@test.com"
    # 950 + 200 + 5 * 20
    assert _calc_fare(client, admin) == "1250"


def test_fare_check_endpoint_lists_mismatches(client, admin):
    csv_bytes = (
        "Date,Cab No,DS no/Route No,Guest Name,Pickup Address,Pickup Zone,Drop Location,Drop Zone,"
        "Pick up Time,Drop Time,Trip Duration,Total kms,Package,Trip Fare,MCD,Parking,Toll,Entity,Entity Gst\n"
        "09/01/2026,DL1,R1,G,A,Gurgaon,B,Delhi,10:00 AM,11:00 AM,1:00,20,1050,1050,0,0,0,PRICE WATERHOUSE LLP,06AAEFP3641G1ZG\n"
        "09/01/2026,DL1,R2,G,A,Delhi,B,Airport,10:00 AM,11:00 AM,1:00,20,1000,1000,0,0,0,PRICE WATERHOUSE LLP,06AAEFP3641G1ZG\n"
    ).encode()
    data = client.post("/api/eee-taxi/fare-check", files={"csv_file": ("t.csv", csv_bytes, "text/csv")}, headers=admin).json()
    assert data["p2p_count"] == 2 and data["ok_count"] == 1
    [issue] = data["issues"]
    assert issue["status"] == "mismatch" and issue["card_fare"] == "1050"
