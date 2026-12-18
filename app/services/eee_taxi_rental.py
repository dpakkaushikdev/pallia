"""Daily Rental drivers: the security deposit and the cab assigned (the user, 15 Dec 2026).

A Daily Rental driver (his department in Truein) runs our cab on rent. He gives a **security deposit** (amount,
the day it was paid, the proof of payment as a photo or PDF) and is **assigned one cab** from the vehicle master.
A cab is with one rental driver at a time. When Truein deactivates the driver, the cab is **released by itself**
on the next sync (``release_deactivated``), so it is free or can go to another rental driver; it can also be
released or changed by hand. Every spell of a cab with a driver is kept (``eee_taxi_rental_assignments``).

Shown and changed from Masters -> Driver master (the driver's details pop-up); the right is Edit on the Driver
master page, without the masters password (the master's own rows are Truein's and stay password-guarded).
"""
from __future__ import annotations

from datetime import date

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session

from app.models import EeeTaxiRentalAssignment as Assignment
from app.models import EeeTaxiRentalDriver as Rental
from app.services.eee_taxi_cash_pending import is_rental
from app.services.eee_taxi_cost_centres import normalize_vehicle_no
from app.services.eee_taxi_drivers import DriverRow
from app.services.eee_taxi_mis import id_key
from app.services.eee_taxi_mis_query import ist_today
from app.services.eee_taxi_vehicles import get_vehicle_rows
from app.utils.clock import utcnow

MAX_DEPOSIT = 1_000_000
ASSIGNED, CHANGED, RELEASED, DEACTIVATED = "Assigned", "Changed cab", "Released by hand", "Driver deactivated in Truein"


class RentalIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    deposit_amount: int = Field(default=0, ge=0, le=MAX_DEPOSIT)
    deposit_paid_on: date | None = None
    deposit_note: str = Field(default="", max_length=200)
    vehicle_no: str = Field(default="", max_length=20)   # "" releases the cab
    assigned_on: date | None = None
    # The deposit given back when the driver leaves (the user, 15 Dec 2026).
    refund_amount: int = Field(default=0, ge=0, le=MAX_DEPOSIT)
    refunded_on: date | None = None
    refund_note: str = Field(default="", max_length=200)

    @field_validator("vehicle_no")
    @classmethod
    def a_plate(cls, value: str) -> str:
        return normalize_vehicle_no(value)

    @field_validator("deposit_note", "refund_note")
    @classmethod
    def one_line(cls, value: str) -> str:
        return " ".join(value.split())


def record_of(db: Session, driver_key: str) -> Rental | None:
    return db.query(Rental).filter(Rental.driver_key == driver_key).first() if driver_key else None


def records(db: Session) -> dict[str, Rental]:
    """Every rental record, by the key of the driver's Truein ID."""
    return {record.driver_key: record for record in db.query(Rental)}


def current_vehicles(db: Session) -> dict[str, str]:
    """The cab each rental driver has now, by the key of his Truein ID (for Cash Collection's Daily Rental cab)."""
    return {record.driver_key: record.vehicle_no for record in db.query(Rental).filter(Rental.vehicle_no.isnot(None))}


def by_vehicle(db: Session) -> dict[str, Rental]:
    """The rental driver each cab is with now, by plate."""
    return {record.vehicle_no: record for record in db.query(Rental).filter(Rental.vehicle_no.isnot(None))}


def summary(record: Rental | None) -> dict:
    if record is None:
        return {"deposit_amount": 0, "deposit_paid_on": None, "deposit_note": "", "has_proof": False, "proof_name": None,
                "vehicle_no": None, "assigned_on": None, "refund_amount": 0, "refunded_on": None, "refund_note": "", "held": 0,
                "updated_by": None, "updated_at": None}
    return {"deposit_amount": record.deposit_amount, "deposit_paid_on": record.deposit_paid_on.isoformat() if record.deposit_paid_on else None,
            "deposit_note": record.deposit_note, "has_proof": bool(record.proof_name), "proof_name": record.proof_name,
            "vehicle_no": record.vehicle_no, "assigned_on": record.assigned_on.isoformat() if record.assigned_on else None,
            "refund_amount": record.refund_amount or 0, "refunded_on": record.refunded_on.isoformat() if record.refunded_on else None,
            "refund_note": record.refund_note or "", "held": (record.deposit_amount or 0) - (record.refund_amount or 0),
            "updated_by": record.updated_by or record.created_by, "updated_at": record.updated_at.isoformat() + "Z" if record.updated_at else None}


def history(db: Session, driver_key: str) -> list[dict]:
    spells = db.query(Assignment).filter(Assignment.driver_key == driver_key).order_by(Assignment.from_date.desc(), Assignment.created_at.desc())
    return [{"vehicle_no": spell.vehicle_no, "from_date": spell.from_date.isoformat(), "to_date": spell.to_date.isoformat() if spell.to_date else None,
             "reason": spell.reason, "by": spell.closed_by or spell.created_by} for spell in spells]


def response(db: Session, driver: DriverRow, record: Rental | None) -> dict:
    return {"driver": {"driver_id": driver.driver_id, "truein_id": driver.truein_id, "name": driver.name, "status": driver.status,
                       "department": driver.department, "is_rental": is_rental(driver)},
            **summary(record), "history": history(db, id_key(driver.truein_id))}


def _open_spell(db: Session, driver_key: str) -> Assignment | None:
    return db.query(Assignment).filter(Assignment.driver_key == driver_key, Assignment.to_date.is_(None)).first()


def _close(db: Session, record: Rental, on: date, reason: str, editor: str) -> None:
    spell = _open_spell(db, record.driver_key)
    if spell is not None:
        spell.to_date = max(on, spell.from_date)
        spell.reason = reason
        spell.closed_by = editor


def save(db: Session, driver: DriverRow, data: RentalIn, editor: str) -> Rental:
    """Keep a rental driver's deposit and cab. The cab must be in the vehicle master and with nobody else; a
    Deactive driver gets no cab; an empty cab releases the one he has. Every change of cab is kept as a spell."""
    if not is_rental(driver):
        raise ValueError(f"{driver.name} is not a Daily Rental driver in Truein (department: {driver.department or 'not set'}).")
    key = id_key(driver.truein_id)
    if not key:
        raise ValueError(f"{driver.name} has no Truein ID.")
    if data.deposit_amount and data.deposit_paid_on is None:
        raise ValueError("Enter the day the security deposit was paid.")
    if data.deposit_paid_on and data.deposit_paid_on > ist_today():
        raise ValueError("The deposit's date cannot be in the future.")
    if data.refund_amount and data.refunded_on is None:
        raise ValueError("Enter the day the deposit was refunded.")
    if data.refund_amount > data.deposit_amount:
        raise ValueError(f"The refund ({data.refund_amount:,}) cannot be more than the deposit ({data.deposit_amount:,}).")
    if data.refunded_on and (data.refunded_on > ist_today() or (data.deposit_paid_on and data.refunded_on < data.deposit_paid_on)):
        raise ValueError("The refund's date cannot be in the future or before the deposit was paid.")
    vehicle = data.vehicle_no
    if vehicle:
        if driver.status == "Deactive":
            raise ValueError(f"{driver.name} is Deactive in Truein: a cab cannot be assigned to him.")
        plates = {normalize_vehicle_no(row.vehicle_no) for row in get_vehicle_rows(db)}
        if vehicle not in plates:
            raise ValueError(f"{vehicle} is not in the vehicle master.")
        other = by_vehicle(db).get(vehicle)
        if other is not None and other.driver_key != key:
            raise ValueError(f"{vehicle} is with {other.driver_name} ({other.driver_id}) since {other.assigned_on:%d %b %Y}. Release it there first.")
    record = record_of(db, key)
    if record is None:
        record = Rental(driver_key=key, driver_id=driver.truein_id, driver_name=driver.name, created_by=editor)
        db.add(record)
    record.driver_id, record.driver_name = driver.truein_id, driver.name
    record.deposit_amount, record.deposit_paid_on, record.deposit_note = data.deposit_amount, data.deposit_paid_on, data.deposit_note
    record.refund_amount, record.refunded_on, record.refund_note = data.refund_amount, data.refunded_on, data.refund_note
    today = ist_today()
    had = record.vehicle_no or ""
    if had != vehicle:
        on = data.assigned_on or today
        if had:
            _close(db, record, on, CHANGED if vehicle else RELEASED, editor)
        record.vehicle_no = vehicle or None
        record.assigned_on = on if vehicle else None
        if vehicle:
            db.add(Assignment(driver_key=key, driver_id=driver.truein_id, driver_name=driver.name, vehicle_no=vehicle,
                              from_date=on, reason="", created_by=editor))
    elif vehicle and data.assigned_on and data.assigned_on != record.assigned_on:
        record.assigned_on = data.assigned_on   # the date was put right
        spell = _open_spell(db, key)
        if spell is not None:
            spell.from_date = data.assigned_on
    record.updated_by, record.updated_at = editor, utcnow()
    db.flush()
    # The deposit and its refund are cash in and cash out of the khata book (app/services/eee_taxi_khata.py).
    from app.services.eee_taxi_khata import post_rental
    post_rental(db, record, editor)
    return record


def release_deactivated(db: Session, drivers: list[DriverRow], editor: str = "Truein sync") -> int:
    """After a Truein sync: a cab with a driver who is now Deactive (or gone from Truein) is released, so it is
    free or can go to another rental driver. Returns how many cabs were released."""
    alive = {id_key(driver.truein_id) for driver in drivers if driver.status != "Deactive"}
    released = 0
    for record in db.query(Rental).filter(Rental.vehicle_no.isnot(None)):
        if record.driver_key in alive:
            continue
        _close(db, record, ist_today(), DEACTIVATED, editor)
        record.vehicle_no, record.assigned_on = None, None
        record.updated_by, record.updated_at = editor, utcnow()
        released += 1
    db.flush()
    return released
