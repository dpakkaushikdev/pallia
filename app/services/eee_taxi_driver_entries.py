"""EEE-Taxi -> Operations -> Driver Debit Credit: penalties, salary advances and credits against a driver.

It takes over the AppSheet form of the same name. An entry names a driver from the driver master and a line
of the debit credit master (what it is for). A Fixed line carries its own amount; a Not Fixed one is typed.
Each new entry needs its evidence (a photo or a PDF). The entries dated in a month come off (debits) or go on
(credits) that month's salary; submitting the salary settles them: Debited, Credited.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session

from app.models import EeeTaxiDebitCreditType, EeeTaxiDriverEntry
from app.services.eee_taxi_drivers import DriverRow
from app.services.eee_taxi_mis import id_key

DEBIT, CREDIT = "Debit", "Credit"
FIXED, NOT_FIXED = "Fixed", "Not Fixed"
AMOUNT_TYPES, SUB_TYPES = (DEBIT, CREDIT), (FIXED, NOT_FIXED)
BRANCHES = ("Vasant Kunj", "Carterpuri")
SALARY_ADVANCE = "Salary Advance"
MAX_AMOUNT = 1_000_000
FIRST_CODE = 1000
IST = timedelta(hours=5, minutes=30)
# The debit credit master as AppSheet had it on 7 Dec 2026: (code, debit or credit, fixed or not, name, amount).
DEFAULT_TYPES = (
    ("1000", DEBIT, FIXED, "Drinking", 10000), ("1001", DEBIT, FIXED, "Third Accident", 5000),
    ("1002", DEBIT, FIXED, "Second Accident", 3000), ("1003", DEBIT, FIXED, "Quitting Without Notice", 2000),
    ("1004", DEBIT, FIXED, "Driver Misbehaviour", 1500), ("1005", DEBIT, FIXED, "Customer Complaint", 1500),
    ("1006", DEBIT, FIXED, "First Accident", 1500), ("1007", DEBIT, FIXED, "Leave Without Permission", 1000),
    ("1008", DEBIT, FIXED, "Duty Declined", 1000), ("1009", DEBIT, FIXED, "Vehicle Cleanliness", 500),
    ("1010", DEBIT, FIXED, "No Uniform", 200), ("1011", DEBIT, FIXED, "Cleanliness", 200),
    ("1012", DEBIT, FIXED, "Grooming", 200), ("1013", DEBIT, FIXED, "Late Reporting", 200),
    ("1014", DEBIT, FIXED, "Chewing tobocco & Smoking", 200), ("1015", DEBIT, FIXED, "Eating In Cab", 200),
    ("1016", DEBIT, FIXED, "Sleeping In Cab", 200), ("1017", DEBIT, NOT_FIXED, "Accident/Incident", None),
    ("1018", DEBIT, NOT_FIXED, "Challan", None), ("1019", DEBIT, NOT_FIXED, SALARY_ADVANCE, None),
    ("1020", DEBIT, NOT_FIXED, "Maintenance", None), ("1021", CREDIT, NOT_FIXED, "Adjustment Against A Wrong Entry", None),
    ("1022", DEBIT, NOT_FIXED, "Half Day Deduction", None), ("1023", CREDIT, NOT_FIXED, "Arrear", None),
)


def _one_line(value: str) -> str:
    return " ".join(str(value or "").split())


class EntryIn(BaseModel):
    """An entry as the form sends it. What it is for is a line of the master, by its code."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    entry_date: date
    branch: str = Field(max_length=40)
    driver_id: str = Field(default="", max_length=40)
    reason_code: str = Field(min_length=1, max_length=10)
    amount: int = Field(default=0, ge=-MAX_AMOUNT, le=MAX_AMOUNT)
    advance_date: date | None = None
    remarks: str = Field(default="", max_length=500)

    @field_validator("branch")
    @classmethod
    def a_known_branch(cls, value: str) -> str:
        for branch in BRANCHES:
            if branch.lower() == value.lower():
                return branch
        raise ValueError("Pick the branch: " + " or ".join(BRANCHES) + ".")

    @field_validator("remarks")
    @classmethod
    def tidy_remarks(cls, value: str) -> str:
        return _one_line(value)


class TypeIn(BaseModel):
    """A line of the debit credit master."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    amount_type: str
    sub_type: str
    name: str = Field(min_length=2, max_length=80)
    amount: int | None = Field(default=None, ge=1, le=MAX_AMOUNT)
    active: bool = True

    @field_validator("amount_type")
    @classmethod
    def debit_or_credit(cls, value: str) -> str:
        if value not in AMOUNT_TYPES:
            raise ValueError("Amount type is Debit or Credit.")
        return value

    @field_validator("sub_type")
    @classmethod
    def fixed_or_not(cls, value: str) -> str:
        if value not in SUB_TYPES:
            raise ValueError("Sub type is Fixed or Not Fixed.")
        return value

    @field_validator("name")
    @classmethod
    def tidy_name(cls, value: str) -> str:
        return _one_line(value)


# ---- the debit credit master ----

def ensure_types(db: Session) -> None:
    """The master starts as AppSheet's list; from then on it is changed on the page."""
    if db.query(EeeTaxiDebitCreditType.code).first() is not None:
        return
    for code, amount_type, sub_type, name, amount in DEFAULT_TYPES:
        db.add(EeeTaxiDebitCreditType(code=code, amount_type=amount_type, sub_type=sub_type, name=name, amount=amount,
                                      active=True, updated_by="AppSheet list"))
    db.commit()


def all_types(db: Session) -> list[EeeTaxiDebitCreditType]:
    ensure_types(db)
    return db.query(EeeTaxiDebitCreditType).order_by(EeeTaxiDebitCreditType.code).all()


def type_response(row: EeeTaxiDebitCreditType) -> dict:
    return {"code": row.code, "amount_type": row.amount_type, "sub_type": row.sub_type, "name": row.name,
            "amount": row.amount, "active": row.active}


def save_type(db: Session, code: str | None, data: TypeIn, editor: str) -> EeeTaxiDebitCreditType:
    """Add a line (``code`` None) or change one. Raises ``ValueError`` with a message for the user."""
    lines = all_types(db)
    if data.sub_type == FIXED and not data.amount:
        raise ValueError("A Fixed line needs its amount.")
    if any(line.code != code and line.name.lower() == data.name.lower() and line.amount_type == data.amount_type for line in lines):
        raise ValueError(f"{data.name} is already in the master under {data.amount_type}.")
    if code is None:
        number = max([FIRST_CODE - 1, *(int(line.code) for line in lines if line.code.isdigit())]) + 1
        row = EeeTaxiDebitCreditType(code=str(number))
        db.add(row)
    else:
        row = next((line for line in lines if line.code == code), None)
        if row is None:
            raise LookupError("That line is no longer in the master.")
    row.amount_type, row.sub_type, row.name, row.active = data.amount_type, data.sub_type, data.name, data.active
    row.amount = data.amount if data.sub_type == FIXED else None
    row.updated_by, row.updated_at = editor, datetime.utcnow()
    return row


# ---- an entry ----

def drivers_by_id(drivers: list[DriverRow]) -> dict[str, DriverRow]:
    return {id_key(driver.truein_id): driver for driver in drivers if id_key(driver.truein_id)}


def now_ist() -> datetime:
    return (datetime.utcnow() + IST).replace(microsecond=0)


def _amount_for(row: EeeTaxiDriverEntry, data: EntryIn, line: EeeTaxiDebitCreditType | None, same_reason: bool) -> int:
    """A Fixed line's amount is the master's; an entry kept as it was (an old AppSheet row) keeps its own."""
    if same_reason and data.amount == row.amount:
        return row.amount
    if line is not None and line.sub_type == FIXED:
        if same_reason:
            raise ValueError(f"{line.name} is a fixed amount: it cannot be changed here.")
        return line.amount or 0
    if data.amount <= 0:
        raise ValueError("Enter the amount: a whole number of rupees, more than 0.")
    return data.amount


def apply(row: EeeTaxiDriverEntry, data: EntryIn, drivers: dict[str, DriverRow], lines: dict[str, EeeTaxiDebitCreditType],
          editor: str, locked_months: set[str] = frozenset()) -> None:
    """Put the form's values on ``row`` (new when it has no id yet). Raises ``ValueError`` with a message.
    ``locked_months`` are the months whose salary is submitted: an entry can no longer be dated into one."""
    new = not row.created_at
    if row.settled_in:
        raise ValueError(f"This entry is in the submitted salary of {row.entry_at:%B %Y}: it can no longer be changed.")
    month = data.entry_date.isoformat()[:7]
    if month in locked_months and (new or month_of(row) != month):
        raise ValueError(f"The salary of {data.entry_date:%B %Y} is already submitted: date the entry in a month still open.")
    same_driver = not new and id_key(data.driver_id) == id_key(row.driver_id or "")
    driver = drivers.get(id_key(data.driver_id)) if data.driver_id else None
    if driver is None and not same_driver:
        raise ValueError("Pick the driver from the list: drivers come from the driver master.")
    same_reason = not new and data.reason_code == (row.reason_code or "")
    line = lines.get(data.reason_code)
    if (line is None or not line.active) and not same_reason:
        raise ValueError("Pick what it is for from the list: it comes from the debit credit master.")
    if data.entry_date > now_ist().date():
        raise ValueError("The date cannot be in the future.")
    amount = _amount_for(row, data, line, same_reason)
    if driver is not None:
        row.driver_id, row.driver_name, row.driver_code = driver.truein_id, driver.name, driver.driver_id or row.driver_code
    if line is not None and not (same_reason and row.source != "manual" and row.reason != line.name):
        # An AppSheet row whose code now means something else in the master keeps what it said.
        row.amount_type, row.sub_type, row.reason = line.amount_type, line.sub_type, line.name
    row.reason_code, row.amount, row.branch, row.remarks = data.reason_code, amount, data.branch, data.remarks
    row.advance_date = (data.advance_date or data.entry_date) if row.reason == SALARY_ADVANCE else None
    clock = row.entry_at.time() if row.entry_at else now_ist().time()
    row.entry_at = datetime.combine(data.entry_date, clock)
    row.updated_by, row.updated_at = editor, datetime.utcnow()


def _stamp(when: datetime | None) -> str:
    return when.isoformat(timespec="minutes") if when else ""


def row_response(row: EeeTaxiDriverEntry, drivers: dict[str, DriverRow]) -> dict:
    in_master = bool(row.driver_id) and id_key(row.driver_id) in drivers
    return {
        "id": row.id, "entry_at": _stamp(row.entry_at), "branch": row.branch,
        "driver_id": row.driver_id or "", "driver_name": row.driver_name, "amount_type": row.amount_type,
        "sub_type": row.sub_type, "reason_code": row.reason_code or "", "reason": row.reason, "amount": row.amount,
        "advance_date": row.advance_date.isoformat() if row.advance_date else "", "remarks": row.remarks,
        "entered_by": row.entered_by_name or row.created_by, "source": row.source,
        "evidence": {"name": row.proof_name} if row.proof_name else None, "in_appsheet": bool(row.source_evidence),
        "settled": bool(row.settled_in),
        "issues": [] if in_master else ["Driver not in the driver master"],
        "updated_at": row.updated_at.isoformat(timespec="seconds") if row.updated_at else "", "updated_by": row.updated_by or row.created_by,
    }


def lookups(db: Session, drivers: dict[str, DriverRow]) -> dict:
    """What the form offers: the drivers of the master, the lines of the debit credit master, the branches."""
    people = sorted(drivers.values(), key=lambda driver: (driver.status == "Deactive", driver.name.lower()))
    return {"drivers": [{"id": driver.truein_id, "name": driver.name, "active": driver.status != "Deactive"}
                        for driver in people],
            "types": [type_response(line) for line in all_types(db)], "branches": list(BRANCHES)}


# ---- the month's entries on the salary sheet ----

def month_of(row: EeeTaxiDriverEntry) -> str:
    """The salary month an entry belongs to ("2026-11"): the month of its date."""
    return row.entry_at.strftime("%Y-%m")


def entries_by_driver(db: Session, month: str) -> dict[str, list[dict]]:
    """The debits and credits dated in ``month`` ("2026-11"), by ``id_key`` of the driver ("" for an entry with
    no Truein ID). Used by the HR salary sheet for its Debit and Credit columns."""
    first = date.fromisoformat(month + "-01")
    after = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
    rows = db.query(EeeTaxiDriverEntry.id, EeeTaxiDriverEntry.driver_id, EeeTaxiDriverEntry.amount_type, EeeTaxiDriverEntry.reason,
                    EeeTaxiDriverEntry.amount, EeeTaxiDriverEntry.entry_at).filter(
        EeeTaxiDriverEntry.entry_at >= datetime.combine(first, time.min), EeeTaxiDriverEntry.entry_at < datetime.combine(after, time.min),
    ).order_by(EeeTaxiDriverEntry.entry_at)
    found: dict[str, list[dict]] = defaultdict(list)
    for entry_id, driver_id, amount_type, reason, amount, entry_at in rows:
        found[id_key(driver_id or "")].append({"id": entry_id, "amount_type": amount_type, "reason": reason, "amount": amount,
                                               "date": entry_at.date().isoformat()})
    return dict(found)


def mark_settled(db: Session, entry_ids: list[str], submission_id: str, editor: str) -> int:
    """The entries a submitted salary took from (or paid to) its drivers: Debited, Credited."""
    now = datetime.utcnow()
    rows = db.query(EeeTaxiDriverEntry).filter(EeeTaxiDriverEntry.id.in_(entry_ids)).all() if entry_ids else []
    for row in rows:
        row.settled_in, row.updated_by, row.updated_at = submission_id, editor, now
    return len(rows)


def undo_settled(db: Session, submission_id: str, editor: str) -> int:
    """A reopened salary gives its entries back: not debited, not credited, until the month is submitted again."""
    now = datetime.utcnow()
    rows = db.query(EeeTaxiDriverEntry).filter(EeeTaxiDriverEntry.settled_in == submission_id).all()
    for row in rows:
        row.settled_in, row.updated_by, row.updated_at = None, editor, now
    return len(rows)


# ---- the rows AppSheet already has ----

def import_rows(db: Session, found: list[dict], loader: str) -> dict:
    """Add AppSheet's rows, or bring those added before up to date. A row is known by its AppSheet ID. One a
    person has since changed here is left alone, and nothing is ever removed. Evidence is not
    touched. ``found`` rows carry the model's own field names."""
    known = {row.source_id: row for row in db.query(EeeTaxiDriverEntry).filter(EeeTaxiDriverEntry.source_id.isnot(None))}
    added = updated = same = left_alone = 0
    for values in found:
        row = known.get(values["source_id"])
        if row is None:
            row = EeeTaxiDriverEntry(**values, source="appsheet", created_by=loader, updated_by=loader, updated_at=datetime.utcnow())
            db.add(row)
            known[row.source_id] = row   # the same ID twice in one workbook: the later row updates the first
            added += 1
        elif row.updated_by not in (loader, None):
            left_alone += 1
        elif any(getattr(row, field) != value for field, value in values.items()):
            for field, value in values.items():
                setattr(row, field, value)
            row.updated_at = datetime.utcnow()
            updated += 1
        else:
            same += 1
    return {"added": added, "updated": updated, "same": same, "left_alone": left_alone}
