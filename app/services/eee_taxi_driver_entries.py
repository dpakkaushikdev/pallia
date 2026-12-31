"""EEE-Taxi -> Operations -> Driver Debit Credit: penalties, salary advances and credits against a driver.

It takes over the AppSheet form of the same name. An entry names a driver from the driver master and a line
of the debit credit master (what it is for). A Fixed line carries its own amount; a Not Fixed one is typed.
Each new entry needs its evidence (a photo or a PDF). The entries dated in a month come off (debits) or go on
(credits) that month's salary; submitting the salary settles them: Debited, Credited.
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, datetime, time, timedelta

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from app.config import settings
from app.models import EeeTaxiDebitCreditType, EeeTaxiDriverEntry
from app.services.eee_taxi_files import thumb_version
from app.services.eee_taxi_drivers import DriverRow
from app.services.eee_taxi_mis import id_key
from app.utils.clock import utcnow

DEBIT, CREDIT = "Debit", "Credit"
FIXED, NOT_FIXED = "Fixed", "Not Fixed"
AMOUNT_TYPES, SUB_TYPES = (DEBIT, CREDIT), (FIXED, NOT_FIXED)
BRANCHES = ("Vasant Kunj", "Carterpuri")
SALARY_ADVANCE = "Salary Advance"          # given by HR
OPERATION_ADVANCE = "Operation Advance"    # given by a dispatcher (the user, 7 Dec 2026); both come off the salary
MAINTENANCE_ADVANCE = "Maintenance Advance"  # given by whoever holds the maintenance cash (the user, 31 Dec 2026)
MAINTENANCE_ADVANCE_CODE = "1029"
ADVANCES = (SALARY_ADVANCE, OPERATION_ADVANCE, MAINTENANCE_ADVANCE)
MAX_AMOUNT = 1_000_000
FIRST_CODE = 1000
IST = timedelta(hours=5, minutes=30)
# Salaries up to October 2026 were paid before the web app: entries dated before this month read Debited or
# Credited and are closed (the user, 7 Dec 2026).
FIRST_OPEN_MONTH = "2026-11"
SMALL_PENALTY = settings.salary_small_penalty   # a debit line of this amount does not cost the quality incentive (the user, 7 Dec 2026)
# Maintenance debits (accidents, maintenance) are entered in Maintenance -> Maintenance Debit and taken from the
# salary of their debit month, as challans are (the user, 7 Dec 2026). The master lines that start as such:
MAINTENANCE = "maintenance"
MAINTENANCE_CODES = ("1001", "1002", "1006", "1017", "1020")   # Third, Second, First Accident, Accident/Incident, Maintenance
# The uniform and kit a driver is charged for (the user, 7 Dec 2026): entered in Operations -> Uniform & Kit, which
# is to grow into the issue register and the inventory. Taken from the salary of its debit month too.
UNIFORM, UNIFORM_LINE = "uniform", "Uniform & Kit"
# Cash a driver collected on a platform and has not handed in (the user, 8 Dec 2026): entered in Operations -> Cash
# Pending, one line a platform, and taken from the salary of its debit month. The kind is the salary sheet's column.
CASH = "cash"
CASH_LINES = {"mmt": "MMT Cash Pending", "uber": "Uber Cash Pending", "rapido": "Rapido Cash Pending"}
CASH_KINDS = {name: f"cash_{platform}" for platform, name in CASH_LINES.items()}
# The pages with entries of their own, each with a debit month; "" is Driver Debit Credit, dated entries.
OWN_SECTIONS = (MAINTENANCE, UNIFORM, CASH)
SECTIONS = ("", *OWN_SECTIONS)
PAGES = {"": "Operations, Driver Debit Credit", MAINTENANCE: "Maintenance, Maintenance Debit", UNIFORM: "Operations, Uniform & Kit",
         CASH: "Operations, Cash Pending"}
ON_SALARY, TO_RECOVER = "salary", "recover"   # how a submitted salary dealt with an entry
SETTLED, RECOVERABLE, OPEN = "settled", "recoverable", "open"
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
    ("1019", DEBIT, NOT_FIXED, SALARY_ADVANCE, None),   # 1018 was Challan: challans are debited by the challan register
    ("1020", DEBIT, NOT_FIXED, "Maintenance", None), ("1021", CREDIT, NOT_FIXED, "Adjustment Against A Wrong Entry", None),
    ("1022", DEBIT, NOT_FIXED, "Half Day Deduction", None), ("1023", CREDIT, NOT_FIXED, "Arrear", None),
    ("1024", DEBIT, NOT_FIXED, OPERATION_ADVANCE, None), ("1025", DEBIT, NOT_FIXED, UNIFORM_LINE, None),
    ("1026", DEBIT, NOT_FIXED, CASH_LINES["mmt"], None), ("1027", DEBIT, NOT_FIXED, CASH_LINES["uber"], None),
    ("1028", DEBIT, NOT_FIXED, CASH_LINES["rapido"], None), (MAINTENANCE_ADVANCE_CODE, DEBIT, NOT_FIXED, MAINTENANCE_ADVANCE, None),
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
    debit_month: str | None = Field(default=None, max_length=7)   # a maintenance debit's salary month, "2026-12"
    remarks: str = Field(default="", max_length=500)

    @field_validator("debit_month", mode="before")
    @classmethod
    def a_month_or_none(cls, value):
        value = str(value or "").strip()
        if not value:
            return None
        if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", value):
            raise ValueError("Pick the debit month from the list.")
        return value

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
    affects_quality: bool = False
    # The page the line belongs to. Read only when a line is added: a line does not change pages afterwards.
    section: str = Field(default="", max_length=16)
    maintenance: bool = False   # the older form of section "maintenance", still taken

    @field_validator("section")
    @classmethod
    def a_known_page(cls, value: str) -> str:
        if value not in SECTIONS:
            raise ValueError("That page is not known.")
        return value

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

def quality_default(amount_type: str, name: str, amount: int | None) -> bool:
    """Whether a line starts as costing the quality incentive: every debit but those of 200 (the user, 7 Dec
    2026). An advance, HR's or a dispatcher's, is not a penalty, so it starts at No (my reading)."""
    return amount_type == DEBIT and amount != SMALL_PENALTY and name not in ADVANCES and name != UNIFORM_LINE and name not in CASH_KINDS


def _seed_section(code: str, name: str) -> str | None:
    return MAINTENANCE if code in MAINTENANCE_CODES else UNIFORM if name == UNIFORM_LINE else CASH if name in CASH_KINDS else None


def ensure_types(db: Session) -> None:
    """The master starts as AppSheet's list; from then on it is changed on the page. A master begun before the
    Maintenance Advance was a line (31 Dec 2026) is given it once."""
    if db.query(EeeTaxiDebitCreditType.code).first() is not None:
        if db.query(EeeTaxiDebitCreditType.code).filter(or_(EeeTaxiDebitCreditType.code == MAINTENANCE_ADVANCE_CODE,
                                                             EeeTaxiDebitCreditType.name == MAINTENANCE_ADVANCE)).first() is None:
            db.add(EeeTaxiDebitCreditType(code=MAINTENANCE_ADVANCE_CODE, amount_type=DEBIT, sub_type=NOT_FIXED, name=MAINTENANCE_ADVANCE,
                                          amount=None, active=True, affects_quality=False, maintenance=False, section=None, updated_by="setup"))
            db.commit()
        return
    for code, amount_type, sub_type, name, amount in DEFAULT_TYPES:
        db.add(EeeTaxiDebitCreditType(code=code, amount_type=amount_type, sub_type=sub_type, name=name, amount=amount,
                                      active=True, affects_quality=quality_default(amount_type, name, amount),
                                      maintenance=code in MAINTENANCE_CODES, section=_seed_section(code, name),
                                      updated_by="AppSheet list"))
    db.commit()


def all_types(db: Session) -> list[EeeTaxiDebitCreditType]:
    ensure_types(db)
    return db.query(EeeTaxiDebitCreditType).order_by(EeeTaxiDebitCreditType.code).all()


def type_response(row: EeeTaxiDebitCreditType) -> dict:
    return {"code": row.code, "amount_type": row.amount_type, "sub_type": row.sub_type, "name": row.name,
            "amount": row.amount, "active": row.active, "affects_quality": bool(row.affects_quality),
            "maintenance": row.section == MAINTENANCE, "section": row.section or ""}


def save_type(db: Session, code: str | None, data: TypeIn, editor: str) -> EeeTaxiDebitCreditType:
    """Add a line (``code`` None) or change one. Raises ``ValueError`` with a message for the user."""
    lines = all_types(db)
    if data.sub_type == FIXED and not data.amount:
        raise ValueError("A Fixed line needs its amount.")
    if any(line.code != code and line.name.lower() == data.name.lower() and line.amount_type == data.amount_type for line in lines):
        raise ValueError(f"{data.name} is already in the master under {data.amount_type}.")
    if code is None:
        number = max([FIRST_CODE - 1, *(int(line.code) for line in lines if line.code.isdigit())]) + 1
        section = data.section or (MAINTENANCE if data.maintenance else "")
        if section and data.amount_type != DEBIT:
            raise ValueError("Only a debit can be added here.")
        row = EeeTaxiDebitCreditType(code=str(number), section=section or None, maintenance=section == MAINTENANCE)
        db.add(row)
    else:
        row = next((line for line in lines if line.code == code), None)
        if row is None:
            raise LookupError("That line is no longer in the master.")
    row.amount_type, row.sub_type, row.name, row.active = data.amount_type, data.sub_type, data.name, data.active
    row.amount = data.amount if data.sub_type == FIXED else None
    row.affects_quality = data.affects_quality and data.amount_type == DEBIT   # a credit costs nobody an incentive
    row.updated_by, row.updated_at = editor, utcnow()
    return row


# ---- an entry ----

def drivers_by_id(drivers: list[DriverRow]) -> dict[str, DriverRow]:
    return {id_key(driver.truein_id): driver for driver in drivers if id_key(driver.truein_id)}


def now_ist() -> datetime:
    return (utcnow() + IST).replace(microsecond=0)


def _amount_for(row: EeeTaxiDriverEntry, data: EntryIn, line: EeeTaxiDebitCreditType | None, same_reason: bool,
                signed: bool = False) -> int:
    """A Fixed line's amount is the master's; an entry kept as it was (an old AppSheet row) keeps its own.
    ``signed``: on Cash Pending a minus amount is cash handed in beyond what was collected, owed to the driver."""
    if same_reason and data.amount == _signed(row):
        return data.amount
    if signed and data.amount != 0:
        return data.amount
    if line is not None and line.sub_type == FIXED:
        if same_reason:
            raise ValueError(f"{line.name} is a fixed amount: it cannot be changed here.")
        return line.amount or 0
    if data.amount <= 0:
        raise ValueError("Enter the amount: a whole number of rupees, more than 0.")
    return data.amount


def _month_text(month: str) -> str:
    return date.fromisoformat(month + "-01").strftime("%B %Y")


def _check_debit_month(month: str | None, before: str | None, locked_months: set[str]) -> None:
    """The debit month of a maintenance or uniform debit, when it is set or changed: an open salary month, as for a challan."""
    if not month or month == before:
        return
    if month < FIRST_OPEN_MONTH:
        raise ValueError("Salaries up to October 2026 were paid before the web app: pick a debit month from November 2026 on.")
    if month in locked_months:
        raise ValueError(f"The salary of {_month_text(month)} has been submitted, so nothing more can be debited in it. "
                         "Pick a debit month whose salary is still open.")


def apply(row: EeeTaxiDriverEntry, data: EntryIn, drivers: dict[str, DriverRow], lines: dict[str, EeeTaxiDebitCreditType],
          editor: str, locked_months: set[str] = frozenset(), section: str = "", override: bool = False) -> None:
    """Put the form's values on ``row`` (new when it has no id yet). Raises ``ValueError`` with a message.
    ``locked_months`` are the months whose salary is submitted: an entry can no longer be dated into one.
    ``section`` is the page saving it (a key of PAGES): "" for Driver Debit Credit. ``override`` is an admin's
    (the user, 16 Dec 2026): a Debited, Credited or Recoverable entry may still be changed. Its standing with
    the salary is left as it is, and a submitted salary sheet, kept as it was, does not move."""
    new, own = not row.created_at, section in OWN_SECTIONS
    if not new and (row.section or "") != section:
        raise ValueError(f"This entry is changed on its own page: {PAGES.get(row.section or '', PAGES[''])}.")
    if not new and status_of(row) != OPEN and not override:
        raise ValueError(f"{why_closed(row)}: it can no longer be changed. An admin can.")
    month = data.entry_date.isoformat()[:7]
    if not new and status_of(row) != OPEN and ((data.debit_month or "") if own else month) != month_of(row):
        # An admin's correction leaves the entry where a salary dealt with it. Moved to an open month it would be
        # taken a second time by that month's sheet, and the month that took it could no longer give it back.
        raise ValueError(f"{why_closed(row)}, so its salary month cannot change. Delete it and enter it again for the other month.")
    if own:
        _check_debit_month(data.debit_month, None if new else row.debit_month, locked_months)
    elif new or month_of(row) != month:
        if month < FIRST_OPEN_MONTH:
            raise ValueError(f"Salaries up to October 2026 were paid before the web app, so a debit or credit can no longer be "
                             f"entered for {data.entry_date:%B %Y}. Date it in a month whose salary is still open.")
        if month in locked_months:
            raise ValueError(f"The salary of {data.entry_date:%B %Y} has been submitted, so a debit or credit can no longer be "
                             f"entered for {data.entry_date:%B %Y}. Date it in a month whose salary is still open.")
    same_driver = not new and id_key(data.driver_id) == id_key(row.driver_id or "")
    driver = drivers.get(id_key(data.driver_id)) if data.driver_id else None
    if driver is None and not same_driver:
        raise ValueError("Pick the driver from the list: drivers come from the driver master.")
    same_reason = not new and data.reason_code == (row.reason_code or "")
    line = lines.get(data.reason_code)
    if (line is None or not line.active) and not same_reason:
        raise ValueError("Pick what it is for from the list: it comes from the debit credit master.")
    if line is not None and not same_reason and (line.section or "") != section:
        raise ValueError(f"{line.name} is entered in {PAGES.get(line.section or '', PAGES[''])}.")
    if data.entry_date > now_ist().date():
        raise ValueError("The date cannot be in the future.")
    cash = section == CASH
    amount = _amount_for(row, data, line, same_reason, signed=cash)
    if amount < 0 and not cash:
        # The user, 7 Dec 2026: a wrong entry is removed by an admin, not undone with a minus one. Cash Pending takes
        # + and - (the user, 8 Dec 2026): a minus amount there is kept as a credit.
        raise ValueError("A minus amount is not taken. To undo a wrong entry, an admin deletes it.")
    if driver is not None:
        row.driver_id, row.driver_name, row.driver_code = driver.truein_id, driver.name, driver.driver_id or row.driver_code
    if line is not None and not (same_reason and row.source != "manual" and row.reason != line.name):
        # An AppSheet row whose code now means something else in the master keeps what it said.
        row.amount_type, row.sub_type, row.reason = line.amount_type, line.sub_type, line.name
    row.reason_code, row.amount, row.branch, row.remarks = data.reason_code, abs(amount), data.branch, data.remarks
    if cash:
        row.amount_type = CREDIT if amount < 0 else DEBIT
    row.advance_date = (data.advance_date or data.entry_date) if row.reason in ADVANCES else None
    row.section, row.debit_month = (section, data.debit_month) if own else (None, None)
    clock = row.entry_at.time() if row.entry_at else now_ist().time()
    row.entry_at = datetime.combine(data.entry_date, clock)
    row.updated_by, row.updated_at = editor, utcnow()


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
        # The version of the small picture a list shows ("" for a PDF or no photo): see ``thumb_version``.
        "thumb": thumb_version(row) if row.proof_name else "",
        "status": status_of(row), "section": row.section or "", "debit_month": row.debit_month or "",
        "salary_month": row.recovered_in or month_of(row),
        "issues": [] if in_master else ["Driver not in the driver master"],
        "updated_at": row.updated_at.isoformat(timespec="seconds") if row.updated_at else "", "updated_by": row.updated_by or row.created_by,
    }


# ---- the Excel of the entries shown (the user, 24 Dec 2026: "download the Drivers Debit Report filter based") ----

# (key, heading, kind): the page's own columns, in its order, with what the row shows under the cells.
EXPORT_COLUMNS = (
    ("date", "Date", "date"), ("time", "Time", ""), ("driver_name", "Driver", ""), ("driver_id", "Driver ID", ""),
    ("branch", "Branch", ""), ("amount_type", "Type", ""), ("sub_type", "Sub type", ""), ("reason", "For", ""),
    ("amount", "Amount", "money"), ("advance_date", "Advance given", "day"), ("remarks", "Remarks", ""),
    ("evidence", "Evidence", ""), ("salary", "In the salary", ""), ("salary_month", "Salary month", ""),
    ("debit_month", "Debit month", ""), ("entered_by", "Entered by", ""), ("source", "Source", ""),
)
EXPORT_NAMES = {"": "Driver Debit Credit", "maintenance": "Maintenance Debit", "uniform": "Uniform and Kit Debit", "cash": "Cash Pending"}


def salary_text(shown: dict) -> str:
    """"In the salary" as the page prints it: Debited / Credited, Not debited / Not credited, Recoverable / Payable."""
    credit = shown["amount_type"] == "Credit"
    if shown["status"] == "recoverable":
        return "Payable" if credit else "Recoverable"
    done = "Credited" if credit else "Debited"
    return done if shown["status"] == SETTLED else f"Not {done.lower()}"


def export_row(shown: dict) -> dict:
    """One ``row_response`` as the sheet's cells. On Cash Pending a credit is minus, as the page shows it."""
    amount = -shown["amount"] if shown["section"] == CASH and shown["amount_type"] == "Credit" else shown["amount"]
    return {"date": shown["entry_at"][:10], "time": shown["entry_at"][11:16], "driver_name": shown["driver_name"] or shown["driver_id"],
            "driver_id": shown["driver_id"] or "not in the driver master", "branch": shown["branch"], "amount_type": shown["amount_type"],
            "sub_type": shown["sub_type"], "reason": shown["reason"], "amount": amount, "advance_date": shown["advance_date"] or "",
            "remarks": shown["remarks"], "evidence": "Kept here" if shown["evidence"] else "In AppSheet" if shown["in_appsheet"] else "None",
            "salary": salary_text(shown), "salary_month": shown["salary_month"], "debit_month": shown["debit_month"],
            "entered_by": shown["entered_by"], "source": "AppSheet" if shown["source"] == "appsheet" else "Web app"}


def entries_workbook(rows: list[dict], section: str, about: list[tuple[str, str]]) -> bytes:
    """The entries as the page shows them -- the same rows, in the same order, after its dates, search, column
    filters and sort -- one a line with a Total line at the foot, and an About sheet saying what was shown."""
    import io
    from datetime import date as date_type

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    book = Workbook()
    sheet = book.active
    sheet.title = EXPORT_NAMES.get(section, "Entries")[:31]
    sheet.append([heading for _key, heading, _kind in EXPORT_COLUMNS])
    for cell in sheet[1]:
        cell.font = Font(name="Arial", size=10, bold=True)
        cell.fill = PatternFill("solid", fgColor="FFE600")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for shown in rows:
        line = export_row(shown)
        sheet.append([date_type.fromisoformat(line[key]) if kind in ("date", "day") and line[key] else line.get(key, "")
                      for key, _heading, kind in EXPORT_COLUMNS])
    if rows:
        debits = sum(r["amount"] for r in rows if r["amount_type"] == "Debit")
        credits = sum(r["amount"] for r in rows if r["amount_type"] == "Credit")
        at = len(rows) + 3   # the heading, the rows, a blank line (an empty row appended moves no counter)
        amount_at = next(index for index, (key, _h, _k) in enumerate(EXPORT_COLUMNS, 1) if key == "amount")
        letter = get_column_letter(amount_at)
        sheet.cell(row=at, column=1, value=f"Total of {len(rows)} entries").font = Font(bold=True)
        sheet.cell(row=at, column=amount_at, value=f"=SUM({letter}2:{letter}{len(rows) + 1})").font = Font(bold=True)
        sheet.cell(row=at + 1, column=1, value="Debits").font = Font(bold=True)
        sheet.cell(row=at + 1, column=amount_at, value=round(debits, 2))
        sheet.cell(row=at + 2, column=1, value="Credits").font = Font(bold=True)
        sheet.cell(row=at + 2, column=amount_at, value=round(credits, 2))
    for index, (_key, _heading, kind) in enumerate(EXPORT_COLUMNS, 1):
        letter = get_column_letter(index)
        sheet.column_dimensions[letter].width = 28 if _key == "remarks" else 14 if kind in ("date", "day") else 16
        if kind in ("date", "day"):
            for cell in sheet[letter][1:]:
                cell.number_format = "dd-mm-yyyy"
    sheet.freeze_panes = "A2"
    notes = book.create_sheet("About")
    for label, value in about:
        notes.append([label, value])
        notes.cell(row=notes.max_row, column=1).font = Font(bold=True)
    notes.column_dimensions["A"].width = 18
    notes.column_dimensions["B"].width = 80
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def lookups(db: Session, drivers: dict[str, DriverRow]) -> dict:
    """What the form offers: the drivers of the master, the lines of the debit credit master, the branches."""
    from app.services.eee_taxi_hiring import photo_ids   # the id of each driver's photo, shown in the form's driver list
    people = sorted(drivers.values(), key=lambda driver: (driver.status == "Deactive", driver.name.lower()))
    photos = photo_ids(db)
    return {"drivers": [{"id": driver.truein_id, "name": driver.name, "active": driver.status != "Deactive",
                         "mobile": driver.mobile, "photo": photos.get(id_key(driver.truein_id))}
                        for driver in people],
            "types": [type_response(line) for line in all_types(db)], "branches": list(BRANCHES)}


# ---- the month's entries on the salary sheet ----

def month_of(row: EeeTaxiDriverEntry) -> str:
    """The salary month an entry belongs to ("2026-11"): the month of its date, or for a maintenance debit its
    debit month ("" while it has none: it is then in no salary yet)."""
    if row.section in OWN_SECTIONS:
        return row.debit_month or ""
    return row.entry_at.strftime("%Y-%m")


def status_of(row: EeeTaxiDriverEntry) -> str:
    """Where an entry stands with the salary. SETTLED: Debited or Credited, by a submitted salary or because its
    month was paid before the web app. RECOVERABLE: still to be recovered from the driver, because its month's
    salary is submitted and he had no pay on it (no salary from us, or not on the sheet), or because it was marked
    so by hand for a driver who has left (``settled_as`` with no ``settled_in``). It is SETTLED once a later salary has
    taken it (``recovered_in``). OPEN: not yet either."""
    if row.recovered_in:
        return SETTLED
    if row.settled_as == TO_RECOVER:
        return RECOVERABLE
    month = month_of(row)
    return SETTLED if row.settled_in or (month and month < FIRST_OPEN_MONTH) else OPEN


# What a debit is, for the salary sheet's breakup of its Debit column (the user, 7 Dec 2026: "if it included salary
# advance then it should show separately ... even if showing combined show the breakup").
PENALTY, SALARY_ADVANCE_KIND, OPERATION_ADVANCE_KIND, CREDIT_KIND = "penalty", "salary_advance", "operation_advance", "credit"
ARREAR_LINE, ARREAR_KIND = "Arrear", "arrear"   # arrears have a column of their own on the salary sheet (the user, 7 Dec 2026)
DEBIT_KINDS = (PENALTY, SALARY_ADVANCE_KIND, OPERATION_ADVANCE_KIND, MAINTENANCE, UNIFORM, *CASH_KINDS.values())


def _signed(row: EeeTaxiDriverEntry) -> int:
    """The amount as the Cash Pending page shows it: a credit is minus."""
    return -row.amount if row.section == CASH and row.amount_type == CREDIT else row.amount


def kind_of(amount_type: str, reason: str, section: str | None) -> str:
    if section == CASH and reason in CASH_KINDS:
        return CASH_KINDS[reason]   # a debit or a credit: the column is a platform's, + owed by the driver, - owed to him
    if amount_type == CREDIT:
        return ARREAR_KIND if reason == ARREAR_LINE else CREDIT_KIND
    if section == CASH:
        return CASH_KINDS.get(reason, PENALTY)   # a cash line added later has no column of its own: it is in the Debit
    if section in OWN_SECTIONS:
        return section
    # The maintenance manager's advance comes off the pay as the dispatcher's does: in the Debit, and no penalty.
    return {SALARY_ADVANCE: SALARY_ADVANCE_KIND, OPERATION_ADVANCE: OPERATION_ADVANCE_KIND, MAINTENANCE_ADVANCE: OPERATION_ADVANCE_KIND}.get(reason, PENALTY)


def why_closed(row: EeeTaxiDriverEntry) -> str:
    """Why an entry that is not OPEN can no longer be changed or removed, for the message to the user."""
    if row.recovered_in:
        return f"This entry came off the salary of {_month_text(row.recovered_in)}, which is closed"
    if row.settled_as == TO_RECOVER and not row.settled_in:
        return "This entry is marked Recoverable, to be recovered from a driver who has left"
    return f"This entry is in the salary of {_month_text(month_of(row))}, which is closed"


def entries_by_driver(db: Session, month: str) -> dict[str, list[dict]]:
    """The debits and credits of ``month`` ("2026-11": dated in it, or for a maintenance debit with it as the
    debit month), by ``id_key`` of the driver ("" for an entry with
    no Truein ID). ``quality`` says whether the entry's line of the master costs the quality incentive. Used by
    the HR salary sheet for its Debit and Credit columns and the quality incentive. An entry marked Recoverable by
    hand (the driver has left) is not the salary's to deal with and is left out."""
    costly = {code for (code,) in db.query(EeeTaxiDebitCreditType.code).filter(EeeTaxiDebitCreditType.affects_quality.is_(True))}
    first = date.fromisoformat(month + "-01")
    after = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
    rows = db.query(EeeTaxiDriverEntry.id, EeeTaxiDriverEntry.driver_id, EeeTaxiDriverEntry.amount_type, EeeTaxiDriverEntry.reason,
                    EeeTaxiDriverEntry.amount, EeeTaxiDriverEntry.entry_at, EeeTaxiDriverEntry.reason_code, EeeTaxiDriverEntry.section).filter(
        or_(and_(EeeTaxiDriverEntry.section.in_(OWN_SECTIONS), EeeTaxiDriverEntry.debit_month == month),
            and_(or_(EeeTaxiDriverEntry.section.is_(None), EeeTaxiDriverEntry.section.notin_(OWN_SECTIONS)),
                 EeeTaxiDriverEntry.entry_at >= datetime.combine(first, time.min), EeeTaxiDriverEntry.entry_at < datetime.combine(after, time.min))),
        or_(EeeTaxiDriverEntry.settled_as.is_(None), EeeTaxiDriverEntry.settled_as != TO_RECOVER, EeeTaxiDriverEntry.settled_in.isnot(None)),
    ).order_by(EeeTaxiDriverEntry.entry_at)
    found: dict[str, list[dict]] = defaultdict(list)
    for entry_id, driver_id, amount_type, reason, amount, entry_at, code, section in rows:
        found[id_key(driver_id or "")].append({"id": entry_id, "amount_type": amount_type, "reason": reason, "amount": amount,
                                               "kind": kind_of(amount_type, reason, section),
                                               "date": entry_at.date().isoformat(),
                                               "quality": amount_type == DEBIT and code in costly})
    return dict(found)


def mark_settled(db: Session, entry_ids: list[str], submission_id: str, editor: str, how: str = ON_SALARY) -> int:
    """The entries a submitted salary dealt with: ON_SALARY, taken from or paid to the driver (Debited, Credited);
    TO_RECOVER, the driver had no pay on the sheet, so they are still to be recovered from him."""
    now = utcnow()
    rows = db.query(EeeTaxiDriverEntry).filter(EeeTaxiDriverEntry.id.in_(entry_ids)).all() if entry_ids else []
    for row in rows:
        row.settled_in, row.settled_as, row.updated_by, row.updated_at = submission_id, how, editor, now
    return len(rows)


def undo_settled(db: Session, submission_id: str, editor: str) -> int:
    """A reopened salary gives its entries back: not debited, not credited, until the month is submitted again."""
    now = utcnow()
    rows = db.query(EeeTaxiDriverEntry).filter(EeeTaxiDriverEntry.settled_in == submission_id).all()
    for row in rows:
        row.settled_in, row.settled_as, row.updated_by, row.updated_at = None, None, editor, now
    return len(rows)


# ---- what is still to be recovered comes off the next salary the driver has (the user, 28 Dec 2026) ----

def recoverables_by_driver(db: Session, month: str) -> dict[str, list[dict]]:
    """What is still to be recovered from each driver (``id_key``) and belongs to ``month`` or an earlier one: a credit
    ("Payable") is minus. An entry of a later month waits for it."""
    found: dict[str, list[dict]] = defaultdict(list)
    for row in (db.query(EeeTaxiDriverEntry).filter(EeeTaxiDriverEntry.settled_as == TO_RECOVER, EeeTaxiDriverEntry.recovered_in.is_(None))
                .order_by(EeeTaxiDriverEntry.entry_at)):
        when = max(month_of(row), row.entry_at.strftime("%Y-%m"))
        if id_key(row.driver_id or "") and when <= month:
            found[id_key(row.driver_id)].append({"id": row.id, "amount": row.amount if row.amount_type == DEBIT else -row.amount,
                                                 "reason": row.reason, "date": row.entry_at.date().isoformat()})
    return dict(found)


def mark_recovered(db: Session, entry_ids: list[str], month: str, editor: str) -> int:
    """The Recoverable entries the submitted salary of ``month`` took from the drivers' pay."""
    rows = db.query(EeeTaxiDriverEntry).filter(EeeTaxiDriverEntry.id.in_(entry_ids)).all() if entry_ids else []
    for row in rows:
        row.recovered_in, row.updated_by, row.updated_at = month, editor, utcnow()
    return len(rows)


def undo_recovered(db: Session, month: str, editor: str) -> int:
    """A reopened salary gives them back: to be recovered again."""
    rows = db.query(EeeTaxiDriverEntry).filter(EeeTaxiDriverEntry.recovered_in == month).all()
    for row in rows:
        row.recovered_in, row.updated_by, row.updated_at = None, editor, utcnow()
    return len(rows)


def recovered_since(db: Session, submission_id: str) -> str | None:
    """The later month whose salary has taken what this submission left to recover, if one has."""
    return db.query(func.max(EeeTaxiDriverEntry.recovered_in)).filter(EeeTaxiDriverEntry.settled_in == submission_id).scalar()


# ---- the rows AppSheet already has ----

def import_rows(db: Session, found: list[dict], loader: str, source: str = "appsheet") -> dict:
    """Add a sheet's rows (AppSheet's, or HR's advance sheet), or bring those added before up to date. A row is
    known by its ``source_id``. One a person has since changed here is left alone, and nothing is ever removed.
    Evidence is not touched. ``found`` rows carry the model's own field names."""
    known = {row.source_id: row for row in db.query(EeeTaxiDriverEntry).filter(EeeTaxiDriverEntry.source_id.isnot(None))}
    added = updated = same = left_alone = 0
    for values in found:
        row = known.get(values["source_id"])
        if row is None:
            row = EeeTaxiDriverEntry(**values, source=source, created_by=loader, updated_by=loader, updated_at=utcnow())
            db.add(row)
            known[row.source_id] = row   # the same ID twice in one workbook: the later row updates the first
            added += 1
        elif row.updated_by not in (loader, None):
            left_alone += 1
        elif any(getattr(row, field) != value for field, value in values.items()):
            for field, value in values.items():
                setattr(row, field, value)
            row.updated_at = utcnow()
            updated += 1
        else:
            same += 1
    return {"added": added, "updated": updated, "same": same, "left_alone": left_alone}
