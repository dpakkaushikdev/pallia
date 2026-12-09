"""HR grants of the attendance incentive (EEE-Taxi -> HR -> Salary; the user, 9 Dec 2026).

A driver who fell short of the days to work (24 or 25 of 26, say) but did what HR asks of him can be granted the
month's attendance incentive by HR, on HR's own judgment, with a remark. The grant is kept by month and driver,
apart from Truein: the sheet is read again from Truein until the month is submitted, and the grant stays. The
quality incentive then follows its own rules (no challan, no penalty). Granting needs the ``eee_hr`` permission;
a submitted month cannot be granted in or withdrawn from (an admin reopens it first).
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from app.models import EeeTaxiSalaryGrant
from app.services.eee_taxi_mis import id_key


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
    row.remark, row.granted_by, row.granted_at = remark[:500], by, datetime.utcnow()
    db.flush()
    return row


def withdraw(db: Session, month: str, truein_id: str) -> bool:
    row = _find(db, month, truein_id)
    if row is None:
        return False
    db.delete(row)
    db.flush()
    return True
