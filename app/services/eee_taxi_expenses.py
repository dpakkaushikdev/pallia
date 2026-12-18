"""Branch expenses, cleared by the accounts side (EEE-Taxi -> Accounts -> Branch expenses; the user, 18 Dec 2026:
"build branch expense link with accounts, account manager will clear the expense bills accounts manager will get
notification for the expenses and will allow").

* A branch user enters an expense with its bill (AppSheet's "Branch Expense": date, branch, expense type,
  maintenance type, amount, bill date, GST or non-GST, the bill, a remark). It starts **pending**.
* Every user who may clear it (Edit on Accounts, Khata book: the accounts side) gets a notification.
* **Approving** posts the cash out of the khata book (``eee_taxi_khata.post_expense``) and tells the one who
  entered it; **rejecting** keeps it with the reason and tells them too. A pending one can still be changed or
  removed; an approved one is the khata's and stays.
* The expense types are a list on the master, edited by an admin from the page (nothing fixed in code; the
  tuple below only seeds a new one).
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.models import EeeTaxiBranchExpense as Expense
from app.models import EeeTaxiExpenseTypes, User
from app.services import eee_rights
from app.services import eee_taxi_khata as khata
from app.services import eee_taxi_notifications as notes
from app.services.eee_taxi_driver_entries import BRANCHES
from app.services.eee_taxi_mis_query import ist_today
from app.services.eee_user_groups import rights_for
from app.utils.clock import utcnow

PENDING, APPROVED, REJECTED = "pending", "approved", "rejected"
STATUSES = (PENDING, APPROVED, REJECTED)
# AppSheet's kinds, the seed of the list on the master.
DEFAULT_TYPES = ("Toll & Parking", "Staff Welfare", "Office Maintenance", "Employee Conveyance", "Driver Advance",
                 "Spare Parts", "Breakdown Reimbursement", "Others")
BRANCHES_HERE = (*BRANCHES, "Maintenance")      # AppSheet books the workshop's spending under a branch of its own
BILL_TYPES = ("NON-GST", "GST")
MAX_AMOUNT = 10_000_000
MAX_TYPES = 40
CLEARS = ("accounts.khata",)                     # the page whose Edit right clears an expense


class ExpenseIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    expense_date: date
    branch: str = Field(min_length=1, max_length=40)
    expense_type: str = Field(min_length=1, max_length=60)
    maintenance_type: str = Field(default="", max_length=60)
    amount: int = Field(ge=1, le=MAX_AMOUNT)
    bill_date: Optional[date] = None
    bill_type: str = Field(default="", max_length=10)
    remarks: str = Field(default="", max_length=300)


class DecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    note: str = Field(default="", max_length=300)


def types(db: Session) -> list[str]:
    row = db.get(EeeTaxiExpenseTypes, 1)
    if row is None or not row.names:
        return list(DEFAULT_TYPES)
    return [str(name) for name in row.names]


def set_types(db: Session, names: list[str], editor: str) -> list[str]:
    """The list as typed, one a line: blanks and repeats dropped, at least one kept. The caller commits."""
    seen, kept = set(), []
    for name in names:
        clean = " ".join(str(name or "").split())[:60]
        if clean and clean.lower() not in seen:
            seen.add(clean.lower())
            kept.append(clean)
    if not kept:
        raise ValueError("Keep at least one expense type.")
    if len(kept) > MAX_TYPES:
        raise ValueError(f"At most {MAX_TYPES} expense types.")
    row = db.get(EeeTaxiExpenseTypes, 1)
    if row is None:
        row = EeeTaxiExpenseTypes(id=1)
        db.add(row)
    row.names, row.updated_by = kept, editor
    db.flush()
    return kept


def _check(db: Session, data: ExpenseIn) -> None:
    if data.expense_date > ist_today():
        raise ValueError("The date cannot be in the future.")
    if data.branch not in BRANCHES_HERE:
        raise ValueError("Pick the branch from the list.")
    if data.expense_type not in types(db):
        raise ValueError("Pick what the expense was for from the list (an admin adds a kind from the page's menu).")
    if data.bill_type and data.bill_type not in BILL_TYPES:
        raise ValueError("The bill is GST or NON-GST.")
    if data.bill_date and data.bill_date > ist_today():
        raise ValueError("The bill date cannot be in the future.")


def _fill(expense: Expense, data: ExpenseIn) -> None:
    for field in ("expense_date", "branch", "expense_type", "maintenance_type", "amount", "bill_date", "bill_type", "remarks"):
        setattr(expense, field, getattr(data, field))


def add(db: Session, data: ExpenseIn, editor: str) -> Expense:
    _check(db, data)
    expense = Expense(status=PENDING, entered_by=editor)
    _fill(expense, data)
    db.add(expense)
    db.flush()
    return expense


def update(db: Session, expense: Expense, data: ExpenseIn, editor: str) -> Expense:
    if expense.status != PENDING:
        raise ValueError(f"This expense is {expense.status}: it cannot be changed any more.")
    _check(db, data)
    _fill(expense, data)
    expense.updated_by = editor
    return expense


def remove(db: Session, expense: Expense) -> list[str]:
    """Returns the storage key of its bill, to delete once the change is committed."""
    if expense.status == APPROVED:
        raise ValueError("This expense is approved and in the khata book: it stays.")
    keys = [expense.proof_key] if expense.proof_key else []
    db.delete(expense)
    db.flush()
    return keys


def approvers(db: Session) -> list[User]:
    """The accounts side: every active office account with Edit on the Khata book."""
    found = []
    for user in db.query(User).filter(User.is_active.is_(True)).all():
        if user.driver_id:
            continue
        if eee_rights.allowed(rights_for(db, user), CLEARS, eee_rights.EDIT):
            found.append(user)
    return found


def _rupees(amount: int) -> str:
    return f"Rs {amount:,}"


def announce(db: Session, expense: Expense) -> int:
    """Tells the accounts side a new expense is waiting. Returns how many were told."""
    told = 0
    for user in approvers(db):
        if user.email == expense.entered_by:
            continue
        notes.notify_user(db, user.id, "expense", f"Expense to clear: {_rupees(expense.amount)} {expense.expense_type}",
                          f"{expense.branch}, {expense.expense_date:%d %b %Y}, entered by {expense.entered_by}"
                          + (f". {expense.remarks}" if expense.remarks else ""), expense.id)
        told += 1
    return told


def _tell_entrant(db: Session, expense: Expense, title: str, text: str) -> None:
    user = db.query(User).filter(User.email == expense.entered_by).first()
    if user is not None and user.id != getattr(expense, "_by_id", None):
        notes.notify_user(db, user.id, "expense_decision", title, text, expense.id)


def approve(db: Session, expense: Expense, approver: User) -> Expense:
    if expense.status == APPROVED:
        raise ValueError("This expense is already approved.")
    line = khata.post_expense(db, expense, approver.email)       # ValueError when the khata has no opening yet
    expense.status, expense.khata_id = APPROVED, line.id
    expense.decided_by, expense.decided_at, expense.decision_note = approver.email, utcnow(), ""
    expense._by_id = approver.id
    _tell_entrant(db, expense, f"Expense cleared: {_rupees(expense.amount)} {expense.expense_type}",
                  f"Approved by {approver.full_name or approver.email} and taken out of the khata book.")
    return expense


def reject(db: Session, expense: Expense, approver: User, note: str) -> Expense:
    if expense.status == APPROVED:
        raise ValueError("This expense is approved and in the khata book: it cannot be rejected now.")
    if not note.strip():
        raise ValueError("Say why it is rejected.")
    expense.status, expense.khata_id = REJECTED, None
    expense.decided_by, expense.decided_at, expense.decision_note = approver.email, utcnow(), note.strip()
    expense._by_id = approver.id
    _tell_entrant(db, expense, f"Expense rejected: {_rupees(expense.amount)} {expense.expense_type}",
                  f"{approver.full_name or approver.email}: {note.strip()}")
    return expense


def response(expense: Expense) -> dict:
    return {
        "id": expense.id, "expense_date": expense.expense_date.isoformat(), "branch": expense.branch,
        "expense_type": expense.expense_type, "maintenance_type": expense.maintenance_type, "amount": expense.amount,
        "bill_date": expense.bill_date.isoformat() if expense.bill_date else None, "bill_type": expense.bill_type,
        "remarks": expense.remarks, "has_bill": bool(expense.proof_name), "bill_name": expense.proof_name,
        "appsheet_bill": bool(expense.appsheet_bill), "status": expense.status, "entered_by": expense.entered_by,
        "created_at": expense.created_at.isoformat(timespec="minutes") + "Z" if expense.created_at else None,
        "decided_by": expense.decided_by, "decided_at": expense.decided_at.isoformat(timespec="minutes") + "Z" if expense.decided_at else None,
        "decision_note": expense.decision_note, "khata_id": expense.khata_id, "source": expense.source,
    }


def page(db: Session, month: str | None = None, branch: str = "", status: str = "") -> dict:
    """The month's expenses (pending ones of any month always), newest first, with the cards and the lists."""
    this_month = month or ist_today().isoformat()[:7]
    rows = db.query(Expense).order_by(Expense.expense_date.desc(), Expense.created_at.desc()).all()
    in_month = [row for row in rows if row.expense_date.isoformat().startswith(this_month)]
    pending = [row for row in rows if row.status == PENDING]
    by_type: dict[str, int] = defaultdict(int)
    for row in in_month:
        if row.status == APPROVED:
            by_type[row.expense_type] += row.amount
    shown = [row for row in rows if row.status == PENDING or row.expense_date.isoformat().startswith(this_month)]
    if branch:
        shown = [row for row in shown if row.branch == branch]
    if status:
        shown = [row for row in shown if row.status == status]
    return {
        "month": this_month,
        "cards": {
            "pending": len(pending), "pending_amount": sum(row.amount for row in pending),
            "approved": sum(1 for row in in_month if row.status == APPROVED),
            "approved_amount": sum(row.amount for row in in_month if row.status == APPROVED),
            "rejected": sum(1 for row in in_month if row.status == REJECTED),
            "entries": len(in_month), "amount": sum(row.amount for row in in_month if row.status != REJECTED),
            "by_type": sorted(by_type.items(), key=lambda item: -item[1])[:5],
        },
        "expenses": [response(row) for row in shown],
        "lookups": {"types": types(db), "branches": list(BRANCHES_HERE), "bill_types": list(BILL_TYPES), "statuses": list(STATUSES)},
        "khata_open": khata.opening_entry(db) is not None,
    }


# -- AppSheet's "Branch Expense" (scripts/load_branch_expenses.py) --------------------------------------------------
def import_rows(db: Session, rows: list[dict]) -> dict:
    """Rows read from the sheet, each with the fields of ``Expense`` and a ``source_id``: they were cleared in
    AppSheet, so they come in approved as history, with no khata line (the khata's opening already holds the cash
    as of its day). Known by the ID; run again it updates a row not changed here and never removes."""
    known = {row.source_id: row for row in db.query(Expense).filter(Expense.source == "appsheet").all()}
    report = {"added": 0, "updated": 0, "same": 0, "left_alone": 0}
    for row in rows:
        expense = known.get(row["source_id"])
        if expense is None:
            db.add(Expense(source="appsheet", status=APPROVED, appsheet_bill=True, **row))
            report["added"] += 1
            continue
        if expense.updated_by or expense.decided_by:
            report["left_alone"] += 1
            continue
        changed = False
        for field, value in row.items():
            if getattr(expense, field) != value:
                setattr(expense, field, value)
                changed = True
        report["updated" if changed else "same"] += 1
    db.flush()
    return report
