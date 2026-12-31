"""The khata book: the cash in hand of EEE-Taxi (the user, 15 Dec 2026: "an accounts tab, kind of khata book, for
the expenses ... deposits taken for a cab go in the khata balance, initially it will have an opening balance, any
cash expense will be deducted from the wallet, and we can have the daily expense logs").

One cash wallet, as a single-entry cash book: an **opening balance** set by the super admin, then entries **in**
(a security deposit received, cash in, rent received, other income) and **out** (a deposit refunded, fuel,
parking and toll, maintenance, office expenses, a salary advance paid in cash, other expenses). Balance = opening
+ in - out, with a running balance on every line. A security deposit saved on the Driver master posts its "in"
entry by itself, and a refund its "out" entry (``post_rental``); those lines are locked here and change with the
rental record. An entry can carry the branch, the driver and the cab it was for, a remark and a proof (a photo or
PDF). Cash Collection's takings are not posted here (not asked for); they can be when the user says so.

**Two wallets** (30 Dec 2026): the cash in hand ("") and the **maintenance wallet** ("maint"), the maintenance manager's
Happay card. Each has its own balance and its own opening; the accounts load the maintenance wallet when he asks
(``eee_taxi_cash_requests``) and an Outside job card's bill he pays himself goes out of it (``post_bill``).
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.models import EeeTaxiKhataEntry as Entry
from app.services.eee_taxi_cost_centres import normalize_vehicle_no
from app.services.eee_taxi_driver_entries import BRANCHES
from app.services.eee_taxi_drivers import DriverRow
from app.services.eee_taxi_mis import id_key
from app.services.eee_taxi_mis_query import ist_today
from app.utils.clock import utcnow

IN, OUT = "in", "out"
OPENING, DEPOSIT, REFUND, EXPENSE, REQUEST, BILL = "opening", "deposit", "refund", "expense", "request", "bill"   # ref_type of the entries the app posts itself
CASH, MAINT = "", "maint"
WALLETS = {CASH: "Cash in hand", MAINT: "Maintenance wallet"}
MAX_AMOUNT = 10_000_000
CATEGORIES = {
    IN: ("Security deposit", "Cash in", "Rent received", "Recovery from a driver", "Other income"),
    OUT: ("Deposit refund", "Fuel", "Parking and toll", "Maintenance and repair", "Office expense", "Salary advance paid", "Other expense"),
}
OPENING_CATEGORY, REQUEST_CATEGORY = "Opening balance", "Money from the account"


class KhataIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    entry_date: date
    kind: str
    category: str = Field(min_length=1, max_length=60)
    amount: int = Field(ge=1, le=MAX_AMOUNT)
    branch: str = Field(default="", max_length=40)
    driver_id: str = Field(default="", max_length=40)
    vehicle_no: str = Field(default="", max_length=20)
    remarks: str = Field(default="", max_length=300)
    wallet: str = Field(default=CASH, max_length=12)

    @field_validator("wallet")
    @classmethod
    def a_wallet(cls, value: str) -> str:
        if value not in WALLETS:
            raise ValueError("Pick the wallet: the cash in hand or the maintenance wallet.")
        return value

    @field_validator("kind")
    @classmethod
    def in_or_out(cls, value: str) -> str:
        if value not in (IN, OUT):
            raise ValueError("An entry is cash in or cash out.")
        return value

    @field_validator("vehicle_no")
    @classmethod
    def a_plate(cls, value: str) -> str:
        return normalize_vehicle_no(value)

    @field_validator("remarks", "category", "branch")
    @classmethod
    def one_line(cls, value: str) -> str:
        return " ".join(value.split())


class OpeningIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount: int = Field(ge=0, le=MAX_AMOUNT)
    on: date
    wallet: str = Field(default=CASH, max_length=12)


def _check(db: Session, data: KhataIn, drivers: dict[str, DriverRow]) -> DriverRow | None:
    if data.entry_date > ist_today():
        raise ValueError("The date cannot be in the future.")
    if data.category not in CATEGORIES[data.kind]:
        raise ValueError(f"Pick what the cash {'came in for' if data.kind == IN else 'went out for'} from the list.")
    if data.branch and data.branch not in BRANCHES:
        raise ValueError("Pick the branch from the list.")
    driver = drivers.get(id_key(data.driver_id)) if data.driver_id else None
    if data.driver_id and driver is None:
        raise ValueError("Pick the driver from the list: drivers come from the driver master.")
    opening = opening_entry(db, data.wallet)
    if opening is not None and data.entry_date < opening.entry_date:
        raise ValueError(f"The khata starts on {opening.entry_date:%d %b %Y}, its opening balance; an entry cannot be dated before it.")
    return driver


def opening_entry(db: Session, wallet: str = CASH) -> Entry | None:
    return db.query(Entry).filter(Entry.ref_type == OPENING, Entry.wallet == wallet).first()


def started_on(db: Session, wallet: str = CASH) -> date | None:
    """The day a wallet began: its opening's, or for the maintenance wallet with none the day of its first line (it may
    start from what is loaded on it). ``None`` while it has not begun: nothing goes out of it yet."""
    opening = opening_entry(db, wallet)
    if opening is not None:
        return opening.entry_date
    return None if wallet == CASH else db.query(func.min(Entry.entry_date)).filter(Entry.wallet == wallet).scalar()


def set_opening(db: Session, data: OpeningIn, editor: str) -> Entry:
    """The cash in hand on the day the khata starts; set once, corrected by the super admin. Nothing can be dated before it."""
    if data.wallet not in WALLETS:
        raise ValueError("Pick the wallet.")
    if data.on > ist_today():
        raise ValueError("The date cannot be in the future.")
    first = db.query(Entry).filter(Entry.ref_type != OPENING, Entry.wallet == data.wallet).order_by(Entry.entry_date).first()
    if first is not None and data.on > first.entry_date:
        raise ValueError(f"The opening balance cannot be dated after the first entry, of {first.entry_date:%d %b %Y}.")
    entry = opening_entry(db, data.wallet)
    if entry is None:
        entry = Entry(kind=IN, category=OPENING_CATEGORY, ref_type=OPENING, ref_id="", wallet=data.wallet, created_by=editor)
        db.add(entry)
    entry.entry_date, entry.amount = data.on, data.amount
    entry.remarks = "The cash in hand when the khata was started." if data.wallet == CASH else f"What the {WALLETS[data.wallet].lower()} held when it was started."
    entry.updated_by, entry.updated_at = editor, utcnow()
    db.flush()
    return entry


def add(db: Session, data: KhataIn, drivers: dict[str, DriverRow], editor: str) -> Entry:
    if data.wallet == CASH and opening_entry(db) is None:
        raise ValueError("Set the opening balance first: the khata starts from it.")
    driver = _check(db, data, drivers)
    entry = Entry(entry_date=data.entry_date, kind=data.kind, category=data.category, amount=data.amount, branch=data.branch,
                  driver_id=driver.truein_id if driver else "", driver_name=driver.name if driver else "", vehicle_no=data.vehicle_no,
                  remarks=data.remarks, ref_type="", ref_id="", wallet=data.wallet, created_by=editor)
    db.add(entry)
    db.flush()
    return entry


def update(db: Session, entry: Entry, data: KhataIn, drivers: dict[str, DriverRow], editor: str) -> Entry:
    if entry.ref_type:
        raise ValueError("This line was posted by the app (a deposit, a refund or the opening balance): change it where it came from.")
    driver = _check(db, data, drivers)
    entry.entry_date, entry.kind, entry.category, entry.amount, entry.branch = data.entry_date, data.kind, data.category, data.amount, data.branch
    entry.driver_id, entry.driver_name = (driver.truein_id, driver.name) if driver else ("", "")
    entry.vehicle_no, entry.remarks, entry.wallet = data.vehicle_no, data.remarks, data.wallet
    entry.updated_by, entry.updated_at = editor, utcnow()
    db.flush()
    return entry


def remove(db: Session, entry: Entry) -> list[str]:
    """Returns the storage keys of its proof, to delete once the change is committed."""
    if entry.ref_type:
        raise ValueError("This line was posted by the app: it goes with the deposit, refund, expense or request it came from.")
    keys = [entry.proof_key] if entry.proof_key else []
    db.delete(entry)
    db.flush()
    return keys


def balance(db: Session, wallet: str = CASH) -> int:
    """What a wallet holds (the cash in hand unless named): everything that came in, the opening included, less everything that went out."""
    signed = func.sum(case((Entry.kind == IN, Entry.amount), else_=-Entry.amount))
    return int(db.query(func.coalesce(signed, 0)).filter(Entry.wallet == wallet).scalar() or 0)


def post_rental(db: Session, record, editor: str) -> None:
    """The khata lines of a rental record: the deposit received ("in") and its refund ("out"), one each, kept in
    step with the record; a 0 amount takes the line off. Nothing is posted before the khata has its opening, and
    nothing dated before it: the cash counted on that day had the deposit in it already (as `in_opening` says of an
    expense), so a line for it would count the deposit twice."""
    opening = opening_entry(db)
    if opening is None:
        return
    for ref_type, kind, category, amount, on, note in (
            (DEPOSIT, IN, "Security deposit", record.deposit_amount, record.deposit_paid_on, record.deposit_note),
            (REFUND, OUT, "Deposit refund", record.refund_amount, record.refunded_on, record.refund_note)):
        entry = db.query(Entry).filter(Entry.ref_type == ref_type, Entry.ref_id == record.id).first()
        if not amount or on is None or on < opening.entry_date:
            if entry is not None:
                db.delete(entry)
            continue
        if entry is None:
            entry = Entry(kind=kind, category=category, ref_type=ref_type, ref_id=record.id, created_by=editor)
            db.add(entry)
        entry.entry_date, entry.amount = on, amount
        entry.driver_id, entry.driver_name, entry.vehicle_no = record.driver_id, record.driver_name, record.vehicle_no or entry.vehicle_no or ""
        entry.remarks = f"{'Security deposit of' if kind == IN else 'Deposit refunded to'} {record.driver_name}" + (f": {note}" if note else "")
        entry.updated_by, entry.updated_at = editor, utcnow()
    db.flush()


def entry_response(entry: Entry, balance: int | None = None) -> dict:
    return {"id": entry.id, "entry_date": entry.entry_date.isoformat(), "kind": entry.kind, "category": entry.category,
            "amount": entry.amount, "branch": entry.branch, "driver_id": entry.driver_id, "driver_name": entry.driver_name,
            "vehicle_no": entry.vehicle_no, "remarks": entry.remarks, "ref_type": entry.ref_type, "locked": bool(entry.ref_type), "wallet": entry.wallet,
            "proof_name": entry.proof_name, "has_proof": bool(entry.proof_name), "balance": balance,
            "entered_by": entry.updated_by or entry.created_by, "created_at": entry.created_at.isoformat() + "Z" if entry.created_at else None}


def page(db: Session, drivers: dict[str, DriverRow], month: str | None = None, branch: str = "", wallet: str = CASH) -> dict:
    """The khata of one wallet: every line with its running balance (newest first), the totals, and what the form offers.
    ``month`` ("2026-12") and ``branch`` only narrow the lines sent and the month's totals; the balance is the whole wallet's."""
    wallet = wallet if wallet in WALLETS else CASH
    rows = db.query(Entry).filter(Entry.wallet == wallet).order_by(Entry.entry_date, Entry.created_at).all()
    balance, lines = 0, []
    for entry in rows:
        balance += entry.amount if entry.kind == IN else -entry.amount
        lines.append(entry_response(entry, balance))
    opening = next((line for line in lines if line["ref_type"] == OPENING), None)
    this_month = month or ist_today().isoformat()[:7]
    in_month = [line for line in lines if line["entry_date"].startswith(this_month) and line["ref_type"] != OPENING]
    by_category: dict[str, int] = defaultdict(int)
    for line in in_month:
        if line["kind"] == OUT:
            by_category[line["category"]] += line["amount"]
    shown = [line for line in lines if (not month or line["entry_date"].startswith(month)) and (not branch or line["branch"] == branch)]
    people = sorted(drivers.values(), key=lambda driver: (driver.status == "Deactive", driver.name.lower()))
    return {
        "wallet": wallet,
        "wallets": [{"key": key, "name": name, "balance": balance_now} for key, name in WALLETS.items()
                    for balance_now in [balance if key == wallet else _balance_of(db, key)]],
        "opening": opening,
        "balance": balance,
        "month": this_month,
        "totals": {"in": sum(line["amount"] for line in in_month if line["kind"] == IN),
                   "out": sum(line["amount"] for line in in_month if line["kind"] == OUT),
                   "entries": len(in_month),
                   "by_category": sorted(by_category.items(), key=lambda item: -item[1])},
        "rows": list(reversed(shown)),
        "months": sorted({line["entry_date"][:7] for line in lines}, reverse=True),
        "lookups": {"categories": {kind: list(names) for kind, names in CATEGORIES.items()}, "branches": list(BRANCHES),
                    "drivers": [{"id": driver.truein_id, "name": driver.name, "mobile": driver.mobile,
                                 "active": driver.status != "Deactive"} for driver in people if driver.truein_id]},
        "today": ist_today().isoformat(),
    }


def _balance_of(db: Session, wallet: str) -> int:
    """``balance`` by another name: the page's own function keeps a figure it calls ``balance``."""
    return balance(db, wallet)


def post_expense(db: Session, expense, editor: str, category: str = "Expense") -> Entry:
    """The cash out of an approved line of the Expense Book (18 Dec 2026): one "out" line, its category the expense's
    sub-category and its remark starting with the category ("Others" stands under both), locked on the page like a
    deposit's. It goes out of the expense's own wallet (``expense.wallet``: the cash in hand, or the maintenance cash of
    whoever holds it, 31 Dec 2026), which must have begun, and the expense cannot be dated before it."""
    wallet = getattr(expense, "wallet", CASH) or CASH
    start = started_on(db, wallet)
    if start is None:
        raise ValueError("Set the khata's opening balance first: the expense goes out of it." if wallet == CASH else
                         "The maintenance cash has not begun: set its opening balance or load it first, as the expense goes out of it.")
    if expense.expense_date < start:
        raise ValueError(f"The {WALLETS[wallet].lower()} starts on {start:%d %b %Y}; this expense is dated before it.")
    entry = db.query(Entry).filter(Entry.ref_type == EXPENSE, Entry.ref_id == expense.id).first()
    if entry is None:
        entry = Entry(kind=OUT, ref_type=EXPENSE, ref_id=expense.id, created_by=editor)
        db.add(entry)
    entry.wallet = wallet
    entry.entry_date, entry.category, entry.amount, entry.branch = expense.expense_date, expense.expense_type, expense.amount, expense.branch
    entry.remarks = f"{category} by {expense.entered_by}" + (f": {expense.remarks}" if expense.remarks else "")
    entry.updated_by, entry.updated_at = editor, utcnow()
    db.flush()
    return entry


def post_money_in(db: Session, asked, on: date, reference: str, editor: str) -> Entry:
    """The money asked for and sent from the account (``eee_taxi_cash_requests``): one locked "in" line of the wallet it was
    asked for. The cash in hand needs its opening; the maintenance wallet may start from what is loaded on it."""
    wallet = getattr(asked, "wallet", CASH) or CASH
    opening = opening_entry(db, wallet)
    if on > ist_today():
        raise ValueError("The day it was paid cannot be in the future.")
    if opening is None and wallet == CASH:
        raise ValueError("The khata has no opening balance yet.")
    if opening is not None and on < opening.entry_date:
        raise ValueError(f"The {WALLETS[wallet].lower()} starts on {opening.entry_date:%d %b %Y}: the payment cannot be dated before it.")
    entry = Entry(kind=IN, category=REQUEST_CATEGORY, amount=asked.amount, entry_date=on, ref_type=REQUEST, ref_id=asked.id, wallet=wallet,
                  remarks=(f"Asked for by {asked.asked_by}: {asked.reason}" + (f". Ref {reference}" if reference else ""))[:300], created_by=editor)
    db.add(entry)
    db.flush()
    return entry


def post_bill(db: Session, card, amount: int, on: date, reference: str, editor: str) -> Entry:
    """An Outside job card's bill the maintenance manager paid from his wallet (30 Dec 2026): one locked "out" line of the
    maintenance wallet. Refused when the wallet does not hold it: a card cannot spend what is not on it."""
    if on > ist_today():
        raise ValueError("The day it was paid cannot be in the future.")
    opening = opening_entry(db, MAINT)
    if opening is not None and on < opening.entry_date:
        raise ValueError(f"The maintenance wallet starts on {opening.entry_date:%d %b %Y}: the payment cannot be dated before it.")
    entry = db.query(Entry).filter(Entry.ref_type == BILL, Entry.ref_id == card.id).first()
    held = balance(db, MAINT) + (entry.amount if entry is not None else 0)
    if amount > held:
        raise ValueError(f"The maintenance wallet holds Rs {held:,}, less than the bill. Ask the accounts to load it, or send the bill to Account pay.")
    if entry is None:
        entry = Entry(kind=OUT, ref_type=BILL, ref_id=card.id, wallet=MAINT, created_by=editor)
        db.add(entry)
    entry.entry_date, entry.category, entry.amount, entry.vehicle_no = on, "Maintenance and repair", amount, card.vehicle_no or ""
    entry.remarks = (f"{card.number} bill {card.bill_no or ''} at {card.workshop_name or 'the workshop'}".replace("  ", " ")
                     + (f". Ref {reference}" if reference else ""))[:300]
    entry.updated_by, entry.updated_at = editor, utcnow()
    db.flush()
    return entry
