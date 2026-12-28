"""Submitted salary months (EEE-Taxi -> HR -> Salary -> Submit salary).

Until HR submits a month, its salary sheet is worked out live from Truein each time. Submitting keeps the sheet
as it stands, with the proof of payment, so attendance changed in Truein afterwards no longer moves the salary,
takes the month's challans from the drivers (``eee_taxi_challans.mark_debited``) and settles the month's debit
credit entries (``eee_taxi_driver_entries.mark_settled``). A driver whose pay came out below nothing is left owing it, as
one Recoverable entry, which comes off the next salary he has, and what was not paid of a salary stays due (``eee_taxi_salary_payments``). Only an admin can reopen a submitted month: it is
kept for the record as "reopened" and its challans and entries are given back.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import EeeTaxiSalaryMonth
from app.services.eee_taxi_challans import mark_debited, undo_debited
from app.services.eee_taxi_driver_entries import TO_RECOVER, mark_settled, recovered_since, undo_recovered, undo_settled
from app.services.eee_taxi_salary_payments import recoverables, take_recoverables, undo_recoverables
from app.services.eee_taxi_notifications import month_text
from app.utils.clock import utcnow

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


def settled_entry_ids(sheet: dict) -> list[str]:
    """The debit credit entries the sheet takes from or pays to a driver: those on the row of a driver who is paid."""
    return [entry["id"] for row in sheet["rows"] if row.get("total") is not None for entry in row.get("driver_entries", [])]


def recoverable_entry_ids(sheet: dict) -> list[str]:
    """The month's entries that reached nobody's pay (the driver has no salary from us, or is not on the sheet):
    they are still to be recovered from the driver."""
    return list((sheet.get("entries_left") or {}).get("ids", []))


def info(record: EeeTaxiSalaryMonth | None) -> dict | None:
    if record is None:
        return None
    return {"id": record.id, "month": record.month, "submitted_by": record.submitted_by,
            "submitted_at": record.submitted_at.isoformat(timespec="minutes"), "net_pay": record.net_pay,
            "challan_debit": record.challan_debit, "proof": {"name": record.proof_name, "type": record.proof_type}}


def submit(db: Session, record: EeeTaxiSalaryMonth, sheet: dict) -> tuple[int, int, int]:
    """Keep the sheet (``eee_taxi_salary_payments.settle``) on ``record`` (its id and proof already set), debit the month's
    challans and settle its debit credit entries. The caller commits. Returns how many challans were debited, how many
    entries went on a pay, and how many are left to recover, a pay below nothing among them."""
    record.sheet = {**sheet, "submission": None}
    record.net_pay = int(sheet["totals"].get("net_pay") or 0)
    record.challan_debit = int(sheet["totals"].get("challan_debit") or 0)
    record.due_total = int(sheet["totals"].get("salary_due") or 0)
    db.add(record)
    db.flush()
    taken, over = take_recoverables(db, record, sheet)
    return (mark_debited(db, debited_challan_ids(sheet), record.id, record.submitted_by),
            mark_settled(db, settled_entry_ids(sheet), record.id, record.submitted_by) + taken,
            mark_settled(db, recoverable_entry_ids(sheet), record.id, record.submitted_by, TO_RECOVER) + recoverables(db, record, sheet) + over)


def reopen(db: Session, record: EeeTaxiSalaryMonth, reason: str, admin: str) -> tuple[int, int]:
    """Reopen a submitted month (the caller commits). Returns how many challans and entries were given back. Raises
    ``ValueError`` when a later salary has taken what this one left to recover: that one is reopened first."""
    since = recovered_since(db, record.id)
    if since:
        raise ValueError(f"The {month_text(since)} salary has taken what this month left to recover. Reopen {month_text(since)} first.")
    record.status, record.reopened_by, record.reopened_at, record.reopen_reason = REOPENED, admin, utcnow(), reason
    undo_recoverables(db, record.id)
    return undo_debited(db, record.id, admin), undo_settled(db, record.id, admin) + undo_recovered(db, record.month, admin)
