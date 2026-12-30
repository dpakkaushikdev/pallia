"""Operations -> Rental (the user, 29 Dec 2026): the Daily Rental drivers, their security deposit and cab, and the
report of their rent, km, revenue and maintenance. The record is ``app.services.eee_taxi_rental``'s, the same one the
Driver master's details show."""
from datetime import date
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.uploads import need_upload
from app.database import get_db
from app.models import User
from app.services import eee_taxi_rental as rental
from app.services import file_store
from app.services.auth import require_permission
from app.services.eee_taxi_cash_pending import is_rental
from app.services.eee_taxi_drivers import DriverRow, get_driver_rows
from app.services.eee_taxi_files import proof_bytes
from app.services.eee_taxi_hiring import photo_ids
from app.services.eee_taxi_mis import id_key
from app.services.eee_taxi_mis_query import ist_today
from app.services.eee_taxi_vehicles import get_vehicle_rows
from app.utils.clock import utcnow

router = APIRouter(prefix="/api/eee-taxi/rental", tags=["eee-taxi-rental"])
_eee_user = require_permission("eee_taxi")
MAX_DAYS = 400


def _driver(db: Session, driver_id: str) -> DriverRow:
    row = next((row for row in get_driver_rows(db) if row.driver_id == driver_id), None)
    if row is None:
        raise HTTPException(404, "No such driver in the driver master.")
    return row


def _page(db: Session) -> dict:
    """Every Daily Rental driver who is Active or has a record, with it; the cabs and who has each."""
    drivers, rows, photos = get_driver_rows(db), rental.records(db), photo_ids(db)
    held = rental.by_vehicle(db)
    out = []
    for driver in drivers:
        key = id_key(driver.truein_id)
        if not key or not ((is_rental(driver) and driver.status != "Deactive") or key in rows):
            continue
        out.append({"driver_id": driver.driver_id, "truein_id": driver.truein_id, "name": driver.name, "status": driver.status,
                    "mobile": driver.mobile, "department": driver.department, "is_rental": is_rental(driver),
                    "photo": photos.get(key), **rental.summary(rows.get(key))})
    cabs = [{"vehicle_no": row.vehicle_no, "make": row.make,
             "with": held[row.vehicle_no].driver_name if row.vehicle_no in held else ""} for row in get_vehicle_rows(db)]
    return {"drivers": out, "cabs": cabs, "today": ist_today().isoformat(), "daily_rent": rental.DAILY_RENT, "modes": list(rental.MODES), "charging": rental.CHARGING}


def _period(date_from: date | None, date_to: date | None) -> tuple[date, date]:
    today = ist_today()
    start, end = date_from or today.replace(day=1), date_to or today
    if end < start:
        raise HTTPException(400, "The To date is before the From date.")
    if (end - start).days > MAX_DAYS:
        raise HTTPException(400, f"Ask for {MAX_DAYS} days at most.")
    return start, end


@router.get("")
def page(date_from: date | None = None, date_to: date | None = None, _: User = Depends(_eee_user),
         db: Session = Depends(get_db, scope="function")):
    """The page in one request: the drivers and cabs, and each driver's rent, km, earnings and repairs over the period
    (this month so far when no dates are given)."""
    start, end = _period(date_from, date_to)
    out = _page(db)
    out.update(report=rental.report(db, get_driver_rows(db), start, end), date_from=start.isoformat(), date_to=end.isoformat())
    return out


@router.get("/attendance")
def attendance(date_from: date | None = None, date_to: date | None = None, _: User = Depends(_eee_user),
               db: Session = Depends(get_db, scope="function")):
    """The days each driver was present in Truein over the period, by Truein ID (the user, 30 Dec 2026: "attendance days").
    A request of its own that gives its database session back first, so a slow Truein never holds a connection or the page; it is
    asked 31 days at a time and added up. ``available`` is False with the reason when Truein cannot be read."""
    from datetime import timedelta

    from loguru import logger

    from app.services import truein
    from app.services.eee_taxi_earnings import number

    start, end = _period(date_from, date_to)
    db.close()   # the sign-in's session is given back before Truein is asked: nothing here reads the database
    if not truein.has_timesheet_keys():
        return {"available": False, "reason": "Truein's attendance keys are not set.", "days": {}}
    found: dict[str, float] = {}
    first = start
    try:
        while first <= end:
            last = min(end, first + timedelta(days=truein.SUMMARY_MAX_DAYS - 1))
            best: dict[str, float] = {}
            for row in truein.fetch_timesheet_summary(first, last):
                key = id_key(str(row.get("emp_id") or ""))
                if key:
                    best[key] = max(best.get(key, 0.0), number(row.get("present_days")))
            for key, present in best.items():
                found[key] = found.get(key, 0.0) + present
            first = last + timedelta(days=1)
    except Exception as exc:   # Truein down, slow or refusing: the page still shows, the column says so
        logger.warning("Rental: Truein could not be read: {}", exc)
        return {"available": False, "reason": f"Truein could not be read: {exc}", "days": {}}
    return {"available": True, "reason": "", "days": found}


@router.get("/{driver_id}/days")
def days(driver_id: str, date_from: date | None = None, date_to: date | None = None, _: User = Depends(_eee_user),
         db: Session = Depends(get_db, scope="function")):
    """One driver's calendar for the period: the days he had a cab and the rent handed in each day."""
    start, end = _period(date_from, date_to)
    return rental.driver_days(db, _driver(db, driver_id), start, end)


@router.put("/{driver_id}")
def save(driver_id: str, body: rental.RentalIn, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """A driver on rental: his deposit (amount, day, cash or online), the cab and the day's rent. An empty cab releases it."""
    driver = _driver(db, driver_id)
    try:
        rental.save(db, driver, body, user.email, user.full_name or user.email)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return _page(db)


class RefundIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    refund_amount: int = Field(ge=0, le=rental.MAX_DEPOSIT)
    refunded_on: date
    refund_note: str = Field(default="", max_length=200)


@router.post("/{driver_id}/refund")
def refund(driver_id: str, body: RefundIn, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """The deposit given back: the rental ends, the cab is free from that day and no rent is due after it. What was
    kept back (a damage, rent not paid) is the deposit less the refund, and the note says why."""
    driver = _driver(db, driver_id)
    record = rental.record_of(db, id_key(driver.truein_id))
    if record is None or not record.deposit_amount:
        raise HTTPException(400, f"{driver.name} has no deposit to refund.")
    if record.refunded_on:
        raise HTTPException(400, f"The deposit of {driver.name} was refunded on {record.refunded_on:%d %b %Y}.")
    now = rental.summary(record)
    data = rental.RentalIn(deposit_amount=now["deposit_amount"], deposit_paid_on=record.deposit_paid_on, deposit_note=now["deposit_note"],
                           deposit_mode=now["deposit_mode"] or None, vehicle_no="", assigned_on=record.assigned_on,
                           refund_amount=body.refund_amount, refunded_on=body.refunded_on, refund_note=body.refund_note)
    try:
        rental.save(db, driver, data, user.email, user.full_name or user.email)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return _page(db)


@router.post("/{driver_id}/proof")
def proof_upload(driver_id: str, proof: UploadFile = File(...), user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """The proof of payment of the deposit, a photo or PDF."""
    driver = _driver(db, driver_id)
    record = rental.record_of(db, id_key(driver.truein_id))
    if record is None:
        raise HTTPException(400, "Save the deposit first, then attach its proof.")
    kept = need_upload(proof, "Attach the proof of payment: a PDF or a photo.", what="The proof", fallback=f"deposit-{driver.driver_id}")
    stale = kept.store(record, "rental-deposits")
    record.updated_by, record.updated_at = user.email, utcnow()
    db.commit()
    file_store.delete(stale)
    return _page(db)


@router.get("/{driver_id}/proof")
def proof(driver_id: str, inline: bool = False, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    driver = _driver(db, driver_id)
    record = rental.record_of(db, id_key(driver.truein_id))
    if record is None or not record.proof_name:
        raise HTTPException(404, "No proof of the deposit is attached.")
    return Response(proof_bytes(record), media_type=record.proof_type or "application/octet-stream", headers={
        "Content-Disposition": f"{'inline' if inline else 'attachment'}; filename*=UTF-8''{quote(record.proof_name, safe='')}",
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.get("/report")
def report(date_from: date, date_to: date, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    if date_to < date_from:
        raise HTTPException(400, "The To date is before the From date.")
    if (date_to - date_from).days > MAX_DAYS:
        raise HTTPException(400, f"Ask for {MAX_DAYS} days at most.")
    return {"rows": rental.report(db, get_driver_rows(db), date_from, date_to),
            "date_from": date_from.isoformat(), "date_to": date_to.isoformat()}
