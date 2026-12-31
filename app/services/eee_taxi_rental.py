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
from app.models import EeeTaxiRentalPast as Past
from app.services.eee_taxi_cash_pending import is_rental
from app.services.eee_taxi_cost_centres import normalize_vehicle_no
from app.services.eee_taxi_drivers import DriverRow
from app.services.eee_taxi_mis import id_key
from app.services.eee_taxi_mis_query import ist_today
from app.services.eee_taxi_vehicles import get_vehicle_rows
from app.utils.clock import utcnow

MAX_DEPOSIT = 1_000_000
DAILY_RENT = 1500                      # the rent a day a rental driver pays in Cash Collection (the user, 29 Dec 2026)
MODES = ("Cash", "Online")             # how the security deposit was paid
# Who pays for the cab's charging (the user, 30 Dec 2026): we do, or the driver himself, who then pays a lower rent.
CHARGING = {"us": "By us", "driver": "By the driver"}
# A rental driver is to drive 26 days of a 30-day month and 27 of a 31-day one: four days off a month (the user,
# 30 Dec 2026). The rent due is the working days of the days he had a cab, never every day.
OFF_DAYS_A_MONTH = 4
ASSIGNED, CHANGED, RELEASED, DEACTIVATED = "Assigned", "Changed cab", "Released by hand", "Driver deactivated in Truein"
# The deposit given back ends the rental (the user, 29 Dec 2026): the cab comes back that day and no rent is due after it.
REFUNDED = "Deposit refunded"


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
    # Left out (the Driver master's own form), each keeps what is saved.
    deposit_mode: str | None = Field(default=None, max_length=10)
    daily_rent: int | None = Field(default=None, ge=0, le=100_000)
    charging_by: str | None = Field(default=None, max_length=10)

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
                "deposit_mode": "", "deposit_by": "", "daily_rent": DAILY_RENT, "charging_by": "us", "state": "new", "updated_by": None, "updated_at": None}
    return {"deposit_amount": record.deposit_amount, "deposit_paid_on": record.deposit_paid_on.isoformat() if record.deposit_paid_on else None,
            "deposit_note": record.deposit_note, "has_proof": bool(record.proof_name), "proof_name": record.proof_name,
            "vehicle_no": record.vehicle_no, "assigned_on": record.assigned_on.isoformat() if record.assigned_on else None,
            "refund_amount": record.refund_amount or 0, "refunded_on": record.refunded_on.isoformat() if record.refunded_on else None,
            "refund_note": record.refund_note or "", "held": (record.deposit_amount or 0) - (record.refund_amount or 0),
            "deposit_mode": record.deposit_mode or "", "deposit_by": record.deposit_by or "",
            "state": "ended" if record.refunded_on else ("on" if record.deposit_amount or record.vehicle_no else "new"),
            "daily_rent": DAILY_RENT if record.daily_rent is None else record.daily_rent, "charging_by": record.charging_by or "us",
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


def save(db: Session, driver: DriverRow, data: RentalIn, editor: str, by_name: str = "") -> Rental:
    """Keep a rental driver's deposit and cab. The cab must be in the vehicle master and with nobody else; a
    Deactive driver gets no cab; an empty cab releases the one he has. Every change of cab is kept as a spell."""
    key = id_key(driver.truein_id)
    if not key:
        raise ValueError(f"{driver.name} has no Truein ID.")
    record = record_of(db, key)
    # Only a Daily Rental driver starts a rental or holds a cab. One HR has since moved to another department still
    # gives his cab back and takes his refund: until 31 Dec 2026 that was refused too, and the cab stayed with him.
    ending = record is not None and (not data.vehicle_no or bool(data.refunded_on))
    if not is_rental(driver) and not ending:
        raise ValueError(f"{driver.name} is not a Daily Rental driver in Truein (department: {driver.department or 'not set'}).")
    if data.deposit_amount and data.deposit_paid_on is None:
        raise ValueError("Enter the day the security deposit was paid.")
    if data.charging_by and data.charging_by not in CHARGING:
        raise ValueError("The charging is paid by us or by the driver.")
    if data.deposit_mode and data.deposit_mode not in MODES:
        raise ValueError("The deposit was paid in cash or online.")
    if data.deposit_paid_on and data.deposit_paid_on > ist_today():
        raise ValueError("The deposit's date cannot be in the future.")
    if data.refund_amount and data.refunded_on is None:
        raise ValueError("Enter the day the deposit was refunded.")
    if data.refund_amount > data.deposit_amount:
        raise ValueError(f"The refund ({data.refund_amount:,}) cannot be more than the deposit ({data.deposit_amount:,}).")
    if data.refunded_on and (data.refunded_on > ist_today() or (data.deposit_paid_on and data.refunded_on < data.deposit_paid_on)):
        raise ValueError("The refund's date cannot be in the future or before the deposit was paid.")
    vehicle = data.vehicle_no
    if data.refunded_on and vehicle:
        vehicle = ""        # refunded: out of rental mode, the cab is given back on the refund's day
    if vehicle:
        if driver.status == "Deactive":
            raise ValueError(f"{driver.name} is Deactive in Truein: a cab cannot be assigned to him.")
        plates = {normalize_vehicle_no(row.vehicle_no) for row in get_vehicle_rows(db)}
        if vehicle not in plates:
            raise ValueError(f"{vehicle} is not in the vehicle master.")
        other = by_vehicle(db).get(vehicle)
        if other is not None and other.driver_key != key:
            raise ValueError(f"{vehicle} is with {other.driver_name} ({other.driver_id}) since {other.assigned_on:%d %b %Y}. Release it there first.")
    # He is back: a new deposit, the ended rental kept as it was. The same deposit sent with its refund emptied is not
    # a return: it is a refund typed by mistake and taken back, and the record simply loses the refund.
    same_deposit = record is not None and (record.deposit_amount or 0, record.deposit_paid_on) == (data.deposit_amount, data.deposit_paid_on)
    if record is not None and record.refunded_on and not data.refunded_on and data.deposit_amount and not same_deposit:
        _start_again(db, record, editor)
    mode = (record.deposit_mode or "" if record else "") if data.deposit_mode is None else data.deposit_mode
    rent = ((record.daily_rent if record and record.daily_rent is not None else DAILY_RENT) if data.daily_rent is None else data.daily_rent)
    if record is None:
        record = Rental(driver_key=key, driver_id=driver.truein_id, driver_name=driver.name, created_by=editor)
        db.add(record)
    record.driver_id, record.driver_name = driver.truein_id, driver.name
    # Who entered the deposit is whoever saves it when its amount, day or mode changes; never typed.
    if (record.deposit_amount or 0, record.deposit_paid_on, record.deposit_mode or "") != (data.deposit_amount, data.deposit_paid_on, mode) \
            or (data.deposit_amount and not record.deposit_by):
        record.deposit_by = (by_name or editor)[:120] if data.deposit_amount else ""
    record.deposit_mode, record.daily_rent = mode, rent
    if data.charging_by:
        record.charging_by = data.charging_by
    record.deposit_amount, record.deposit_paid_on, record.deposit_note = data.deposit_amount, data.deposit_paid_on, data.deposit_note
    record.refund_amount, record.refunded_on, record.refund_note = data.refund_amount, data.refunded_on, data.refund_note
    today = ist_today()
    had = record.vehicle_no or ""
    if had != vehicle:
        on = data.assigned_on or today
        # The forms open with the day he got the cab he has. Sent back unchanged with another cab, or none, it is not
        # the day of the change: taken as that, it cut the old cab's spell down to its first day and lost every day
        # of rent he was due for it.
        if had and record.assigned_on and on <= record.assigned_on:
            on = today
        if had and not vehicle and data.refunded_on:
            on = data.refunded_on
        if had:
            _close(db, record, on, CHANGED if vehicle else (REFUNDED if data.refunded_on else RELEASED), editor)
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


def _start_again(db: Session, record: Rental, editor: str) -> None:
    """A driver whose deposit was refunded comes back (the user, 29 Dec 2026): the ended rental, its proof and its
    two khata lines are kept as a past rental, and the record starts empty for the new deposit and cab."""
    from app.models import EeeTaxiKhataEntry as KhataEntry
    from app.services.eee_taxi_khata import DEPOSIT, REFUND

    past = Past(driver_key=record.driver_key, driver_id=record.driver_id, driver_name=record.driver_name,
                deposit_amount=record.deposit_amount or 0, deposit_paid_on=record.deposit_paid_on, deposit_mode=record.deposit_mode or "",
                deposit_by=record.deposit_by or "", deposit_note=record.deposit_note or "", proof_name=record.proof_name,
                proof_type=record.proof_type, proof_key=record.proof_key, proof_data=record.proof_data,
                refund_amount=record.refund_amount or 0, refunded_on=record.refunded_on, refund_note=record.refund_note or "",
                daily_rent=DAILY_RENT if record.daily_rent is None else record.daily_rent, created_by=editor)
    db.add(past)
    db.flush()
    db.query(KhataEntry).filter(KhataEntry.ref_type.in_((DEPOSIT, REFUND)), KhataEntry.ref_id == record.id) \
        .update({KhataEntry.ref_id: past.id}, synchronize_session=False)
    record.deposit_amount, record.deposit_paid_on, record.deposit_note, record.deposit_mode, record.deposit_by = 0, None, "", "", ""
    record.proof_name = record.proof_type = record.proof_key = None
    record.proof_data = None
    record.refund_amount, record.refunded_on, record.refund_note = 0, None, ""
    db.flush()


def past_rentals(db: Session, driver_key: str) -> list[dict]:
    """The driver's rentals that ended before this one, newest first."""
    return [{"deposit_amount": p.deposit_amount, "deposit_paid_on": p.deposit_paid_on.isoformat() if p.deposit_paid_on else None,
             "deposit_mode": p.deposit_mode, "refund_amount": p.refund_amount, "refunded_on": p.refunded_on.isoformat() if p.refunded_on else None,
             "refund_note": p.refund_note, "kept": p.deposit_amount - p.refund_amount}
            for p in db.query(Past).filter(Past.driver_key == driver_key).order_by(Past.refunded_on.desc(), Past.created_at.desc())]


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


# ---- Operations -> Rental: the page and its report (the user, 29 Dec 2026) ----

def _days_held(spells: list[Assignment], start: date, end: date) -> list[tuple[str, date, date]]:
    """Each cab and the days of the period it was with the driver (a spell's last day counts)."""
    out = []
    for spell in spells:
        first, last = max(spell.from_date, start), min(spell.to_date or end, end)
        if first <= last:
            out.append((spell.vehicle_no, first, last))
    return out


def working_days(days: set[date]) -> int:
    """Of the days he had a cab, how many he is to work: each month's share of its working days (a 30-day month 26, a
    31-day one 27), rounded down, month by month. 21 to 30 December, ten days, is 10 x 27/31 = 8.7, so 8."""
    import calendar
    by_month: dict[tuple[int, int], int] = {}
    for day in days:
        by_month[(day.year, day.month)] = by_month.get((day.year, day.month), 0) + 1
    total = 0
    for (year, month), count in by_month.items():
        length = calendar.monthrange(year, month)[1]
        total += count * (length - OFF_DAYS_A_MONTH) // length
    return total


def _uber_online(db: Session, start: date, end: date) -> dict[str, float]:
    """Each driver's Uber money paid online over the days (the user, 30 Dec 2026): his Uber rows of the MIS, the day's
    earnings (Trip Fare) less the cash the riders paid him (Cash to be Collected, Uber's own Cash Collected). Only shown
    on Rental; Cash Pending is not touched."""
    from app.models import EeeTaxiMisTrip as Trip
    from app.services.eee_taxi_earnings import number
    from app.services.eee_taxi_mis_query import field

    found: dict[str, float] = {}
    for typed, fare, cash in db.query(field("driver_id"), field("trip_fare"), field("cash_to_receive")).filter(
            Trip.company_name == "Uber", Trip.trip_date >= start, Trip.trip_date <= end):
        key = id_key(typed or "")
        if key:
            found[key] = found.get(key, 0.0) + number(fare) - number(cash)
    return found


def report(db: Session, drivers: list[DriverRow], start: date, end: date) -> list[dict]:
    """A line a rental driver for the period: the days he had a cab, the rent those days come to at his daily rent,
    the rent he handed in (Cash Collection, Daily Rental), the km his cab ran while with him (the trackers), what he
    earned on the trips in the MIS (we take the rent alone: it is to see how he is doing), and the maintenance: the job
    cards of his cab opened while he had it and the maintenance debits against him."""
    from datetime import datetime, time, timedelta
    from sqlalchemy import func

    from app.models import EeeTaxiCashCollection as Collection
    from app.models import EeeTaxiDriverEntry as Entry
    from app.models import EeeTaxiJobCard as Job
    from app.services.eee_taxi_driver_sync import IST_OFFSET
    from app.models import EeeTaxiVehicleDay as Day
    from app.services.eee_taxi_mis_query import fare_by_driver

    rows = records(db)
    keys = {id_key(d.truein_id): d for d in drivers if is_rental(d) or id_key(d.truein_id) in rows}
    spells: dict[str, list[Assignment]] = {}
    for spell in db.query(Assignment).filter(Assignment.from_date <= end):
        if spell.to_date is None or spell.to_date >= start:
            spells.setdefault(spell.driver_key, []).append(spell)
    lo, hi = datetime.combine(start, time.min), datetime.combine(end, time.max)
    rent: dict[str, int] = {}
    for driver_id, cash, online in db.query(Collection.driver_id, func.sum(Collection.rental_cash), func.sum(Collection.rental_online)) \
            .filter(Collection.collected_at >= lo, Collection.collected_at <= hi).group_by(Collection.driver_id):
        key = id_key(driver_id or "")
        rent[key] = rent.get(key, 0) + int(cash or 0) + int(online or 0)
    debits: dict[str, int] = {}
    for driver_id, amount in db.query(Entry.driver_id, func.sum(Entry.amount)).filter(
            Entry.section == "maintenance", Entry.amount_type == "Debit", Entry.entry_at >= lo, Entry.entry_at <= hi).group_by(Entry.driver_id):
        key = id_key(driver_id or "")
        debits[key] = debits.get(key, 0) + int(amount or 0)
    fares = fare_by_driver(db, start, end)
    uber_online = _uber_online(db, start, end)
    out = []
    for key in sorted(set(keys) | {k for k in spells if k in rows}, key=lambda k: (keys[k].name if k in keys else rows[k].driver_name).lower()):
        driver, record = keys.get(key), rows.get(key)
        held = _days_held(spells.get(key, []), start, end)
        # A day is counted once: a cab changed, or a rental ended and begun again, on the same day is one day of rent.
        with_cab = {first + timedelta(days=n) for _, first, last in held for n in range((last - first).days + 1)}
        days, ideal = len(with_cab), working_days(with_cab)
        daily = DAILY_RENT if record is None or record.daily_rent is None else record.daily_rent
        km, jobs, job_cost = 0.0, 0, 0.0
        for cab, first, last in held:
            km += float(db.query(func.coalesce(func.sum(Day.distance_km), 0)).filter(Day.vehicle_no == cab, Day.day >= first, Day.day <= last).scalar() or 0)
            for job in db.query(Job).filter(Job.vehicle_no == cab, Job.opened_at >= datetime.combine(first, time.min) - IST_OFFSET,
                                            Job.opened_at <= datetime.combine(last, time.max) - IST_OFFSET):
                jobs += 1
                job_cost += float(job.cost_total or 0)
        fare = fares.get(key) or {}
        due, paid = daily * ideal, rent.get(key, 0)   # the rent of his working days: less than that is a loss
        out.append({"truein_id": driver.truein_id if driver else (record.driver_id if record else key),
                    "name": driver.name if driver else (record.driver_name if record else key),
                    "status": driver.status if driver else "", "cabs": sorted({cab for cab, _, _ in held}),
                    "vehicle_no": record.vehicle_no if record else None, "days": days, "ideal_days": ideal, "daily_rent": daily,
                    "charging_by": (record.charging_by or "us") if record else "us",
                    "rent_due": due, "rent_paid": paid, "rent_short": due - paid, "km": round(km, 1),
                    "revenue": round(float(fare.get("fare") or 0), 2), "trips": int(fare.get("trips") or 0),
                    "jobs": jobs, "job_cost": round(job_cost, 2), "maint_debits": debits.get(key, 0),
                    "uber_online": round(uber_online.get(key, 0.0), 2)})
    return out


def driver_days(db: Session, driver: DriverRow, start: date, end: date) -> dict:
    """One rental driver's period day by day, for his calendar: the days he had a cab and the rent he handed in on each
    (Cash Collection's Daily Rental, cash + online, by the day it was handed in); with his cab spells and the job cards
    of his cab while he had it."""
    from datetime import datetime, time, timedelta

    from app.models import EeeTaxiCashCollection as Collection
    from app.models import EeeTaxiJobCard as Job
    from app.services.eee_taxi_driver_sync import IST_OFFSET

    key = id_key(driver.truein_id)
    spells = [s for s in db.query(Assignment).filter(Assignment.driver_key == key, Assignment.from_date <= end)
              if s.to_date is None or s.to_date >= start]
    held = _days_held(spells, start, end)
    with_cab = set()
    for _, first, last in held:
        day = first
        while day <= last:
            with_cab.add(day)
            day += timedelta(days=1)
    paid: dict[date, int] = {}
    for at, who, cash, online in db.query(Collection.collected_at, Collection.driver_id, Collection.rental_cash, Collection.rental_online).filter(
            Collection.collected_at >= datetime.combine(start, time.min), Collection.collected_at <= datetime.combine(end, time.max)):
        amount = int(cash or 0) + int(online or 0)
        if amount and id_key(who or "") == key:
            paid[at.date()] = paid.get(at.date(), 0) + amount
    jobs = []
    for cab, first, last in held:
        for job in db.query(Job).filter(Job.vehicle_no == cab, Job.opened_at >= datetime.combine(first, time.min) - IST_OFFSET,
                                        Job.opened_at <= datetime.combine(last, time.max) - IST_OFFSET).order_by(Job.opened_at):
            jobs.append({"number": job.number, "vehicle_no": cab, "opened_at": (job.opened_at + IST_OFFSET).date().isoformat(),
                         "complaint": job.complaint or "", "status": job.status, "cost": float(job.cost_total or 0)})
    days, day = [], start
    while day <= end:
        days.append({"day": day.isoformat(), "cab": day in with_cab, "paid": paid.get(day, 0)})
        day += timedelta(days=1)
    return {"days": days, "history": history(db, key), "jobs": jobs, "past": past_rentals(db, key)}

