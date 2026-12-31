"""Point every test at a throwaway database before any app module is imported."""
from __future__ import annotations

import os
import tempfile

_TMP = tempfile.mkdtemp(prefix="billing-tests-")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP}/test.db"
os.environ["EEE_TAXI_OUTPUT_DIR"] = f"{_TMP}/eee_taxi"
os.environ["AUTH_JWT_SECRET"] = "test-secret"
# Never let tests touch the real Supabase project in .env: SUPABASE_DB_URL would
# otherwise override DATABASE_URL and point the suite at the live database.
os.environ["SUPABASE_DB_URL"] = ""
os.environ["SUPABASE_URL"] = ""
os.environ["SUPABASE_KEY"] = ""
# Nor Truein: with the real key the driver master would be replaced from the live staff list.
os.environ["TRUEIN_SUBSCRIPTION_KEY"] = ""
os.environ["TRUEIN_ACCESS_KEY_ID"] = ""
os.environ["TRUEIN_SECRET_ACCESS_KEY"] = ""
# Nor the trackers or Surepass: each test that reaches them fakes them, and one that forgot would spend a cab's
# 24 history calls a day or a paid lookup.
os.environ["INTELLICAR_USERNAME"] = ""
os.environ["INTELLICAR_PASSWORD"] = ""
os.environ["AUTH_TOKEN_SUREPASS"] = ""
# A test hammers one account far harder than a person would; the limit has its own test (tests/test_rate_limit.py).
os.environ["RATE_LIMIT_PER_MINUTE"] = "1000000"


def make_user(email: str, password: str = "Password123", role: str = "admin", permissions: list | None = None) -> str:
    """A user to sign in as, made or reset in the database (18 Dec 2026). The fixtures used to POST /api/auth/register,
    which works only on a fresh database (the first user) or with an admin's token: a module passed alone and failed
    after others. The app is imported here, not at the top, so the environment above is set first."""
    from app.database import SessionLocal
    from app.models import User, UserRole
    from app.services.auth import get_password_hash
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == email).first()
        if user is None:
            user = User(email=email)
            db.add(user)
        user.hashed_password = get_password_hash(password)
        user.role = UserRole.ADMIN if role == "admin" else UserRole.USER
        user.is_active = True
        user.permissions = list(permissions) if permissions is not None else (["eee_taxi", "eee_hr"] if role == "admin" else ["eee_taxi"])
        user.failed_logins, user.locked_until = 0, None
        db.commit()
    return email


def clear_edit_password() -> None:
    """No edit password yet, whichever files ran before in this process (24 Dec 2026): several leave one set, and a test
    that sets the first one passed or failed by which part of the suite it had been put in."""
    from app.database import SessionLocal
    from app.models import EeeTaxiRateCard
    with SessionLocal() as db:
        db.query(EeeTaxiRateCard).update({"edit_password_hash": None})
        db.commit()


# ---- the vehicle and the driver masters (rows of their own tables since Q-18, 25 Dec 2026) ----
# A test says which cabs or drivers the master holds through these, as it used to add the master's one JSON record.
# Like ``db.add`` they leave the commit to the test.

def clear_drivers(db) -> None:
    """The driver master as on a database nobody has saved one on: no driver, and no record of its own."""
    from app.models import EeeTaxiDriver, EeeTaxiDriverMaster
    db.query(EeeTaxiDriver).delete()
    db.query(EeeTaxiDriverMaster).delete()


def clear_vehicles(db) -> None:
    """The vehicle master as on a database nobody has saved one on, which reads as the fleet's own list."""
    from app.models import EeeTaxiVehicle, EeeTaxiVehicleMaster
    db.query(EeeTaxiVehicle).delete()
    db.query(EeeTaxiVehicleMaster).delete()


def seed_drivers(db, rows, **record) -> None:
    """The driver master holds these drivers and no others. ``rows`` are dicts or ``DriverRow``s; ``record`` sets
    fields of the master's own record (``attendance``, ``attendance_at``, ``synced_at``)."""
    from app.models import EeeTaxiDriverMaster
    from app.services.eee_taxi_drivers import DRIVERS, DriverRow, DriverRows
    checked = DriverRows(rows=[row if isinstance(row, DriverRow) else DriverRow(**row) for row in rows]).rows
    DRIVERS.write(db, DRIVERS.read(db), checked, "test")
    stored = db.get(EeeTaxiDriverMaster, 1)
    for name, value in record.items():
        setattr(stored, name, value)


def add_driver(db, row) -> None:
    """One more driver, after the ones the master holds."""
    from app.services.eee_taxi_drivers import DRIVERS
    seed_drivers(db, [*DRIVERS.read(db), row])


def seed_vehicles(db, rows) -> None:
    """The vehicle master holds these cabs and no others (dicts or ``VehicleRow``s)."""
    from app.services.eee_taxi_vehicles import VEHICLES, VehicleRow, VehicleRows
    checked = VehicleRows(rows=[row if isinstance(row, VehicleRow) else VehicleRow(**row) for row in rows]).rows
    VEHICLES.write(db, VEHICLES.read(db), checked, "test")
