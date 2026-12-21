"""EEE-Taxi challan register (EEE-Taxi -> Challans): traffic challans on our vehicles.

A challan names a vehicle and, once known, the driver who had it. Both come from the masters: a new challan
must be for a vehicle in the vehicle master, and a driver is picked from the driver master and kept by his
Truein ID. The old Excel list is typed by hand and goes back to vehicles since sold and drivers since left, so
an upload keeps such rows and marks them to fix instead of refusing them.

One challan number can carry several offences (the Excel has one row for each), so a row is a duplicate only
when the challan number and the offence are both the same.

Paid is set by hand only, with a proof of payment attached (``mark_paid``). An upload never sets or changes it.
A challan of an upload that is already in the register is left out unless the user chose to replace it; then
the file's filled cells overwrite the register and its empty cells keep what the register has.

The debit month is the salary month a challan's penalty is to be taken from. "Debited from the driver" is set
only when HR submits that month's salary (``mark_debited``), never by hand or by an upload; an admin reopening
the salary takes it back (``undo_debited``). A challan once debited keeps its driver, amount and debit month.
"""
from __future__ import annotations

import io
import re
import zipfile
from collections import Counter, defaultdict
from datetime import date, datetime, time
from difflib import SequenceMatcher

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy.orm import Session

from app.models import EeeTaxiChallan
from app.services.eee_taxi_cost_centres import normalize_vehicle_no
from app.services.eee_taxi_drivers import DriverRow, get_driver_rows
from app.services.eee_taxi_mis import id_key
from app.services.eee_taxi_vehicles import VehicleRow, get_vehicle_rows
from app.utils.clock import utcnow

STATUSES = ("Pending for Payment", "To be Sent to Virtual Court", "Sent to Virtual Court", "Sent to Court", "Disposed")
MAX_AMOUNT = 1_000_000
MAX_SHEET_ROWS = 20_000
# A typed name this close to exactly one master name is that driver ("Hemant Saxana" for "Hemant Kumar Saxena"
# is not: only a letter or two may differ). Checked on the 2023 list: 29 names placed, none of them doubtful.
NAME_CLOSE = 0.88
PLATE = re.compile(r"[A-Z]{2}\d{1,2}[A-Z]{0,3}\d{1,4}")
WHEN_LAYOUTS = ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%d/%m/%Y %H:%M:%S",
                "%d/%m/%Y %H:%M", "%d-%m-%Y %H:%M:%S", "%d-%m-%Y %H:%M", "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y")
NO_VEHICLE, NO_DRIVER, DRIVER_NOT_IN_MASTER = "Vehicle not in the vehicle master", "No driver named", "Driver not in the driver master"
# Sheet headings, lower case and single-spaced, to the field they fill.
HEADINGS = {"challan no": "challan_no", "notice no": "challan_no", "vehicle number": "vehicle_no",
            "offence date & time": "offence_at", "date": "stray_date", "time": "stray_time",
            "offence location": "location", "offence detail": "offence", "penalty amount (rs)": "amount",
            "status": "status", "driver name": "driver_name", "mobile no.": "driver_phone",
            "make payment": "payment_note", "challan done": "challan_done", "driver debit": "driver_debit"}


def challan_key(value: object) -> str:
    """A challan number as kept: no spaces, upper case, and not the '.0' Excel adds to a number."""
    text = re.sub(r"\s+", "", str(value if value is not None else "")).upper()
    return re.sub(r"\.0+$", "", text)


def parse_when(value: object) -> datetime | None:
    if isinstance(value, datetime):
        return value.replace(microsecond=0)
    if isinstance(value, date):
        return datetime.combine(value, time.min)
    text = " ".join(str(value or "").split())
    for layout in WHEN_LAYOUTS:
        try:
            return datetime.strptime(text, layout)
        except ValueError:
            continue
    return None


def challan_stamp(challan_no: str) -> datetime | None:
    """The time an e-challan number carries in its last twelve digits (DL302145 260316 123506 = 16 Mar 2026, 12:35:06)."""
    found = re.search(r"\d{12}$", challan_no) if len(challan_no) >= 18 else None
    try:
        return datetime.strptime(found.group(), "%y%m%d%H%M%S") if found else None
    except ValueError:
        return None


def sheet_when(value: object, challan_no: str, today: date) -> datetime | None:
    """The offence time of a row of the old Excel list. Excel has swapped day and month on some dates up to
    the 12th (12 June kept as 6 December): the challan number's own time settles it, and failing that a date
    still to come is turned round when that puts it in the past."""
    when, stamp = parse_when(value), challan_stamp(challan_no)
    swapped = when.replace(month=when.day, day=when.month) if when and when.day <= 12 else None
    if stamp and (when is None or stamp.date() in (when.date(), swapped.date() if swapped else None)):
        return stamp
    if when and swapped and when.date() > today >= swapped.date():
        return swapped
    return when


class ChallanIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    challan_no: str = Field(min_length=1, max_length=40)
    vehicle_no: str = Field(min_length=1, max_length=20)
    offence_at: str = Field(default="", max_length=30)
    location: str = Field(default="", max_length=255)
    offence: str = Field(default="", max_length=255)
    amount: int = Field(default=0, ge=0, le=MAX_AMOUNT)
    status: str = Field(default="", max_length=80)
    payment_note: str = Field(default="", max_length=120)
    driver_id: str = Field(default="", max_length=40)
    driver_name: str = Field(default="", max_length=120)
    debit_month: str = Field(default="", max_length=7)
    remarks: str = Field(default="", max_length=255)

    @field_validator("debit_month")
    @classmethod
    def a_month(cls, value: str) -> str:
        if value and not re.fullmatch(r"20\d{2}-(0[1-9]|1[0-2])", value):
            raise ValueError("The debit month is a month, such as 2026-11.")
        return value

    @field_validator("challan_no")
    @classmethod
    def tidy_number(cls, value: str) -> str:
        if not challan_key(value):
            raise ValueError("Enter the challan number.")
        return challan_key(value)

    @field_validator("vehicle_no")
    @classmethod
    def valid_plate(cls, value: str) -> str:
        plate = normalize_vehicle_no(value)
        if not PLATE.fullmatch(plate):
            raise ValueError("Enter a valid vehicle registration number.")
        return plate

    @field_validator("offence_at")
    @classmethod
    def a_real_time(cls, value: str) -> str:
        if value and parse_when(value) is None:
            raise ValueError("The offence date and time is not a date.")
        return value


def _digits(text: object) -> str:
    return re.sub(r"\D", "", str(text if text is not None else "").split(".")[0])[-10:]


def _squash(text: object) -> str:
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower())


class Masters:
    """The vehicle and driver masters, as a challan needs them."""

    def __init__(self, drivers: list[DriverRow], vehicles: list[VehicleRow]):
        self.plates = {normalize_vehicle_no(vehicle.vehicle_no) for vehicle in vehicles}
        # The make of each cab, for a report that groups by the model of car (Driver Revenue).
        self.makes = {normalize_vehicle_no(vehicle.vehicle_no): (vehicle.make or '').strip() for vehicle in vehicles}
        self.by_id = {id_key(driver.truein_id): driver for driver in drivers if id_key(driver.truein_id)}
        self.by_name: dict[str, list[DriverRow]] = defaultdict(list)
        self.by_phone: dict[str, list[DriverRow]] = defaultdict(list)
        self.by_uber_name: dict[str, list[DriverRow]] = defaultdict(list)
        for driver in self.by_id.values():
            self.by_name[_squash(driver.name)].append(driver)
            if _squash(driver.uber_name):
                self.by_uber_name[_squash(driver.uber_name)].append(driver)
            for phone in (driver.mobile, driver.alternate_mobile):
                if len(_digits(phone)) == 10:
                    self.by_phone[_digits(phone)].append(driver)
        self._close: dict[str, list[DriverRow]] = {}

    def _close_names(self, name: str) -> list[DriverRow]:
        """Master drivers whose name is the typed one but for a letter or two (kept, as a list has many repeats)."""
        typed = re.sub(r"[^a-z]", "", str(name or "").lower())
        if len(typed) < 5:
            return []
        if typed not in self._close:
            found = []
            for key, drivers in self.by_name.items():
                letters = re.sub(r"[^a-z]", "", key)
                match = SequenceMatcher(None, typed, letters)
                if match.real_quick_ratio() >= NAME_CLOSE and match.quick_ratio() >= NAME_CLOSE and match.ratio() >= NAME_CLOSE:
                    found += drivers
            self._close[typed] = found
        return self._close[typed]

    @classmethod
    def build(cls, db: Session) -> "Masters":
        return cls(get_driver_rows(db), get_vehicle_rows(db))

    def driver(self, driver_id: str, name: str, phone: str = "") -> tuple[str, str]:
        """(the master's Truein ID, the master's name) for a driver; ("", the name as typed) when the master
        has nobody it can be. A Driver ID that is given must be in the master."""
        if id_key(driver_id):
            found = self.by_id.get(id_key(driver_id))
            if found is None:
                raise ValueError(f"Driver ID {driver_id} is not in the driver master.")
            return found.truein_id, found.name
        same_phone = self.by_phone.get(_digits(phone), []) if len(_digits(phone)) == 10 else []
        # The Uber name the master gives a driver comes before his own name: HR set it for that one driver.
        uber_name = self.by_uber_name.get(_squash(name), []) if _squash(name) else []
        same_name = self.by_name.get(_squash(name), []) if _squash(name) else []
        for found in (same_phone, uber_name, same_name, [] if uber_name or same_name else self._close_names(name)):
            if len(found) == 1:
                return found[0].truein_id, found[0].name
        return "", name

    def issues(self, row: EeeTaxiChallan) -> list[str]:
        found = [] if row.vehicle_no in self.plates else [NO_VEHICLE]
        if not row.driver_id:
            found.append(DRIVER_NOT_IN_MASTER if row.driver_name else NO_DRIVER)
        elif id_key(row.driver_id) not in self.by_id:
            found.append(DRIVER_NOT_IN_MASTER)
        return found


def same_challan(db: Session, challan_no: str, offence: str, but_not: str = "") -> EeeTaxiChallan | None:
    """A challan already registered under this number for this offence."""
    for row in db.query(EeeTaxiChallan).filter(EeeTaxiChallan.challan_no == challan_no):
        if row.id != but_not and _squash(row.offence) == _squash(offence):
            return row
    return None


def month_text(month: str) -> str:
    """"2026-11" -> "Nov 2026"."""
    return datetime.strptime(month + "-01", "%Y-%m-%d").strftime("%b %Y") if month else ""


def apply(row: EeeTaxiChallan, data: ChallanIn, masters: Masters, editor: str, phone: str = "",
          locked_months: frozenset[str] | set[str] = frozenset()) -> EeeTaxiChallan:
    """Put ``data`` on ``row``, the driver as the master knows him. Raises ValueError for a Driver ID not in it,
    for a change to a challan already debited, and for a debit month whose salary is already submitted."""
    driver_id, driver_name = masters.driver(data.driver_id, data.driver_name, phone)
    if row.debited_in and (id_key(driver_id) != id_key(row.driver_id or "") or data.amount != row.amount
                           or data.debit_month != (row.debit_month or "")):
        raise ValueError(f"This challan was debited from the driver's {month_text(row.debit_month or '')} salary: "
                         "its driver, amount and debit month can no longer change.")
    if data.debit_month and data.debit_month != (row.debit_month or ""):
        if not driver_id:
            raise ValueError("Pick the driver from the driver master first: the debit month takes the penalty from his salary.")
        if data.debit_month in locked_months:
            raise ValueError(f"The {month_text(data.debit_month)} salary is already submitted. Pick a later month.")
    row.challan_no, row.vehicle_no = data.challan_no, data.vehicle_no
    row.offence_at = parse_when(data.offence_at) if data.offence_at else None
    row.location, row.offence, row.amount, row.status = data.location, data.offence, data.amount, data.status
    row.payment_note, row.remarks, row.debit_month = data.payment_note, data.remarks, data.debit_month or None
    row.paid, row.driver_debit = bool(row.paid), bool(row.driver_debit)   # never changed here: see mark_paid, mark_debited
    row.driver_id, row.driver_name = driver_id or None, driver_name
    row.updated_by, row.updated_at = editor, utcnow()
    return row


def _iso(when: datetime | None) -> str:
    return when.isoformat(timespec="minutes") if when else ""


def row_response(row: EeeTaxiChallan, masters: Masters) -> dict:
    return {"id": row.id, "challan_no": row.challan_no, "vehicle_no": row.vehicle_no, "offence_at": _iso(row.offence_at),
            "location": row.location, "offence": row.offence, "amount": row.amount, "status": row.status,
            "paid": bool(row.paid), "paid_at": _iso(row.paid_at), "paid_by": row.paid_by or "",
            "proof": {"name": row.proof_name, "type": row.proof_type} if row.proof_name else None,
            "payment_note": row.payment_note, "driver_id": row.driver_id or "",
            "driver_name": row.driver_name, "driver_debit": bool(row.driver_debit), "remarks": row.remarks,
            "debit_month": row.debit_month or "", "debit_locked": bool(row.debited_in),
            "source": row.source, "updated_at": _iso(row.updated_at or row.created_at), "updated_by": row.updated_by or "",
            "issues": masters.issues(row)}


def mark_paid(row: EeeTaxiChallan, proof_name: str, proof_type: str, note: str, editor: str) -> None:
    """Paid, by hand, once the proof is stored (the caller stores it and sets proof_key or proof_data)."""
    now = utcnow()
    row.paid, row.paid_at, row.paid_by = True, now, editor
    row.proof_name, row.proof_type = proof_name, proof_type
    row.payment_note = note or row.payment_note
    row.updated_by, row.updated_at = editor, now


def mark_unpaid(row: EeeTaxiChallan, editor: str) -> str | None:
    """Not paid after all: the proof goes too. Returns its storage key, to delete once committed."""
    stale = row.proof_key
    row.paid, row.paid_at, row.paid_by = False, None, None
    row.proof_name = row.proof_type = row.proof_key = None
    row.proof_data = None
    row.updated_by, row.updated_at = editor, utcnow()
    return stale


def lookups(db: Session, masters: Masters) -> dict:
    """What the form offers: vehicles and drivers from the masters, and the offences and statuses in use."""
    offences = [name for (name,) in db.query(EeeTaxiChallan.offence).distinct() if name]
    statuses = [name for (name,) in db.query(EeeTaxiChallan.status).distinct() if name]
    from app.services.eee_taxi_hiring import photo_ids   # the id of each driver's photo, shown in the form's driver list
    drivers = sorted(masters.by_id.values(), key=lambda driver: driver.name.lower())
    photos = photo_ids(db)
    return {"vehicles": sorted(masters.plates), "offences": sorted(offences)[:200],
            "statuses": list(dict.fromkeys([*STATUSES, *sorted(statuses)])),
            "drivers": [{"id": driver.truein_id, "name": driver.name, "active": driver.status != "Deactive",
                         "mobile": driver.mobile, "photo": photos.get(id_key(driver.truein_id))} for driver in drivers]}


# ---- the old Excel list ----

def _cell_text(value: object) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return " ".join(str(value if value is not None else "").split())


def _sheet_rows(sheet) -> list[dict]:
    """A sheet's rows by field, once a heading row naming the vehicle and the challan has been found."""
    fields: list[str] = []
    found = []
    for number, cells in enumerate(sheet.iter_rows(values_only=True), 1):
        if number > MAX_SHEET_ROWS:
            break
        if not fields:
            names = [HEADINGS.get(" ".join(str(cell or "").lower().split()), "") for cell in cells]
            fields = names if {"challan_no", "vehicle_no"} <= set(names) else []
            continue
        raw = {field: cell for field, cell in zip(fields, cells) if field and cell not in (None, "")}
        if raw:
            found.append({**raw, "_at": f"{sheet.title} row {number}"})
    return found


def _from_sheet(raw: dict) -> tuple[dict, str]:
    """(the fields of a challan, the driver's phone) from one sheet row. Some rows of the old list have the
    place and the offence typed one cell to the left, under Date and Time."""
    remarks = []
    amount = raw.get("amount", 0)
    if not isinstance(amount, (int, float)):
        remarks.append(f"Penalty in the sheet: {_cell_text(amount)}")
        amount = 0
    status = _cell_text(raw.get("status"))
    note = _cell_text(raw.get("payment_note")) or _cell_text(raw.get("challan_done"))   # a note only: never Paid
    if re.match(r"done|paid", status, re.I):
        status, note = "", note or status   # "DONE" typed under Status is a payment, not where the challan stands
    elif status and not re.search(r"court|pending|dispos", status, re.I):
        remarks.append(f"Status in the sheet: {status}")
        status = ""
    stray = [_cell_text(raw.get(key)) if isinstance(raw.get(key), str) else "" for key in ("stray_date", "stray_time")]
    when = sheet_when(raw.get("offence_at"), challan_key(_cell_text(raw.get("challan_no"))), date.today())
    return {"challan_no": _cell_text(raw.get("challan_no")), "vehicle_no": _cell_text(raw.get("vehicle_no")),
            "offence_at": when.isoformat() if when else "",
            "location": (_cell_text(raw.get("location")) or stray[0])[:255],
            "offence": (_cell_text(raw.get("offence")) or stray[1])[:255],
            "amount": max(0, min(int(round(amount)), MAX_AMOUNT)), "status": status[:80], "payment_note": note[:120],
            "driver_name": _cell_text(raw.get("driver_name"))[:120],
            "remarks": "; ".join(remarks)[:255]}, _cell_text(raw.get("driver_phone"))


def read_workbook(content: bytes) -> tuple[list[tuple[ChallanIn, str]], list[str]]:
    """Every challan row of an Excel list, with the driver's phone, and the rows that could not be read."""
    from openpyxl import load_workbook
    from openpyxl.utils.exceptions import InvalidFileException
    try:
        book = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except (InvalidFileException, zipfile.BadZipFile, KeyError, OSError, ValueError) as exc:
        raise ValueError("That file is not an Excel workbook (.xlsx).") from exc
    found, refused = [], []
    for sheet in book.worksheets:
        for raw in _sheet_rows(sheet):
            fields, phone = _from_sheet(raw)
            try:
                found.append((ChallanIn(**fields), phone))
            except ValidationError as exc:
                refused.append(f"{raw['_at']}: {exc.errors()[0]['msg'].removeprefix('Value error, ')}")
    return found, refused


def register_key(challan_no: str, offence: str) -> str:
    """One challan and offence, as the upload check names it to the page and back."""
    return f"{challan_no}|{_squash(offence)}"


def _replace_from_sheet(row: EeeTaxiChallan, data: ChallanIn, masters: Masters, editor: str, phone: str) -> bool:
    """The file overwrites the register, cell by cell: a filled cell replaces the register's value and an empty
    one keeps it. Paid is never touched. True when anything changed."""
    fields = ("vehicle_no", "offence_at", "location", "offence", "amount", "status", "payment_note", "driver_id",
              "driver_name", "remarks")
    before = tuple(getattr(row, name) for name in fields)
    when = parse_when(data.offence_at) if data.offence_at else None
    locked = bool(row.debited_in)   # debited from a salary: its driver and amount stay
    for name, value in (("vehicle_no", data.vehicle_no), ("offence_at", when), ("location", data.location),
                        ("offence", data.offence), ("amount", 0 if locked else data.amount), ("status", data.status),
                        ("payment_note", data.payment_note), ("remarks", data.remarks)):
        if value:
            setattr(row, name, value)
    if data.driver_name and not locked:
        driver_id, driver_name = masters.driver("", data.driver_name, phone)
        row.driver_id, row.driver_name = driver_id or None, driver_name
    changed = before != tuple(getattr(row, name) for name in fields)
    if changed:
        row.updated_by, row.updated_at = editor, utcnow()
    return changed


def _compare(row: EeeTaxiChallan, data: ChallanIn) -> dict:
    """A challan of the file that is already in the register, side by side, for the upload check."""
    return {"key": register_key(row.challan_no, row.offence), "challan_no": row.challan_no, "offence": row.offence,
            "vehicle_no": row.vehicle_no, "amount": row.amount, "file_amount": data.amount,
            "status": row.status, "file_status": data.status, "paid": bool(row.paid)}


def import_challans(db: Session, found: list[tuple[ChallanIn, str]], masters: Masters, editor: str,
                    replace: set[str] | frozenset[str] = frozenset()) -> dict:
    """Add the challans not registered yet; of those already registered, replace from the file the ones whose
    ``register_key`` is in ``replace`` and leave the others out (the caller commits or rolls back). Says what
    was found, with every challan already in the register listed for the user to decide on."""
    seen = {register_key(row.challan_no, row.offence): row for row in db.query(EeeTaxiChallan)}
    report = {"read": len(found), "added": 0, "replaced": 0, "replaced_same": 0, "left_out": 0, "repeated_in_file": 0,
              "amount": 0}
    existing, in_file = [], set()
    no_vehicle: Counter[str] = Counter()
    drivers = Counter()
    for data, phone in found:
        key = register_key(data.challan_no, data.offence)
        if key in in_file:
            report["repeated_in_file"] += 1
            continue
        in_file.add(key)
        if key in seen:
            existing.append(_compare(seen[key], data))
            if key not in replace:
                report["left_out"] += 1
            elif _replace_from_sheet(seen[key], data, masters, editor, phone):
                report["replaced"] += 1
            else:
                report["replaced_same"] += 1
            continue
        row = apply(EeeTaxiChallan(source="upload", created_by=editor, paid=False), data, masters, editor, phone)
        db.add(row)
        report["added"] += 1
        report["amount"] += row.amount
        if row.vehicle_no not in masters.plates:
            no_vehicle[row.vehicle_no] += 1
        drivers["matched" if row.driver_id else "not_in_master" if row.driver_name else "not_named"] += 1
    return {**report, "existing": existing,
            "vehicles_not_in_master": [{"vehicle_no": plate, "challans": count} for plate, count in no_vehicle.most_common()],
            "drivers_matched": drivers["matched"], "drivers_not_in_master": drivers["not_in_master"],
            "drivers_not_named": drivers["not_named"]}


def debits_by_driver(db: Session, month: str) -> dict[str, list[dict]]:
    """The challans to be taken from each driver's salary of ``month`` ("2026-11"), by ``id_key`` of the driver.
    Used by the HR salary sheet for the Challan debit column."""
    rows = db.query(EeeTaxiChallan.id, EeeTaxiChallan.driver_id, EeeTaxiChallan.challan_no, EeeTaxiChallan.offence,
                    EeeTaxiChallan.amount).filter(EeeTaxiChallan.debit_month == month, EeeTaxiChallan.driver_id.isnot(None))
    found: dict[str, list[dict]] = defaultdict(list)
    for challan_id, driver_id, challan_no, offence, amount in rows:
        found[id_key(driver_id)].append({"id": challan_id, "challan_no": challan_no, "offence": offence, "amount": amount})
    return dict(found)


def mark_debited(db: Session, challan_ids: list[str], submission_id: str, editor: str) -> int:
    """The challans taken from a submitted salary: debited from the driver, by that submission."""
    now = utcnow()
    rows = db.query(EeeTaxiChallan).filter(EeeTaxiChallan.id.in_(challan_ids)).all() if challan_ids else []
    for row in rows:
        row.driver_debit, row.debited_in, row.updated_by, row.updated_at = True, submission_id, editor, now
    return len(rows)


def undo_debited(db: Session, submission_id: str, editor: str) -> int:
    """A reopened salary gives its challans back: not debited until the month is submitted again."""
    now = utcnow()
    rows = db.query(EeeTaxiChallan).filter(EeeTaxiChallan.debited_in == submission_id).all()
    for row in rows:
        row.driver_debit, row.debited_in, row.updated_by, row.updated_at = False, None, editor, now
    return len(rows)


def challans_by_driver(db: Session, month: str) -> dict[str, list[dict]]:
    """The challans whose debit month is ``month`` ("2026-11"), by ``id_key`` of the driver: the same challans as
    the Challan debit, so a challan taken from a month's salary also costs that month's quality incentive (the
    user, 7 Dec 2026), whatever its offence date. Used by the HR salary sheet for the quality incentive."""
    rows = db.query(EeeTaxiChallan.driver_id, EeeTaxiChallan.challan_no, EeeTaxiChallan.offence, EeeTaxiChallan.amount,
                    EeeTaxiChallan.offence_at).filter(EeeTaxiChallan.debit_month == month,
                                                      EeeTaxiChallan.driver_id.isnot(None)).all()
    found: dict[str, list[dict]] = defaultdict(list)
    for driver_id, challan_no, offence, amount, offence_at in rows:
        found[id_key(driver_id)].append({"challan_no": challan_no, "offence": offence, "amount": amount,
                                         "date": offence_at.date().isoformat() if offence_at else ""})
    return dict(found)
