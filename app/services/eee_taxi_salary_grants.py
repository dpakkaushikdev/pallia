"""HR grants of the attendance incentive (EEE-Taxi -> HR -> Salary; the user, 9 Dec 2026).

A driver who fell short of the days to work (24 or 25 of 26, say) but did what HR asks of him can be granted the
month's attendance incentive by HR, on HR's own judgment, with a remark. The grant is kept by month and driver,
apart from Truein: the sheet is read again from Truein until the month is submitted, and the grant stays. The
quality incentive then follows its own rules (no challan, no penalty). Granting needs the ``eee_hr`` permission;
a submitted month cannot be granted in or withdrawn from (an admin reopens it first).
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import EeeTaxiSalaryAdjustment, EeeTaxiSalaryDepartment, EeeTaxiSalaryGrant, EeeTaxiSalaryHold
from app.services.eee_taxi_mis import id_key
from app.utils.clock import utcnow


def grants_by_driver(db: Session, month: str) -> dict[str, dict]:
    """The month's grants, by the driver's Truein ID (``id_key``)."""
    return {id_key(row.truein_id): {"remark": row.remark, "by": row.granted_by, "at": row.granted_at.isoformat(timespec="minutes")}
            for row in db.query(EeeTaxiSalaryGrant).filter_by(month=month)}


def _find(db: Session, month: str, truein_id: str) -> EeeTaxiSalaryGrant | None:
    key = id_key(truein_id)
    return next((row for row in db.query(EeeTaxiSalaryGrant).filter_by(month=month) if id_key(row.truein_id) == key), None)


def grant(db: Session, month: str, truein_id: str, remark: str, by: str) -> EeeTaxiSalaryGrant:
    """Grant (or change the remark of a grant). The caller checks the month and commits."""
    remark = " ".join(remark.split())
    if len(remark) < 5:
        raise ValueError("Write why the incentive is granted: everyone sees the remark.")
    row = _find(db, month, truein_id)
    if row is None:
        row = EeeTaxiSalaryGrant(month=month, truein_id=truein_id.strip())
        db.add(row)
    row.remark, row.granted_by, row.granted_at = remark[:500], by, utcnow()
    db.flush()
    return row


def withdraw(db: Session, month: str, truein_id: str) -> bool:
    row = _find(db, month, truein_id)
    if row is None:
        return False
    db.delete(row)
    db.flush()
    return True


# ---- HR's adjustment of the final salary (the user, 9 Dec 2026) ----
# Plus or minus rupees on a driver's Net pay for the month, with a remark everyone sees. One a driver a month,
# changed or removed until the month is submitted; kept apart from Truein like a grant.

MAX_ADJUSTMENT = 200_000
MAX_HOLD = 1_000_000


def adjustments_by_driver(db: Session, month: str) -> dict[str, dict]:
    return {id_key(row.truein_id): {"amount": row.amount, "remark": row.remark, "by": row.adjusted_by,
                                    "at": row.adjusted_at.isoformat(timespec="minutes")}
            for row in db.query(EeeTaxiSalaryAdjustment).filter_by(month=month)}


def _find_adjustment(db: Session, month: str, truein_id: str) -> EeeTaxiSalaryAdjustment | None:
    key = id_key(truein_id)
    return next((row for row in db.query(EeeTaxiSalaryAdjustment).filter_by(month=month) if id_key(row.truein_id) == key), None)


def adjust(db: Session, month: str, truein_id: str, amount: int, remark: str, by: str) -> EeeTaxiSalaryAdjustment:
    """Set the driver's adjustment for the month (the caller checks the month and commits)."""
    remark = " ".join(remark.split())
    if amount == 0:
        raise ValueError("Enter the adjustment: a plus amount to pay more, a minus amount to take off.")
    if abs(amount) > MAX_ADJUSTMENT:
        raise ValueError(f"An adjustment cannot be more than {MAX_ADJUSTMENT:,} either way.")
    if len(remark) < 5:
        raise ValueError("Write why the salary is adjusted: everyone sees the remark.")
    row = _find_adjustment(db, month, truein_id)
    if row is None:
        row = EeeTaxiSalaryAdjustment(month=month, truein_id=truein_id.strip())
        db.add(row)
    row.amount, row.remark, row.adjusted_by, row.adjusted_at = amount, remark[:500], by, utcnow()
    db.flush()
    return row


def remove_adjustment(db: Session, month: str, truein_id: str) -> bool:
    row = _find_adjustment(db, month, truein_id)
    if row is None:
        return False
    db.delete(row)
    db.flush()
    return True


# ---- rupees of the Net pay held back (the user, 28 Dec 2026) ----
# The rest is paid with the month; what is held stays due once the month is submitted, and is paid any day after.

def holds_by_driver(db: Session, month: str) -> dict[str, dict]:
    return {id_key(row.truein_id): {"amount": row.amount, "remark": row.remark, "by": row.held_by, "at": row.held_at.isoformat(timespec="minutes")}
            for row in db.query(EeeTaxiSalaryHold).filter_by(month=month)}


def _find_hold(db: Session, month: str, truein_id: str) -> EeeTaxiSalaryHold | None:
    key = id_key(truein_id)
    return next((row for row in db.query(EeeTaxiSalaryHold).filter_by(month=month) if id_key(row.truein_id) == key), None)


def hold(db: Session, month: str, truein_id: str, amount: int, remark: str, by: str) -> None:
    """Hold rupees of the driver's Net pay, or change what is held (the caller checks the month and commits)."""
    remark = " ".join(remark.split())
    if not 0 < amount <= MAX_HOLD:
        raise ValueError("Enter the amount to hold, in whole rupees.")
    if len(remark) < 5:
        raise ValueError("Write why the salary is held.")
    row = _find_hold(db, month, truein_id)
    if row is None:
        row = EeeTaxiSalaryHold(month=month, truein_id=truein_id.strip())
        db.add(row)
    row.amount, row.remark, row.held_by, row.held_at = amount, remark[:500], by, utcnow()
    db.flush()


def release(db: Session, month: str, truein_id: str) -> bool:
    row = _find_hold(db, month, truein_id)
    if row is None:
        return False
    db.delete(row)
    db.flush()
    return True


# ---- the department a driver had that month (the user, 28 Dec 2026) ----
# Truein keeps today's department alone. HR sets the month's own on a driver it has moved since; clearing it goes back to Truein's.

def departments_by_driver(db: Session, month: str) -> dict[str, dict]:
    return {id_key(row.truein_id): {"department": row.department, "by": row.set_by} for row in db.query(EeeTaxiSalaryDepartment).filter_by(month=month)}


def set_department(db: Session, month: str, truein_id: str, department: str, by: str) -> None:
    """``department`` empty: as Truein has it. The caller checks the month and commits."""
    key, department = id_key(truein_id), " ".join(department.split())[:60]
    row = next((one for one in db.query(EeeTaxiSalaryDepartment).filter_by(month=month) if id_key(one.truein_id) == key), None)
    if not department:
        if row is not None:
            db.delete(row)
        return
    if row is None:
        row = EeeTaxiSalaryDepartment(month=month, truein_id=truein_id.strip())
        db.add(row)
    row.department, row.set_by, row.set_at = department, by, utcnow()
