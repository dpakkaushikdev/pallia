"""The Expense Book (EEE-Taxi -> Accounts; the user, 18 Dec 2026: "account manager will clear the expense bills accounts
manager will get notification for the expenses and will allow"; 28 Dec 2026: "there will be two ways for expense cash,
Account Pay, cash will be debited from cash in hand and Account pay will be paid by account, each will be approved by
account manager").

* A branch enters an expense with its bill: a sub-category of the Expense master, the amount, and how it is paid. It
  waits as **pending** and the accounts manager is told.
* **Cash**, approved, goes out of the khata book (``eee_taxi_khata.post_expense``) on the expense's date. One dated
  before the khata's opening posts nothing: the cash counted that day had already gone down by it.
* **Account Pay**, approved, is still **to pay** until the accounts side marks it paid, with the day and the reference
  of the bank or UPI. It never touches the cash in hand.
* **Rejecting** keeps it with the reason. Whoever entered it is told each time.
* Every expense has its bill attached and every payment its proof. Who approves, and who may change what is kept, is
  ``eee_taxi_approvals``: whoever entered it corrects it while it waits, and the super admin. An approved one
  is neither changed nor deleted by anybody.
"""
from __future__ import annotations

from datetime import date
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.models import EeeTaxiBranchExpense as Expense
from app.models import User
from app.services import eee_taxi_approvals as approvals
from app.services import eee_taxi_expense_master as master
from app.services import eee_taxi_khata as khata
from app.services.eee_taxi_cash_requests import PaidIn
from app.services.eee_taxi_driver_entries import BRANCHES
from app.services.eee_taxi_mis_query import ist_today
from app.utils.clock import utcnow

PENDING, APPROVED, REJECTED = "pending", "approved", "rejected"
CASH, ACCOUNT = "cash", "account"
PAY_MODES = {CASH: "Cash", ACCOUNT: "Account Pay"}
# Approved, from the account, and not paid yet.
TO_PAY = (Expense.status == APPROVED, Expense.pay_mode == ACCOUNT, Expense.paid_on.is_(None))
BRANCHES_HERE = (*BRANCHES, "Maintenance")      # AppSheet books the workshop's spending under a branch of its own
BILL_TYPES = ("NON-GST", "GST")
MAX_AMOUNT = 10_000_000
SEES_CASH = ("accounts.khata",)                  # the page whose figure the cash in hand is
# A line another page posted (eee_taxi_expense_links): an advance of Driver Debit Credit, a paid Uniform & Kit bill.
# Its bill is the origin's own evidence, and it changes only where it came from.
ORIGINS = {"advance": "Driver Debit Credit", "kit_bill": "Uniform & Kit"}
# Whose cash a line is: the cash in hand, or the maintenance cash of whoever holds it (eee_taxi_approvals.wallet_of).
WALLETS = {khata.CASH: "Cash in hand", khata.MAINT: "Maintenance cash"}


class ExpenseIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    expense_date: date
    branch: str = Field(min_length=1, max_length=40)
    heading: str = Field(default="", max_length=20)          # its category; the sub-category is one of its own
    expense_type: str = Field(min_length=1, max_length=60)
    maintenance_type: str = Field(default="", max_length=60)
    amount: int = Field(ge=1, le=MAX_AMOUNT)
    bill_date: Optional[date] = None
    bill_type: str = Field(default="", max_length=10)
    remarks: str = Field(default="", max_length=300)
    pay_mode: str = Field(default="", max_length=10)
    pay_to: str = Field(default="", max_length=160)


class DecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    note: str = Field(default="", max_length=300)


class ApproveIn(DecisionIn):
    heading: str = Field(default="", max_length=20)        # what it was for, picked while approving when it has no category
    expense_type: str = Field(default="", max_length=60)


class Payment:
    """The proof of an Account Pay on its expense, under the names the file code reads and writes on any row (proof_*)."""

    def __init__(self, expense: Expense) -> None:
        self.__dict__["expense"] = expense

    def __getattr__(self, name: str):
        return getattr(self.expense, f"pay_{name}" if name.startswith("proof_") else name)

    def __setattr__(self, name: str, value) -> None:
        setattr(self.expense, f"pay_{name}", value)


def _head(db: Session, heading: str, name: str, kept: tuple[str, str] = ("", "")):
    """The sub-category picked, of the category picked. ``kept`` is what the expense already has, which stays allowed
    when it has been switched off since."""
    if heading and heading not in master.HEADINGS or not heading and name and db.query(master.Head).filter_by(name=name).count() > 1:
        raise ValueError(f"Choose the category: {' or '.join(master.HEADINGS.values())}.")
    head = master.find(db, name, heading) if name else None
    if head is None or not (head.active or (head.heading, head.name) == kept):
        raise ValueError("Choose the sub-category from the list: it is kept on the Expense master.")
    return head


def _check(db: Session, data: ExpenseIn, kept: tuple[str, str] = ("", "")) -> str:
    """Refuses what cannot be entered; gives the category."""
    if data.expense_date > ist_today():
        raise ValueError("The date cannot be in the future.")
    if data.branch not in BRANCHES_HERE:
        raise ValueError("Pick the branch from the list.")
    head = _head(db, data.heading, data.expense_type, kept)
    if data.pay_mode not in PAY_MODES:
        raise ValueError("Say how it is paid: Cash or Account Pay.")
    if data.pay_mode == ACCOUNT and not data.pay_to:
        raise ValueError("Account Pay needs who is to be paid, with their account or UPI.")
    if data.bill_type and data.bill_type not in BILL_TYPES:
        raise ValueError("The bill is GST or NON-GST.")
    if data.bill_date and data.bill_date > ist_today():
        raise ValueError("The bill date cannot be in the future.")
    data.expense_type = head.name
    if data.pay_mode == CASH:
        data.pay_to = ""
    return head.heading


def _fill(expense: Expense, data: ExpenseIn, heading: str) -> None:
    for field in ("expense_date", "branch", "expense_type", "maintenance_type", "amount", "bill_date", "bill_type", "remarks",
                  "pay_mode", "pay_to"):
        setattr(expense, field, getattr(data, field))
    expense.heading = heading


def add(db: Session, data: ExpenseIn, editor: str) -> Expense:
    """A new expense stands in the book of whoever entered it: the maintenance cash's for its holder, else the cash in hand's."""
    heading = _check(db, data)
    expense = Expense(status=PENDING, entered_by=editor, wallet=approvals.wallet_of(db, editor))
    _fill(expense, data, heading)
    db.add(expense)
    db.flush()
    return expense


def update(db: Session, expense: Expense, data: ExpenseIn, user: User) -> Expense:
    if not approvals.is_super(user) and expense.entered_by.lower() != user.email.lower():
        raise PermissionError("Only whoever entered it, or the super admin, changes an expense.")
    if expense.status != PENDING:
        raise ValueError(f"This expense is {expense.status}: it cannot be changed any more.")
    _fill(expense, data, _check(db, data, (expense.heading, expense.expense_type)))
    expense.updated_by = user.email
    return expense


def remove(db: Session, expense: Expense) -> list[str]:
    """The super admin's, with its files, and only while it is not approved: an approved one is the record of money spent
    (the user, 28 Dec 2026: "the only option to delete should be from backend database after approval"). Returns the
    storage keys to delete once the change is committed."""
    if expense.status == APPROVED:
        raise ValueError("This expense is approved: it cannot be deleted.")
    keys = [key for key in (expense.proof_key, expense.pay_proof_key) if key]
    db.delete(expense)
    db.flush()
    return keys


def _rupees(amount: int) -> str:
    return f"Rs {amount:,}"


def announce(db: Session, expense: Expense) -> int:
    """Tells the accounts manager a new expense is waiting. Returns how many were told."""
    return approvals.tell_approvers(
        db, expense.entered_by, "expense", f"Expense to approve: {_rupees(expense.amount)} {expense.expense_type}",
        f"{PAY_MODES[expense.pay_mode]}. {expense.branch}, {expense.expense_date:%d %b %Y}, entered by {expense.entered_by}"
        + (f". {expense.remarks}" if expense.remarks else ""), expense.id)


def _tell_entrant(db: Session, expense: Expense, by: User, title: str, text: str) -> None:
    approvals.tell(db, expense.entered_by, by, "expense_decision", title, text, expense.id)


def approve(db: Session, expense: Expense, approver: User, heading: str = "", expense_type: str = "") -> Expense:
    """An expense entered under a name the master does not have ("Others") is given its sub-category here, picked
    from the master, and needs no Edit first (the user, 28 Dec 2026: "why i cant approve these older entries")."""
    approvals.check(db, approver, expense.entered_by, "You entered this expense")
    if expense.status == APPROVED:
        raise ValueError("This expense is already approved.")
    if expense.status == REJECTED:
        raise ValueError("This expense was rejected. Refresh the page; a new expense is entered in its place.")
    if not expense.heading:
        head = _head(db, heading, expense_type)
        expense.expense_type, expense.heading, expense.updated_by = head.name, head.heading, approver.email
    if not (expense.proof_name or expense.appsheet_bill):
        raise ValueError(f"There is no bill on it: {expense.entered_by} attaches it with Edit first.")
    line, how = None, f"To be paid from the account to {expense.pay_to}."
    if expense.pay_mode == CASH:
        wallet = expense.wallet or khata.CASH
        name, start = WALLETS.get(wallet, WALLETS[khata.CASH]).lower(), khata.started_on(db, wallet)
        if start is None:
            raise ValueError("Set the khata's opening balance first: the expense goes out of the cash in hand." if wallet == khata.CASH else
                             "The maintenance cash has not begun: set its opening balance or load it first, as the expense goes out of it.")
        if expense.expense_date >= start:
            line = khata.post_expense(db, expense, approver.email, master.HEADINGS[expense.heading])
        how = f"Taken out of the {name}." if line else f"Spent before the {name} began, so it stays as it is."
    expense.status, expense.khata_id = APPROVED, line.id if line else None
    expense.decided_by, expense.decided_at, expense.decision_note = approver.email, utcnow(), ""
    _tell_entrant(db, expense, approver, f"Expense approved: {_rupees(expense.amount)} {expense.expense_type}",
                  f"Approved by {approver.full_name or approver.email}. {how}")
    return expense


def mark_paid(db: Session, expense: Expense, data: PaidIn, payer: User) -> Expense:
    """An approved Account Pay, paid: the day, and the proof the caller attaches. Pressed again, it corrects them."""
    if not approvals.may_approve(db, payer):
        raise PermissionError("Only the accounts manager approves and pays.")
    if expense.pay_mode != ACCOUNT:
        raise ValueError("This expense is cash: it is not paid from the account.")
    if expense.status != APPROVED:
        raise ValueError("It is paid once it is approved.")
    if data.paid_on > ist_today():
        raise ValueError("The day it was paid cannot be in the future.")
    first = expense.paid_on is None
    expense.paid_on, expense.paid_ref, expense.paid_by = data.paid_on, data.paid_ref, payer.email
    if first:
        _tell_entrant(db, expense, payer, f"Expense paid: {_rupees(expense.amount)} {expense.expense_type}",
                      f"Paid to {expense.pay_to} on {expense.paid_on:%d %b %Y}" + (f", reference {expense.paid_ref}." if expense.paid_ref else "."))
    return expense


def reject(db: Session, expense: Expense, approver: User, note: str) -> Expense:
    approvals.check(db, approver, expense.entered_by, "You entered this expense")
    if expense.status == APPROVED:
        raise ValueError("This expense is approved: it cannot be rejected now.")
    if expense.status == REJECTED:
        raise ValueError("This expense is already rejected.")
    if not note.strip():
        raise ValueError("Say why it is rejected.")
    expense.status, expense.khata_id = REJECTED, None
    expense.decided_by, expense.decided_at, expense.decision_note = approver.email, utcnow(), note.strip()
    _tell_entrant(db, expense, approver, f"Expense rejected: {_rupees(expense.amount)} {expense.expense_type}",
                  f"{approver.full_name or approver.email}: {note.strip()}")
    return expense


def response(expense: Expense) -> dict:
    return {
        "id": expense.id, "expense_date": expense.expense_date.isoformat(), "branch": expense.branch,
        "heading": expense.heading, "expense_type": expense.expense_type, "maintenance_type": expense.maintenance_type, "amount": expense.amount,
        "bill_date": expense.bill_date.isoformat() if expense.bill_date else None, "bill_type": expense.bill_type,
        "remarks": expense.remarks, "has_bill": bool(expense.proof_name) or expense.source in ORIGINS, "bill_name": expense.proof_name,
        "origin": ORIGINS.get(expense.source, ""),
        "appsheet_bill": bool(expense.appsheet_bill), "status": expense.status, "entered_by": expense.entered_by,
        "pay_mode": expense.pay_mode, "pay_to": expense.pay_to, "paid_on": expense.paid_on.isoformat() if expense.paid_on else None,
        "paid_ref": expense.paid_ref, "paid_by": expense.paid_by, "pay_proof": expense.pay_proof_name,
        "created_at": expense.created_at.isoformat(timespec="minutes") + "Z" if expense.created_at else None,
        "decided_by": expense.decided_by, "decided_at": expense.decided_at.isoformat(timespec="minutes") + "Z" if expense.decided_at else None,
        "decision_note": expense.decision_note, "khata_id": expense.khata_id, "source": expense.source,
        "wallet": expense.wallet or "",
    }


def _month(month: str) -> tuple[date, date]:
    year, number = int(month[:4]), int(month[5:])
    return date(year, number, 1), date(year + number // 12, number % 12 + 1, 1)


def _split(rows: list[Expense]) -> dict:
    return {"total": sum(row.amount for row in rows), "entries": len(rows),
            **{mode: sum(row.amount for row in rows if row.pay_mode == mode) for mode in PAY_MODES}}


def _cards(rows: list[Expense], first: date, after: date) -> dict:
    pending = [row for row in rows if row.status == PENDING]
    to_pay = [row for row in rows if row.status == APPROVED and row.pay_mode == ACCOUNT and row.paid_on is None]
    spent = [row for row in rows if row.status == APPROVED and first <= row.expense_date < after]
    return {"pending": _split(pending), "to_pay": _split(to_pay),
            **{key: _split([row for row in spent if row.heading == key]) for key in (*master.HEADINGS, "")}}


def _origins(db: Session, rows: list[Expense]) -> dict[str, dict]:
    """Where a line another page posted is found there: an advance's driver and the month it is entered in."""
    from app.models import EeeTaxiDriverEntry as Entry
    ids = [row.source_id for row in rows if row.source == "advance" and row.source_id]
    if not ids:
        return {}
    return {entry_id: {"driver": driver_id or "", "name": name or "", "month": at.strftime("%Y-%m")}
            for entry_id, driver_id, name, at in db.query(Entry.id, Entry.driver_id, Entry.driver_name, Entry.entry_at).filter(Entry.id.in_(ids))}


def page(db: Session, month: str | None = None, sees_cash: bool = False, mine: str = "") -> dict:
    """The month's expenses, with whatever still waits for approval or payment of any month, newest first. The cash in
    hand and the maintenance cash are the khata's figures, for whoever may see that page. ``mine`` is the wallet of
    whoever asks: the book opens on their own cash."""
    this_month = month or ist_today().isoformat()[:7]
    first, after = _month(this_month)
    rows = db.query(Expense).filter(or_(Expense.status == PENDING, and_(*TO_PAY), and_(Expense.expense_date >= first, Expense.expense_date < after))) \
        .order_by(Expense.expense_date.desc(), Expense.created_at.desc()).all()
    opening, origins = khata.opening_entry(db), _origins(db, rows)
    maint_from = khata.started_on(db, khata.MAINT)
    return {
        "month": this_month,
        "cards": _cards(rows, first, after),
        # The same figures of one cash alone, for the page's own switch between the two.
        "cards_by_wallet": {wallet: _cards([row for row in rows if (row.wallet or "") == wallet], first, after) for wallet in WALLETS},
        "wallets": WALLETS, "mine": mine if mine in WALLETS else "",
        "expenses": [{**response(row), "origin_at": origins.get(row.source_id) if row.source == "advance" else None} for row in rows],
        "lookups": {"heads": master.offered(db), "headings": master.HEADINGS, "pay_modes": PAY_MODES,
                    "branches": list(BRANCHES_HERE), "bill_types": list(BILL_TYPES)},
        "khata_from": opening.entry_date.isoformat() if opening else None,
        "maint_from": maint_from.isoformat() if maint_from else None,
        **({"cash_in_hand": khata.balance(db) if opening else None} if sees_cash else {}),
        # What the maintenance cash holds is its holder's to see as well as the khata's readers'.
        **({"maint_cash": khata.balance(db, khata.MAINT) if maint_from else None} if sees_cash or mine == khata.MAINT else {}),
    }


# -- AppSheet's "Branch Expense" (scripts/load_branch_expenses.py) --------------------------------------------------
def import_rows(db: Session, rows: list[dict]) -> dict:
    """Rows read from the sheet, each with the fields of ``Expense`` and a ``source_id``: they were cleared in
    AppSheet, so they come in approved as history, with no khata line (the khata's opening already holds the cash
    as of its day). Known by the ID; run again it updates a row not changed here and never removes."""
    heads = [(head["name"], head["heading"]) for head in master.page(db)["heads"]]
    names = [name for name, _ in heads]
    heads = {name: heading for name, heading in heads if names.count(name) == 1}      # "Others" is under both: nobody said which
    known = {row.source_id: row for row in db.query(Expense).filter(Expense.source == "appsheet").all()}
    report = {"added": 0, "updated": 0, "same": 0, "left_alone": 0}
    for row in rows:
        expense = known.get(row["source_id"])
        if expense is None:
            db.add(Expense(source="appsheet", status=APPROVED, appsheet_bill=True, heading=heads.get(row["expense_type"], ""), **row))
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
