"""Cash that leaves the hand on another page stands in the Expense Book too (the user, 31 Dec 2026: "paid will deduct
from in hand cash and will reflect in expense", "the salary advance that anyone except HR issued using debit credit
should also reflect in account expense book", "keep all entry that belongs to expense in expense only").

Two things post here, each as **one approved cash line of the Expense Book** that follows where it came from:

* **an advance to a driver** entered on Driver Debit Credit (Salary Advance or Operation Advance) by anyone but HR:
  the dispatcher or the manager gave it out of the cash in hand, where HR's own goes with the salary;
* **a Uniform & Kit bill marked paid**.

The line is made, changed and deleted with its origin and never by hand: it is approved from the start, which the
Expense Book neither changes nor deletes. It goes out of the khata as every cash expense does
(``eee_taxi_khata.post_expense``), and one dated before the khata's opening posts no khata line, as an expense dated so
never does: the cash counted that day had already gone down by it.
"""
from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import EeeTaxiBranchExpense as Expense
from app.models import EeeTaxiKhataEntry as KhataEntry
from app.models import User, UserRole
from app.services import eee_rights
from app.services import eee_taxi_approvals as approvals
from app.services import eee_taxi_expense_master as master
from app.services import eee_taxi_khata as khata
from app.services.eee_user_groups import rights_for
from app.utils.clock import utcnow

ADVANCE, KIT = "advance", "kit_bill"          # Expense.source; source_id is the entry's or the bill's id
ORIGINS = {ADVANCE: "Driver Debit Credit", KIT: "Uniform & Kit"}
# What a line is filed under. An advance stands under the name of its own line of Driver Debit Credit ("Salary
# Advance", "Operation Advance"; the user, 31 Dec 2026: "cant see salary advance anywhere in sub category"), so what
# is looked for in the book is the word on the entry. A kit bill follows the last kit bill's sub-category, so one
# renamed or moved on the Expense master takes the new bills with it.
HEADS = {ADVANCE: ("operational", "Salary Advance"), KIT: ("operational", "Uniform & Kit")}
HR_SEES = ("hr.salary",)
# The three advances of Driver Debit Credit (the user, 31 Dec 2026: "like we are dividing a advance into salary advance,
# operational advance, create another category maintenance advance that chandra will select while giving advance").
SALARY, OPERATION, MAINTENANCE = ADVANCE_LINES = ("Salary Advance", "Operation Advance", "Maintenance Advance")
# Where each stands in the book and whose cash it left: the maintenance manager's comes out of the maintenance cash.
ADVANCE_PLACE = {MAINTENANCE: ("maintenance", khata.MAINT)}


def rupees(amount) -> int:
    """The Expense Book and the khata keep whole rupees; a bill's paise are rounded."""
    return int(Decimal(str(amount or 0)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def linked(db: Session, source: str, ref_id: str) -> Expense | None:
    return db.query(Expense).filter(Expense.source == source, Expense.source_id == ref_id).first() if ref_id else None


def linked_many(db: Session, source: str) -> dict[str, Expense]:
    return {expense.source_id: expense for expense in db.query(Expense).filter(Expense.source == source)}


def _head(db: Session, source: str, name: str = "", heading: str = "") -> tuple[str, str]:
    """The category and sub-category of a line. With a name given, that sub-category (of ``heading`` when given); else
    the last line's when the master still has it, else the usual one. One the master lacks is added to it."""
    usual_heading, usual = HEADS[source]
    heading = heading or usual_heading
    if not name:
        last = db.query(Expense.heading, Expense.expense_type).filter(Expense.source == source).order_by(Expense.created_at.desc()).first()
        if last is not None and last[0] and master.find(db, last[1], last[0]) is not None:
            return last[0], last[1]
        name = usual
    head = master.find(db, name, heading)
    if head is None:
        head = master.Head(heading=heading, name=name, active=True, created_by=ORIGINS[source])
        db.add(head)
        db.flush()
    return head.heading, head.name


def _khata_line(db: Session, expense: Expense) -> KhataEntry | None:
    return db.query(KhataEntry).filter(KhataEntry.ref_type == khata.EXPENSE, KhataEntry.ref_id == expense.id).first()


def post(db: Session, source: str, ref_id: str, *, on: date, amount: int, by: str, remarks: str = "", branch: str = "", under: str = "",
         heading: str = "", wallet: str = khata.CASH) -> Expense:
    """Makes the origin's line of the Expense Book, or brings it up to date, with its line of the khata. ``under`` names
    its sub-category (of ``heading``), which then follows the origin on a change as well. ``wallet`` is whose cash it
    left: the line of the khata is that wallet's, once it has begun and from the day it began."""
    expense = linked(db, source, ref_id)
    if expense is None:
        heading, name = _head(db, source, under, heading)
        expense = Expense(source=source, source_id=ref_id, status="approved", pay_mode="cash", heading=heading, expense_type=name,
                          entered_by=by, decided_by=by, decided_at=utcnow(), decision_note=f"From {ORIGINS[source]}")
        db.add(expense)
    else:
        expense.updated_by = by
        if under and (expense.expense_type != under or (heading and expense.heading != heading)):
            expense.heading, expense.expense_type = _head(db, source, under, heading)
    expense.expense_date, expense.amount, expense.branch, expense.remarks = on, amount, branch, " ".join(remarks.split())[:300]
    expense.wallet = wallet
    db.flush()
    start = khata.started_on(db, wallet)
    line = _khata_line(db, expense)
    if start is not None and on >= start:
        line = khata.post_expense(db, expense, by, master.HEADINGS.get(expense.heading, "Expense"))
    elif line is not None:
        db.delete(line)
        line = None
    expense.khata_id = line.id if line is not None else None
    db.flush()
    return expense


def take_back(db: Session, source: str, ref_id: str) -> list[str]:
    """The origin is gone, or no longer cash from the hand: its line leaves the Expense Book and the khata. Returns the
    storage keys of the payment's proof, to delete once the change is committed."""
    expense = linked(db, source, ref_id)
    if expense is None:
        return []
    line = _khata_line(db, expense)
    if line is not None:
        db.delete(line)
    keys = [key for key in (expense.proof_key, expense.pay_proof_key) if key]
    db.delete(expense)
    db.flush()
    return keys


# ---- an advance to a driver ----

def is_hr(db: Session, email: str) -> bool:
    """HR is whoever sees the Salary page and is not an admin (on live, 31 Dec 2026: the three accounts of the HR user
    type and nobody else). An account that is no longer there is taken as HR's, so nothing is posted in its name."""
    user = db.query(User).filter(func.lower(User.email) == (email or "").lower()).first()
    if user is None:
        return True
    return user.role != UserRole.ADMIN and eee_rights.allowed(rights_for(db, user), HR_SEES, eee_rights.SEE)


NOT_THEIRS = {SALARY: "Only HR gives a Salary Advance.",
              OPERATION: "An Operation Advance is given by a dispatcher or the manager.",
              MAINTENANCE: "A Maintenance Advance is given by whoever holds the maintenance cash."}


def gives(db: Session, email: str) -> str:
    """The one advance line an account gives (the user, 31 Dec 2026: "only HR will give salary advance, Amit or
    dispatcher will give only operational advance better dont show them option same goes for the HR"; and the
    maintenance manager his own). HR has the Salary Advance; whoever holds the maintenance cash the Maintenance Advance;
    everybody else, an admin included, the Operation Advance."""
    if is_hr(db, email):
        return SALARY
    return MAINTENANCE if approvals.wallet_of(db, email) == khata.MAINT else OPERATION


def not_theirs(db: Session, email: str) -> dict[str, str]:
    """The advance lines an account does not give, each with why. Every account is offered all three (the user,
    31 Dec 2026, later that night: "dont hide the advances from each other keep open for all just let them select what
    they should"), and picking another's is an error in words: on the form as it is picked, and here when it is saved."""
    own = gives(db, email)
    return {line: f"{NOT_THEIRS[line]} Enter it as {'an' if own == OPERATION else 'a'} {own}." for line in ADVANCE_LINES if line != own}


def check_advance_line(db: Session, email: str, line_name: str) -> None:
    """Refuses, in words, an advance line picked by whoever does not give it."""
    if line_name in ADVANCE_LINES:
        why = not_theirs(db, email).get(line_name)
        if why:
            raise ValueError(why)


def is_cash_advance(db: Session, entry) -> bool:
    """An advance entered in this app, on Driver Debit Credit, by anyone but HR."""
    return (entry.source == "manual" and entry.amount_type == "Debit" and entry.reason in ADVANCE_LINES and not entry.section
            and (entry.amount or 0) > 0 and not is_hr(db, entry.created_by))


def sync_advance(db: Session, entry) -> tuple[Expense | None, list[str]]:
    """After an entry is saved: its line of the Expense Book, made, changed or taken back. The line and stale file keys."""
    if not is_cash_advance(db, entry):
        return None, take_back(db, ADVANCE, entry.id)
    on = entry.advance_date or entry.entry_at.date()
    who = f"{entry.driver_name} ({entry.driver_id})" if entry.driver_id else entry.driver_name
    remarks = f"{entry.reason} to {who}" + (f": {entry.remarks}" if entry.remarks else "")
    heading, wallet = ADVANCE_PLACE.get(entry.reason, (HEADS[ADVANCE][0], khata.CASH))
    return post(db, ADVANCE, entry.id, on=on, amount=entry.amount, by=entry.created_by, remarks=remarks, branch=entry.branch or "",
                under=entry.reason, heading=heading, wallet=wallet), []


def how(expense: Expense | None) -> dict | None:
    """What the page says after a save: how much left the cash in hand, or that it was before the khata began."""
    if expense is None:
        return None
    return {"amount": expense.amount, "in_khata": bool(expense.khata_id), "sub_category": expense.expense_type, "wallet": expense.wallet or ""}
