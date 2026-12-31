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
from app.services.eee_taxi_drivers import DriverRow, save_driver_rows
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


# ---- Operations -> Rental (the user, 29 Dec 2026) ----
RENTAL_API = "/api/eee-taxi/rental"


def _admin_headers(db, client):
    if db.query(User).filter(User.email == "rental@test.com").first() is None:
        db.add(User(email="rental@test.com", full_name="Rinu Dispatcher", hashed_password=get_password_hash("Password123"), role=UserRole.ADMIN, is_active=True))
        db.commit()
    db.query(User).filter(User.email == "rental@test.com").update({"full_name": "Rinu Dispatcher"})
    db.commit()
    token = client.post("/api/auth/login", json={"email": "rental@test.com", "password": "Password123"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_the_rental_page_keeps_the_mode_who_entered_it_and_one_cab_a_driver(db):
    with TestClient(app) as client:
        headers = _admin_headers(db, client)
        page = client.get(RENTAL_API, headers=headers).json()
        assert [d["truein_id"] for d in page["drivers"]] == ["EEED/VK/9801", "EEED/VK/9802"]   # the ETS driver is not offered
        assert page["daily_rent"] == 1500 and page["modes"] == ["Cash", "Online"]
        bad = client.put(f"{RENTAL_API}/r1", json={"deposit_amount": 5000, "deposit_paid_on": "2026-12-01", "deposit_mode": "Cheque"}, headers=headers)
        assert bad.status_code == 400 and "cash or online" in bad.json()["detail"]
        saved = client.put(f"{RENTAL_API}/r1", json={"deposit_amount": 5000, "deposit_paid_on": "2026-12-01", "deposit_mode": "Online",
                                                     "vehicle_no": "DL01AB0001", "assigned_on": "2026-12-02", "daily_rent": 1500}, headers=headers)
        assert saved.status_code == 200, saved.text
        one = next(d for d in saved.json()["drivers"] if d["driver_id"] == "r1")
        assert (one["deposit_mode"], one["deposit_by"], one["vehicle_no"], one["daily_rent"]) == ("Online", "Rinu Dispatcher", "DL01AB0001", 1500)
        assert next(c for c in saved.json()["cabs"] if c["vehicle_no"] == "DL01AB0001")["with"] == "Rental One"
        taken = client.put(f"{RENTAL_API}/r2", json={"vehicle_no": "DL01AB0001"}, headers=headers)
        assert taken.status_code == 400 and "is with Rental One" in taken.json()["detail"]
        # The Driver master's own form sends no mode or rent: what is kept stays.
        assert client.put(f"{API}/r1/rental", json={"deposit_amount": 5000, "deposit_paid_on": "2026-12-01", "vehicle_no": "DL01AB0001"}, headers=headers).status_code == 200
        kept = rental.record_of(db, "EEEDVK9801")
        db.refresh(kept)
        assert (kept.deposit_mode, kept.daily_rent, kept.deposit_by) == ("Online", 1500, "Rinu Dispatcher")
        proof = client.post(f"{RENTAL_API}/r1/proof", files={"proof": ("slip.png", _png(), "image/png")}, headers=headers)
        assert proof.status_code == 200 and next(d for d in proof.json()["drivers"] if d["driver_id"] == "r1")["has_proof"]
        assert client.get(f"{RENTAL_API}/r1/proof", headers=headers).status_code == 200


def test_the_rental_report_adds_up_rent_km_revenue_and_repairs(db):
    from datetime import datetime

    from app.models import EeeTaxiCashCollection, EeeTaxiVehicleDay
    rental.save(db, RENTAL_ONE, rental.RentalIn(deposit_amount=5000, deposit_paid_on=date(2026, 11, 1), deposit_mode="Cash",
                                                vehicle_no="DL01AB0001", assigned_on=date(2026, 11, 26)), "ops@test.com")
    db.query(EeeTaxiVehicleDay).filter(EeeTaxiVehicleDay.vehicle_no == "DL01AB0001").delete()
    db.query(EeeTaxiCashCollection).filter(EeeTaxiCashCollection.driver_id == "EEED/VK/9801").delete()
    db.add_all([EeeTaxiVehicleDay(vehicle_no="DL01AB0001", day=date(2026, 11, 27), distance_km=120.5),
                EeeTaxiVehicleDay(vehicle_no="DL01AB0001", day=date(2026, 11, 20), distance_km=999),   # before he had it
                EeeTaxiCashCollection(collected_at=datetime(2026, 11, 28, 10), driver_id="EEED/VK/9801", driver_name="Rental One",
                                      client="Daily Rental", rental_cash=3000, rental_online=1500, created_by="t")])
    db.commit()
    with TestClient(app) as client:
        headers = _admin_headers(db, client)
        assert client.get(f"{RENTAL_API}?date_from=2026-11-30&date_to=2026-11-01", headers=headers).status_code == 400
        report = client.get(f"{RENTAL_API}?date_from=2026-11-01&date_to=2026-11-30", headers=headers)
        assert report.status_code == 200, report.text
        row = next(r for r in report.json()["report"] if r["truein_id"] == "EEED/VK/9801")
        # 26 to 30 November is 5 days at 1,500.
        assert (row["days"], row["rent_due"], row["rent_paid"], row["rent_short"], row["km"], row["cabs"]) == (5, 6000, 4500, 1500, 120.5, ["DL01AB0001"])   # 5 days with the cab, 4 to work
    db.query(EeeTaxiVehicleDay).filter(EeeTaxiVehicleDay.vehicle_no == "DL01AB0001").delete()
    db.query(EeeTaxiCashCollection).filter(EeeTaxiCashCollection.driver_id == "EEED/VK/9801").delete()
    db.commit()


def test_a_refund_ends_the_rental_gives_the_cab_back_and_stops_the_rent(db):
    rental.save(db, RENTAL_ONE, rental.RentalIn(deposit_amount=10000, deposit_paid_on=date(2026, 11, 1), deposit_mode="Cash",
                                                vehicle_no="DL01AB0001", assigned_on=date(2026, 11, 1)), "ops@test.com")
    db.commit()
    with TestClient(app) as client:
        headers = _admin_headers(db, client)
        assert client.post(f"{RENTAL_API}/r2/refund", json={"refund_amount": 1, "refunded_on": "2026-11-20"}, headers=headers).status_code == 400   # no deposit
        too_much = client.post(f"{RENTAL_API}/r1/refund", json={"refund_amount": 20000, "refunded_on": "2026-11-20"}, headers=headers)
        assert too_much.status_code == 400 and "cannot be more than the deposit" in too_much.json()["detail"]
        done = client.post(f"{RENTAL_API}/r1/refund", json={"refund_amount": 8000, "refunded_on": "2026-11-20", "refund_note": "2,000 kept for a dent"}, headers=headers)
        assert done.status_code == 200, done.text
        one = next(d for d in done.json()["drivers"] if d["driver_id"] == "r1")
        assert (one["state"], one["vehicle_no"], one["held"], one["deposit_mode"]) == ("ended", None, 2000, "Cash")
        assert next(c for c in done.json()["cabs"] if c["vehicle_no"] == "DL01AB0001")["with"] == ""
        assert rental.history(db, "EEEDVK9801")[0]["reason"] == "Deposit refunded"
        assert client.post(f"{RENTAL_API}/r1/refund", json={"refund_amount": 1, "refunded_on": "2026-11-21"}, headers=headers).status_code == 400   # once
        row = next(r for r in client.get(f"{RENTAL_API}?date_from=2026-11-01&date_to=2026-11-30", headers=headers).json()["report"] if r["truein_id"] == "EEED/VK/9801")
        assert (row["days"], row["rent_due"]) == (20, 25500)      # 1 to 20 November (17 to work), no rent after the refund


def test_the_page_carries_the_period_and_a_driver_his_days(db):
    from datetime import datetime

    from app.models import EeeTaxiCashCollection
    rental.save(db, RENTAL_ONE, rental.RentalIn(deposit_amount=10000, deposit_paid_on=date(2026, 11, 1), deposit_mode="Cash",
                                                vehicle_no="DL01AB0001", assigned_on=date(2026, 11, 3)), "ops@test.com")
    db.query(EeeTaxiCashCollection).filter(EeeTaxiCashCollection.driver_id.in_(["EEED/VK/9801", "EEEDVK9801"])).delete()
    db.add(EeeTaxiCashCollection(collected_at=datetime(2026, 11, 4, 9), driver_id="EEED/VK/9801", driver_name="x", client="Daily Rental",
                                 rental_cash=1500, created_by="t"))
    db.commit()
    with TestClient(app) as client:
        headers = _admin_headers(db, client)
        page = client.get(f"{RENTAL_API}?date_from=2026-11-01&date_to=2026-11-05", headers=headers).json()
        assert (page["date_from"], page["date_to"]) == ("2026-11-01", "2026-11-05")
        row = next(r for r in page["report"] if r["truein_id"] == "EEED/VK/9801")
        assert (row["days"], row["rent_due"], row["rent_paid"]) == (3, 3000, 1500)
        assert next(d for d in page["drivers"] if d["driver_id"] == "r1")["state"] == "on"
        assert next(d for d in page["drivers"] if d["driver_id"] == "r2")["state"] == "new"
        days = client.get(f"{RENTAL_API}/r1/days?date_from=2026-11-01&date_to=2026-11-05", headers=headers).json()
        assert [(x["day"][-2:], x["cab"], x["paid"]) for x in days["days"]] == [("01", False, 0), ("02", False, 0), ("03", True, 0), ("04", True, 1500), ("05", True, 0)]
        assert days["history"][0]["vehicle_no"] == "DL01AB0001"
    db.query(EeeTaxiCashCollection).filter(EeeTaxiCashCollection.driver_id == "EEED/VK/9801").delete()
    db.commit()


def test_a_driver_who_returns_gives_a_new_deposit_and_his_last_rental_stays_with_its_khata_lines(db):
    from app.models import EeeTaxiKhataEntry, EeeTaxiRentalPast
    from app.services import eee_taxi_khata as khata
    db.query(EeeTaxiRentalPast).delete()
    db.query(EeeTaxiKhataEntry).delete()
    khata.set_opening(db, khata.OpeningIn(amount=50000, on=date(2026, 10, 1)), "admin@test.com")
    rental.save(db, RENTAL_ONE, rental.RentalIn(deposit_amount=10000, deposit_paid_on=date(2026, 10, 2), deposit_mode="Cash",
                                                vehicle_no="DL01AB0001", assigned_on=date(2026, 10, 2)), "ops@test.com", "Sanjay")
    rental.save(db, RENTAL_ONE, rental.RentalIn(deposit_amount=10000, deposit_paid_on=date(2026, 10, 2), deposit_mode="Cash",
                                                refund_amount=8000, refunded_on=date(2026, 11, 10), refund_note="2,000 for a dent"), "ops@test.com")
    db.commit()
    # Back on 1 December with a new deposit, online, and the other cab.
    back = rental.save(db, RENTAL_ONE, rental.RentalIn(deposit_amount=15000, deposit_paid_on=date(2026, 12, 1), deposit_mode="Online",
                                                       vehicle_no="DL01AB0002", assigned_on=date(2026, 12, 1)), "ops@test.com", "Rinu")
    db.commit()
    assert (back.deposit_amount, back.deposit_mode, back.deposit_by, back.refund_amount, back.refunded_on, back.vehicle_no, back.proof_name) == \
        (15000, "Online", "Rinu", 0, None, "DL01AB0002", None)
    assert rental.summary(back)["state"] == "on"
    past = rental.past_rentals(db, "EEEDVK9801")
    assert past == [{"deposit_amount": 10000, "deposit_paid_on": "2026-10-02", "deposit_mode": "Cash", "refund_amount": 8000,
                     "refunded_on": "2026-11-10", "refund_note": "2,000 for a dent", "kept": 2000}]
    lines = sorted((e.category, e.amount, e.entry_date.isoformat()) for e in db.query(EeeTaxiKhataEntry).filter(EeeTaxiKhataEntry.ref_type.in_(("deposit", "refund"))))
    assert lines == [("Deposit refund", 8000, "2026-11-10"), ("Security deposit", 10000, "2026-10-02"), ("Security deposit", 15000, "2026-12-01")]
    # A second refund now ends the second rental and keeps the first's lines as they are.
    rental.save(db, RENTAL_ONE, rental.RentalIn(deposit_amount=15000, deposit_paid_on=date(2026, 12, 1), deposit_mode="Online",
                                                refund_amount=15000, refunded_on=date(2026, 12, 20)), "ops@test.com")
    db.commit()
    assert db.query(EeeTaxiKhataEntry).filter(EeeTaxiKhataEntry.ref_type == "refund").count() == 2
    db.query(EeeTaxiRentalPast).delete()
    db.query(EeeTaxiKhataEntry).delete()
    db.commit()


def test_a_day_of_rent_is_counted_once_when_the_cab_changes_that_day(db):
    rental.save(db, RENTAL_ONE, rental.RentalIn(deposit_amount=10000, deposit_paid_on=date(2026, 11, 1), deposit_mode="Cash",
                                                vehicle_no="DL01AB0001", assigned_on=date(2026, 11, 1)), "ops@test.com")
    rental.save(db, RENTAL_ONE, rental.RentalIn(deposit_amount=10000, deposit_paid_on=date(2026, 11, 1), deposit_mode="Cash",
                                                vehicle_no="DL01AB0002", assigned_on=date(2026, 11, 3)), "ops@test.com")
    db.commit()
    from app.services.eee_taxi_drivers import get_driver_rows
    row = next(r for r in rental.report(db, get_driver_rows(db), date(2026, 11, 1), date(2026, 11, 5)) if r["truein_id"] == "EEED/VK/9801")
    assert (row["days"], row["rent_due"], row["cabs"]) == (5, 6000, ["DL01AB0001", "DL01AB0002"])


def test_attendance_adds_truein_present_days_31_at_a_time_and_says_when_truein_is_not_read(db, monkeypatch):
    from app.services import truein
    with TestClient(app) as client:
        headers = _admin_headers(db, client)
        monkeypatch.setattr(truein, "has_timesheet_keys", lambda: False)
        off = client.get(f"{RENTAL_API}/attendance?date_from=2026-11-01&date_to=2026-11-05", headers=headers).json()
        assert off["available"] is False and off["days"] == {}
        asked = []

        def summary(start, end):
            asked.append((start, end))
            return [{"emp_id": "EEED/VK/9801", "present_days": "10"}, {"emp_id": "eeed/vk-9801", "present_days": "4"}]
        monkeypatch.setattr(truein, "has_timesheet_keys", lambda: True)
        monkeypatch.setattr(truein, "fetch_timesheet_summary", summary)
        got = client.get(f"{RENTAL_API}/attendance?date_from=2026-10-01&date_to=2026-11-10", headers=headers).json()
        assert asked == [(date(2026, 10, 1), date(2026, 10, 31)), (date(2026, 11, 1), date(2026, 11, 10))]
        assert got["available"] is True and got["days"] == {"EEEDVK9801": 20.0}

        def broken(start, end):
            raise RuntimeError("Truein is down")
        monkeypatch.setattr(truein, "fetch_timesheet_summary", broken)
        down = client.get(f"{RENTAL_API}/attendance?date_from=2026-11-01&date_to=2026-11-05", headers=headers).json()
        assert down["available"] is False and "Truein is down" in down["reason"]


def test_rent_is_due_for_the_working_days_and_the_rent_and_charging_are_the_drivers_own(db):
    """The user, 30 Dec 2026: 26 days of a 30-day month, 27 of a 31-day one; ten days of December is 8.7, so 8; Chandra
    Bhan pays 1,000 a day and charges the cab himself."""
    from datetime import timedelta
    days = lambda first, n: {first + timedelta(days=k) for k in range(n)}
    assert rental.working_days(days(date(2026, 11, 1), 30)) == 26 and rental.working_days(days(date(2026, 12, 1), 31)) == 27
    assert rental.working_days(days(date(2026, 12, 21), 10)) == 8 and rental.working_days(days(date(2027, 2, 1), 28)) == 24
    assert rental.working_days(days(date(2026, 11, 21), 20)) == 8 + 8     # 10 of November (8.6) and 10 of December (8.7)
    rental.save(db, RENTAL_ONE, rental.RentalIn(vehicle_no="DL01AB0001", assigned_on=date(2026, 12, 21), daily_rent=1000, charging_by="driver"), "ops@test.com")
    db.commit()
    record = rental.record_of(db, "EEEDVK9801")
    assert (record.daily_rent, record.charging_by) == (1000, "driver")
    row = next(r for r in rental.report(db, [RENTAL_ONE], date(2026, 12, 1), date(2026, 12, 30)) if r["truein_id"] == "EEED/VK/9801")
    assert (row["days"], row["ideal_days"], row["rent_due"], row["charging_by"]) == (10, 8, 8000, "driver")
    rental.save(db, RENTAL_ONE, rental.RentalIn(vehicle_no="DL01AB0001", assigned_on=date(2026, 12, 21)), "ops@test.com")   # left out: kept
    assert rental.record_of(db, "EEEDVK9801").charging_by == "driver"
    with pytest.raises(ValueError):
        rental.save(db, RENTAL_ONE, rental.RentalIn(vehicle_no="DL01AB0001", charging_by="someone"), "ops@test.com")


def test_a_rental_drivers_uber_online_is_his_uber_earnings_less_the_cash_riders_paid(db):
    """The user, 30 Dec 2026: Cash to be Collected on an Uber row is the cash; the rest is online, shown on Rental only."""
    from app.models import EeeTaxiMisTrip
    rows = [("2026-11-02", "Uber", "1200.50", "300"), ("2026-11-03", "Uber", "800", "800"), ("2026-11-03", "MMT", "900", "900"),
            ("2026-10-31", "Uber", "999", "0")]
    db.query(EeeTaxiMisTrip).filter(EeeTaxiMisTrip.created_by == "rental-test").delete()
    for day, company, fare, cash in rows:
        db.add(EeeTaxiMisTrip(trip_date=date.fromisoformat(day), company_name=company, created_by="rental-test", updated_by="t",
                              data={"date": day, "company_name": company, "driver_id": "EEED/VK/9801", "trip_fare": fare, "cash_to_receive": cash}))
    db.commit()
    rental.save(db, RENTAL_ONE, rental.RentalIn(vehicle_no="DL01AB0001", assigned_on=date(2026, 11, 1)), "ops@test.com")
    row = next(r for r in rental.report(db, [RENTAL_ONE], date(2026, 11, 1), date(2026, 11, 5)) if r["truein_id"] == "EEED/VK/9801")
    assert row["uber_online"] == 900.5
    db.query(EeeTaxiMisTrip).filter(EeeTaxiMisTrip.created_by == "rental-test").delete()
    db.commit()


def test_what_the_review_of_31_dec_put_right_in_a_rental(db):
    from app.models import EeeTaxiKhataEntry, EeeTaxiRentalPast
    from app.services import eee_taxi_khata as khata
    db.query(EeeTaxiRentalPast).delete()
    db.query(EeeTaxiKhataEntry).delete()
    khata.set_opening(db, khata.OpeningIn(amount=50000, on=date(2026, 11, 1)), "admin@test.com")
    # A deposit paid before the khata was opened is inside the cash counted that day: no line of its own.
    rental.save(db, RENTAL_ONE, rental.RentalIn(deposit_amount=10000, deposit_paid_on=date(2026, 10, 2), deposit_mode="Cash",
                                                vehicle_no="DL01AB0001", assigned_on=date(2026, 10, 2)), "ops@test.com")
    db.commit()
    assert db.query(EeeTaxiKhataEntry).filter(EeeTaxiKhataEntry.ref_type == "deposit").count() == 0
    assert khata.balance(db) == 50000

    # Another cab, with the form's "since" still the old cab's first day: the old spell ends today, not on its first day.
    rental.save(db, RENTAL_ONE, rental.RentalIn(deposit_amount=10000, deposit_paid_on=date(2026, 10, 2), deposit_mode="Cash",
                                                vehicle_no="DL01AB0002", assigned_on=date(2026, 10, 2)), "ops@test.com")
    db.commit()
    first = db.query(EeeTaxiRentalAssignment).filter(EeeTaxiRentalAssignment.vehicle_no == "DL01AB0001").one()
    assert first.to_date == rental.ist_today() and first.from_date == date(2026, 10, 2)

    # HR has moved him out of Daily Rental: he takes no new cab, and still gives his back with the refund.
    moved = RENTAL_ONE.model_copy(update={"department": "ETS"})
    with pytest.raises(ValueError, match="not a Daily Rental driver"):
        rental.save(db, moved, rental.RentalIn(deposit_amount=10000, deposit_paid_on=date(2026, 10, 2), vehicle_no="DL01AB0001"), "ops@test.com")
    ended = rental.save(db, moved, rental.RentalIn(deposit_amount=10000, deposit_paid_on=date(2026, 10, 2), deposit_mode="Cash",
                                                   refund_amount=10000, refunded_on=date(2026, 12, 5)), "ops@test.com")
    db.commit()
    assert ended.vehicle_no is None and rental.summary(ended)["state"] == "ended"
    assert db.query(EeeTaxiKhataEntry).filter(EeeTaxiKhataEntry.ref_type == "refund").count() == 1

    # The refund was a mistake: the same deposit sent without it takes it back, and is no second rental.
    undone = rental.save(db, RENTAL_ONE, rental.RentalIn(deposit_amount=10000, deposit_paid_on=date(2026, 10, 2), deposit_mode="Cash"), "ops@test.com")
    db.commit()
    assert undone.refunded_on is None and db.query(EeeTaxiRentalPast).count() == 0
    assert db.query(EeeTaxiKhataEntry).filter(EeeTaxiKhataEntry.ref_type == "refund").count() == 0
    db.query(EeeTaxiRentalPast).delete()
    db.query(EeeTaxiKhataEntry).delete()
    db.commit()
