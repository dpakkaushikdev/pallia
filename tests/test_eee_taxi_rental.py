"""Daily Rental drivers: the security deposit, its proof and the cab assigned (the user, 15 Dec 2026)."""
import io
from datetime import date

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.database import SessionLocal, init_db
from app.main import app
from app.models import EeeTaxiRentalAssignment, EeeTaxiRentalDriver, User, UserRole
from app.services import eee_taxi_rental as rental
from app.services.auth import get_password_hash
from app.services.eee_taxi_drivers import DriverRow, get_driver_rows, save_driver_rows
from app.services.eee_taxi_vehicles import VehicleRow, save_vehicle_rows

RENTAL_ONE = DriverRow(driver_id="r1", name="Rental One", truein_id="EEED/VK/9801", mobile="9000009801", status="Active", department="Daily Rental")
RENTAL_TWO = DriverRow(driver_id="r2", name="Rental Two", truein_id="EEED/VK/9802", mobile="9000009802", status="Active", department="Daily Rental")
ETS_DRIVER = DriverRow(driver_id="e1", name="Ets Driver", truein_id="EEED/VK/9803", mobile="9000009803", status="Active", department="ETS")
API = "/api/eee-taxi/drivers"


@pytest.fixture()
def db():
    init_db()
    with SessionLocal() as session:
        session.query(EeeTaxiRentalAssignment).delete()
        session.query(EeeTaxiRentalDriver).delete()
        save_driver_rows(session, [RENTAL_ONE, RENTAL_TWO, ETS_DRIVER], "test")
        save_vehicle_rows(session, [VehicleRow(vehicle_no="DL01AB0001", make="TIGOR-EV"), VehicleRow(vehicle_no="DL01AB0002", make="TIGOR-EV")], "test")
        session.commit()
        yield session
        session.rollback()
        session.query(EeeTaxiRentalAssignment).delete()
        session.query(EeeTaxiRentalDriver).delete()
        session.commit()


def test_only_a_daily_rental_driver_has_a_deposit_and_a_cab(db):
    with pytest.raises(ValueError, match="not a Daily Rental driver"):
        rental.save(db, ETS_DRIVER, rental.RentalIn(deposit_amount=5000, deposit_paid_on=date(2026, 12, 1)), "test")
    with pytest.raises(ValueError, match="day the security deposit was paid"):
        rental.save(db, RENTAL_ONE, rental.RentalIn(deposit_amount=5000), "test")
    with pytest.raises(ValueError, match="not in the vehicle master"):
        rental.save(db, RENTAL_ONE, rental.RentalIn(vehicle_no="HR26ZZ9999"), "test")


def test_a_cab_is_with_one_rental_driver_at_a_time_and_every_spell_is_kept(db):
    one = rental.save(db, RENTAL_ONE, rental.RentalIn(deposit_amount=5000, deposit_paid_on=date(2026, 12, 1), vehicle_no="dl 01 ab 0001", assigned_on=date(2026, 12, 2)), "ops@test.com")
    assert (one.vehicle_no, one.assigned_on, one.deposit_amount) == ("DL01AB0001", date(2026, 12, 2), 5000)
    with pytest.raises(ValueError, match="is with Rental One"):
        rental.save(db, RENTAL_TWO, rental.RentalIn(vehicle_no="DL01AB0001"), "ops@test.com")
    assert rental.current_vehicles(db) == {"EEEDVK9801": "DL01AB0001"}
    # Changed to the other cab: the first spell ends, a second begins.
    rental.save(db, RENTAL_ONE, rental.RentalIn(deposit_amount=5000, deposit_paid_on=date(2026, 12, 1), vehicle_no="DL01AB0002", assigned_on=date(2026, 12, 10)), "ops@test.com")
    spells = rental.history(db, "EEEDVK9801")
    assert [(s["vehicle_no"], s["from_date"], s["to_date"], s["reason"]) for s in spells] == [
        ("DL01AB0002", "2026-12-10", None, ""), ("DL01AB0001", "2026-12-02", "2026-12-10", "Changed cab")]
    # Now the first cab is free for the other driver; releasing by hand ends the spell too.
    rental.save(db, RENTAL_TWO, rental.RentalIn(vehicle_no="DL01AB0001"), "ops@test.com")
    rental.save(db, RENTAL_TWO, rental.RentalIn(vehicle_no=""), "ops@test.com")
    assert rental.history(db, "EEEDVK9802")[0]["reason"] == "Released by hand"
    assert rental.current_vehicles(db) == {"EEEDVK9801": "DL01AB0002"}


def test_a_driver_truein_deactivates_gives_his_cab_back(db):
    rental.save(db, RENTAL_ONE, rental.RentalIn(vehicle_no="DL01AB0001"), "ops@test.com")
    gone = RENTAL_ONE.model_copy(update={"status": "Deactive"})
    assert rental.release_deactivated(db, [gone, RENTAL_TWO, ETS_DRIVER]) == 1
    assert rental.release_deactivated(db, [gone, RENTAL_TWO, ETS_DRIVER]) == 0   # nothing left to release
    record = rental.record_of(db, "EEEDVK9801")
    assert record.vehicle_no is None and record.assigned_on is None
    assert rental.history(db, "EEEDVK9801")[0]["reason"] == "Driver deactivated in Truein"
    # The cab can go to another rental driver; a Deactive driver gets none.
    rental.save(db, RENTAL_TWO, rental.RentalIn(vehicle_no="DL01AB0001"), "ops@test.com")
    with pytest.raises(ValueError, match="Deactive in Truein"):
        rental.save(db, gone, rental.RentalIn(vehicle_no="DL01AB0002"), "ops@test.com")


def _png() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (40, 30), (20, 90, 200)).save(out, format="PNG")
    return out.getvalue()


def test_the_api_keeps_the_deposit_its_proof_and_the_cab(db):
    with TestClient(app) as client:
        if db.query(User).filter(User.email == "rental@test.com").first() is None:
            db.add(User(email="rental@test.com", hashed_password=get_password_hash("Password123"), role=UserRole.ADMIN, is_active=True))
            db.commit()
        token = client.post("/api/auth/login", json={"email": "rental@test.com", "password": "Password123"}).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        assert client.get(f"{API}/nobody/rental", headers=headers).status_code == 404
        refused = client.put(f"{API}/e1/rental", json={"deposit_amount": 5000, "deposit_paid_on": "2026-12-01"}, headers=headers)
        assert refused.status_code == 400 and "not a Daily Rental driver" in refused.json()["detail"]
        assert client.post(f"{API}/r1/rental/proof", files={"proof": ("slip.png", _png(), "image/png")}, headers=headers).status_code == 400   # the deposit first

        saved = client.put(f"{API}/r1/rental", json={"deposit_amount": 5000, "deposit_paid_on": "2026-12-01", "deposit_note": "Cash at the branch",
                                                      "vehicle_no": "DL01AB0001", "assigned_on": "2026-12-02"}, headers=headers)
        assert saved.status_code == 200, saved.text
        body = saved.json()
        assert body["driver"]["is_rental"] and body["vehicle_no"] == "DL01AB0001" and body["has_proof"] is False
        assert body["history"] == [{"vehicle_no": "DL01AB0001", "from_date": "2026-12-02", "to_date": None, "reason": "", "by": "rental@test.com"}]

        with_proof = client.post(f"{API}/r1/rental/proof", files={"proof": ("slip.png", _png(), "image/png")}, headers=headers)
        assert with_proof.status_code == 200 and with_proof.json()["has_proof"] and with_proof.json()["proof_name"] == "slip.png"
        proof = client.get(f"{API}/r1/rental/proof?inline=true", headers=headers)
        assert proof.status_code == 200 and proof.headers["content-type"] == "image/png" and proof.headers["cache-control"] == "private, no-store"

        # The master's own reply carries each rental driver's deposit and cab, and Cash Collection's lookups his cab.
        master = client.get(API, headers=headers).json()
        assert master["rental"]["EEED/VK/9801"]["vehicle_no"] == "DL01AB0001" and master["rental"]["EEED/VK/9801"]["has_proof"]
        cash = client.get("/api/eee-taxi/cash-collections?month=2026-12", headers=headers).json()
        assert next(d for d in cash["lookups"]["drivers"] if d["id"] == "EEED/VK/9801")["rental_vehicle"] == "DL01AB0001"

        taken = client.put(f"{API}/r2/rental", json={"vehicle_no": "DL01AB0001"}, headers=headers)
        assert taken.status_code == 400 and "is with Rental One" in taken.json()["detail"]
        assert client.get(f"{API}/r2/rental", headers=headers).json()["vehicle_no"] is None
