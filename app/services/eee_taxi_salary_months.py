"""Submitted salary months (EEE-Taxi -> HR -> Salary -> Submit salary).

Until HR submits a month, its salary sheet is worked out live from Truein each time. Submitting keeps the sheet
as it stands, with the proof of payment, so attendance changed in Truein afterwards no longer moves the salary,
and takes the month's challans from the drivers (``eee_taxi_challans.mark_debited``). Only an admin can reopen a
submitted month: it is kept for the record as "reopened" and its challans are given back.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from app.models import EeeTaxiSalaryMonth
from app.services.eee_taxi_challans import mark_debited, undo_debited

SUBMITTED, REOPENED = "submitted", "reopened"


def submitted(db: Session, month: str) -> EeeTaxiSalaryMonth | None:
    return db.query(EeeTaxiSalaryMonth).filter(EeeTaxiSalaryMonth.month == month, EeeTaxiSalaryMonth.status == SUBMITTED).first()


def locked_months(db: Session) -> set[str]:
    """The months whose salary is submitted: a challan's debit month can no longer be set to one of them."""
    return {month for (month,) in db.query(EeeTaxiSalaryMonth.month).filter(EeeTaxiSalaryMonth.status == SUBMITTED)}


def debited_challan_ids(sheet: dict) -> list[str]:
    """The challans the sheet takes from a driver's pay: those of drivers who are paid (a total), not of drivers
    with no salary from us (Daily Rental, staff)."""
    return [challan["id"] for row in sheet["rows"] if row.get("total") is not None for challan in row.get("challan_debits", [])]


def info(record: EeeTaxiSalaryMonth | None) -> dict | None:
    if record is None:
        return None
    return {"id": record.id, "month": record.month, "submitted_by": record.submitted_by,
            "submitted_at": record.submitted_at.isoformat(timespec="minutes"), "net_pay": record.net_pay,
            "challan_debit": record.challan_debit, "proof": {"name": record.proof_name, "type": record.proof_type}}


def submit(db: Session, record: EeeTaxiSalaryMonth, sheet: dict) -> int:
    """Keep the sheet on ``record`` (its id and proof already set) and debit the month's challans. The caller
    commits. Returns how many challans were debited."""
    record.sheet = {**sheet, "submission": None}
    record.net_pay = int(sheet["totals"].get("net_pay") or 0)
    record.challan_debit = int(sheet["totals"].get("challan_debit") or 0)
    db.add(record)
    db.flush()
    return mark_debited(db, debited_challan_ids(sheet), record.id, record.submitted_by)


def reopen(db: Session, record: EeeTaxiSalaryMonth, reason: str, admin: str) -> int:
    """Reopen a submitted month (the caller commits). Returns how many challans were given back."""
    record.status, record.reopened_by, record.reopened_at, record.reopen_reason = REOPENED, admin, datetime.utcnow(), reason
    return undo_debited(db, record.id, admin)
