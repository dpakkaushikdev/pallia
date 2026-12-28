"""The khata book: the cash in hand, with the deposit and refund lines posted from the Driver master (the user, 15 Dec 2026)."""
import io
from datetime import date

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.database import SessionLocal, init_db
from app.main import app
from app.models import EeeTaxiKhataEntry, EeeTaxiRentalAssignment, EeeTaxiRentalDriver, User, UserRole
from app.services import eee_taxi_khata as khata
from app.services import eee_taxi_rental as rental
from app.services.auth import get_password_hash
from app.services.eee_taxi_driver_entries import drivers_by_id
from app.services.eee_taxi_drivers import DriverRow, save_driver_rows
from app.services.eee_taxi_vehicles import VehicleRow, save_vehicle_rows

RENTAL = DriverRow(driver_id="k1", name="Khata Rental", truein_id="EEED/VK/9811", mobile="9000009811", status="Active", department="Daily Rental")
ETS = DriverRow(driver_id="k2", name="Khata Ets", truein_id="EEED/VK/9812", mobile="9000009812", status="Active", department="ETS")
API = "/api/eee-taxi/khata"


@pytest.fixture()
def db():
    init_db()
    with SessionLocal() as session:
        for model in (EeeTaxiKhataEntry, EeeTaxiRentalAssignment, EeeTaxiRentalDriver):
            session.query(model).delete()
        save_driver_rows(session, [RENTAL, ETS], "test")
        save_vehicle_rows(session, [VehicleRow(vehicle_no="DL01AB0011", make="TIGOR-EV")], "test")
        session.commit()
        yield session
        session.rollback()
        for model in (EeeTaxiKhataEntry, EeeTaxiRentalAssignment, EeeTaxiRentalDriver):
            session.query(model).delete()
        session.commit()


def _drivers(db):
    return drivers_by_id([RENTAL, ETS])


def test_the_khata_starts_from_the_opening_balance(db):
    with pytest.raises(ValueError, match="opening balance first"):
        khata.add(db, khata.KhataIn(entry_date=date(2026, 12, 2), kind="out", category="Fuel", amount=500), _drivers(db), "ops@test.com")
    khata.set_opening(db, khata.OpeningIn(amount=10000, on=date(2026, 12, 1)), "admin@test.com")
    with pytest.raises(ValueError, match="cannot be dated before it"):
        khata.add(db, khata.KhataIn(entry_date=date(2026, 11, 30), kind="out", category="Fuel", amount=500), _drivers(db), "ops@test.com")
    with pytest.raises(ValueError, match="from the list"):
        khata.add(db, khata.KhataIn(entry_date=date(2026, 12, 2), kind="out", category="Security deposit", amount=500), _drivers(db), "ops@test.com")
    fuel = khata.add(db, khata.KhataIn(entry_date=date(2026, 12, 2), kind="out", category="Fuel", amount=500, branch="Vasant Kunj", vehicle_no="dl01 ab 0011", remarks="Diesel"), _drivers(db), "ops@test.com")
    cash = khata.add(db, khata.KhataIn(entry_date=date(2026, 12, 3), kind="in", category="Cash in", amount=1200, driver_id="EEED/VK/9812"), _drivers(db), "ops@test.com")
    assert (fuel.vehicle_no, cash.driver_name) == ("DL01AB0011", "Khata Ets")
    page = khata.page(db, _drivers(db), "2026-12")
    assert page["balance"] == 10700 and page["totals"] == {"in": 1200, "out": 500, "entries": 2, "by_category": [("Fuel", 500)]}
    assert [(row["category"], row["balance"]) for row in page["rows"]] == [("Cash in", 10700), ("Fuel", 9500), ("Opening balance", 10000)]
    # The opening line is corrected, never dated after the first entry, and never removed as a line.
    with pytest.raises(ValueError, match="cannot be dated after the first entry"):
        khata.set_opening(db, khata.OpeningIn(amount=10000, on=date(2026, 12, 5)), "admin@test.com")
    with pytest.raises(ValueError, match="posted by the app"):
        khata.remove(db, khata.opening_entry(db))
    khata.set_opening(db, khata.OpeningIn(amount=12000, on=date(2026, 12, 1)), "admin@test.com")
    assert khata.page(db, _drivers(db))["balance"] == 12700


def test_a_deposit_and_its_refund_are_posted_from_the_driver_master(db):
    khata.set_opening(db, khata.OpeningIn(amount=1000, on=date(2026, 12, 1)), "admin@test.com")
    record = rental.save(db, RENTAL, rental.RentalIn(deposit_amount=5000, deposit_paid_on=date(2026, 12, 2), vehicle_no="DL01AB0011"), "ops@test.com")
    page = khata.page(db, _drivers(db))
    assert page["balance"] == 6000
    line = page["rows"][0]
    assert (line["category"], line["amount"], line["driver_name"], line["vehicle_no"], line["locked"]) == ("Security deposit", 5000, "Khata Rental", "DL01AB0011", True)
    with pytest.raises(ValueError, match="posted by the app"):
        khata.update(db, db.get(EeeTaxiKhataEntry, line["id"]), khata.KhataIn(entry_date=date(2026, 12, 2), kind="in", category="Cash in", amount=1), _drivers(db), "x")
    # The refund: never more than the deposit, needs its date, comes out of the khata.
    with pytest.raises(ValueError, match="cannot be more than the deposit"):
        rental.save(db, RENTAL, rental.RentalIn(deposit_amount=5000, deposit_paid_on=date(2026, 12, 2), refund_amount=6000, refunded_on=date(2026, 12, 9)), "ops@test.com")
    with pytest.raises(ValueError, match="day the deposit was refunded"):
        rental.save(db, RENTAL, rental.RentalIn(deposit_amount=5000, deposit_paid_on=date(2026, 12, 2), refund_amount=5000), "ops@test.com")
    rental.save(db, RENTAL, rental.RentalIn(deposit_amount=5000, deposit_paid_on=date(2026, 12, 2), refund_amount=4500, refunded_on=date(2026, 12, 9), refund_note="Less a dent"), "ops@test.com")
    page = khata.page(db, _drivers(db))
    assert page["balance"] == 1500 and page["rows"][0]["category"] == "Deposit refund" and "Less a dent" in page["rows"][0]["remarks"]
    assert rental.summary(record)["held"] == 500
    # The deposit corrected to 0 takes its line off again.
    rental.save(db, RENTAL, rental.RentalIn(deposit_amount=0), "ops@test.com")
    assert [row["category"] for row in khata.page(db, _drivers(db))["rows"]] == ["Opening balance"]


def _png() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (30, 30), (200, 90, 20)).save(out, format="PNG")
    return out.getvalue()


def test_the_api_keeps_lines_with_their_bills_and_they_are_the_super_admins(db):
    with TestClient(app) as client:
        if db.query(User).filter(User.email == "khata@test.com").first() is None:
            db.add(User(email="khata@test.com", hashed_password=get_password_hash("Password123"), role=UserRole.ADMIN, is_active=True, is_super=True))
            db.commit()
        token = client.post("/api/auth/login", json={"email": "khata@test.com", "password": "Password123"}).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        empty = client.get(API, headers=headers).json()
        assert empty["opening"] is None and empty["balance"] == 0 and empty["lookups"]["categories"]["out"][0] == "Deposit refund"
        assert client.put(f"{API}/opening", json={"amount": 2000, "on": "2026-12-01"}, headers=headers).status_code == 200
        added = client.post(API, json={"entry_date": "2026-12-04", "kind": "out", "category": "Parking and toll", "amount": 150, "branch": "Carterpuri", "remarks": "Airport"}, headers=headers)
        assert added.status_code == 200, added.text
        line = added.json()
        with_bill = client.post(f"{API}/{line['id']}/proof", files={"proof": ("slip.png", _png(), "image/png")}, headers=headers)
        assert with_bill.status_code == 200 and with_bill.json()["has_proof"]
        assert client.get(f"{API}/{line['id']}/proof?inline=true", headers=headers).headers["content-type"] == "image/png"
        page = client.get(f"{API}?month=2026-12&branch=Carterpuri", headers=headers).json()
        assert page["balance"] == 1850 and [row["category"] for row in page["rows"]] == ["Parking and toll"]
        changed = client.put(f"{API}/{line['id']}", json={"entry_date": "2026-12-04", "kind": "out", "category": "Parking and toll", "amount": 250}, headers=headers)
        assert changed.status_code == 200 and changed.json()["amount"] == 250
        assert client.get(API, headers=headers).json()["balance"] == 1750
        assert client.delete(f"{API}/{line['id']}", headers=headers).status_code == 200
        assert client.get(API, headers=headers).json()["balance"] == 2000
        assert client.get(f"{API}?month=2026-1", headers=headers).status_code == 400
