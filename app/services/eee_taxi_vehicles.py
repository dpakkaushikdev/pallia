"""The vehicle master, and vehicle labels shared by invoice PDFs and Tally XML.

A cab is a row of ``eee_taxi_vehicles`` since Q-18 (25 Dec 2026): ``app.services.master_rows`` reads and writes it, and
the functions here hand out and take the same ``VehicleRow`` as when the master was one JSON list."""
from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy.orm import Session

from app.models import EeeTaxiVehicle, EeeTaxiVehicleMaster
from app.services.eee_taxi_cost_centres import normalize_vehicle_no
from app.services.master_rows import Change, Master, Refused
from app.utils.clock import utcnow

CSV_FIELDS = {
    "vehicle_no": "Vehicle Number Plate", "availability": "Availability",
    "pollution_expiry": "Pollution Expiry", "make": "Make", "registration_date": "Regn Date",
    "chassis_no": "Chassis no.", "engine_no": "Engine no.",
    # AppSheet's vehicle master kept these too (the user, 18 Dec 2026): the papers' validity and the cab's attachment.
    "fitness_expiry": "Fitness Exp", "insurance_expiry": "Insurance Exp", "tax_expiry": "Tax Expiry",
    "dispatcher": "Dispatcher", "customer": "Customer",
    # The insurer and the policy of the cab (the user, 29 Dec 2026, from the FITNESS & INSURANCE REPORT).
    "insurance_provider": "Insurance Provider", "insurance_policy": "Policy Number",
}
DEFAULT_CSV = Path(__file__).resolve().parents[1] / "templates" / "vehicle_master.csv"
AVAILABILITY = ("Available", "Not Available")
EXPIRY_FIELDS = ("insurance_expiry", "fitness_expiry", "tax_expiry", "pollution_expiry")
DATE_FIELDS = ("registration_date", *EXPIRY_FIELDS)
_DATE_SHAPES = ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d.%m.%Y", "%d/%m/%y")


def tidy_date(text: object) -> str:
    """A date typed or imported in another shape is kept as DD/MM/YYYY; anything else stays as typed, so a master
    saved before this rule still loads."""
    text = " ".join(str(text or "").split())
    for shape in _DATE_SHAPES:
        try:
            return datetime.strptime(text[:10] if shape == "%Y-%m-%d" else text, shape).strftime("%d/%m/%Y")
        except ValueError:
            continue
    return text


def date_of(text: object) -> date | None:
    """The DD/MM/YYYY date a row holds, or None when the cell is empty or not a date."""
    try:
        return datetime.strptime(tidy_date(text), "%d/%m/%Y").date()
    except ValueError:
        return None


class VehicleRow(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    vehicle_no: str = Field(min_length=1, max_length=20)
    make: str = Field(min_length=1, max_length=100)
    availability: str = Field(default="", max_length=100)
    pollution_expiry: str = Field(default="", max_length=40)
    registration_date: str = Field(default="", max_length=40)
    chassis_no: str = Field(default="", max_length=100)
    engine_no: str = Field(default="", max_length=100)
    fitness_expiry: str = Field(default="", max_length=40)
    insurance_expiry: str = Field(default="", max_length=40)
    tax_expiry: str = Field(default="", max_length=40)
    dispatcher: str = Field(default="", max_length=40)     # AppSheet's dispatcher group of the cab (A or B)
    customer: str = Field(default="", max_length=60)       # the client the cab is attached to (AD-HOC, TATA-PLAY)
    insurance_provider: str = Field(default="", max_length=120)   # who insures the cab
    insurance_policy: str = Field(default="", max_length=60)      # the policy number

    @field_validator(*DATE_FIELDS)
    @classmethod
    def tidy_dates(cls, value):
        return tidy_date(value)

    @field_validator("vehicle_no")
    @classmethod
    def valid_plate(cls, value):
        value = normalize_vehicle_no(value)
        if not re.fullmatch(r"[A-Z]{2}\d{1,2}[A-Z]{0,3}\d{1,4}", value):
            raise ValueError("Enter a valid vehicle registration number.")
        return value


class VehicleRows(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rows: list[VehicleRow] = Field(min_length=1, max_length=2000)

    @model_validator(mode="after")
    def unique_plates(self):
        seen = set()
        for row in self.rows:
            if row.vehicle_no in seen:
                raise ValueError(f"Vehicle {row.vehicle_no} appears more than once.")
            seen.add(row.vehicle_no)
        return self


def parse_vehicle_csv(data: bytes) -> list[VehicleRow]:
    try:
        reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
        if not reader.fieldnames or not {"Vehicle Number Plate", "Make"} <= set(reader.fieldnames):
            raise ValueError("CSV must contain Vehicle Number Plate and Make columns.")
        rows = []
        for line, raw in enumerate(reader, 2):
            if not any(raw.values()):
                continue
            if len(rows) >= 2000:
                raise ValueError("Vehicle master cannot exceed 2000 vehicles.")
            try:
                rows.append(VehicleRow(**{key: raw.get(column) or "" for key, column in CSV_FIELDS.items()}))
            except ValueError as exc:
                raise ValueError(f"CSV row {line}: {exc}") from exc
        return VehicleRows(rows=rows).rows
    except UnicodeError as exc:
        raise ValueError("Save the vehicle master as a UTF-8 CSV file.") from exc


VEHICLES = Master(EeeTaxiVehicle, EeeTaxiVehicleMaster, key="vehicle_no", row=VehicleRow, name="vehicle master")


def get_vehicle_rows(db: Session) -> list[VehicleRow]:
    rows = VEHICLES.read(db)
    if not rows:
        return parse_vehicle_csv(DEFAULT_CSV.read_bytes())   # no master saved on this database yet: the fleet's own list
    # Upgrade copies saved before the fleet make correction as well as
    # the bundled CSV, without replacing any other vehicle details.
    for row in rows:
        if row.make == "TIGOR- XR":
            row.make = "TIGOR-EV"
    return rows


def vehicle_make_map(db: Session | None = None) -> dict[str, str]:
    rows = get_vehicle_rows(db) if db is not None else parse_vehicle_csv(DEFAULT_CSV.read_bytes())
    return {row.vehicle_no: row.make for row in rows}


def vehicle_display_name(vehicle_no: str, master: dict[str, str] | None = None) -> str:
    master = vehicle_make_map() if master is None else master
    plate = normalize_vehicle_no(vehicle_no)
    make = master.get(plate, "")
    return f"{plate}({make})" if make else vehicle_no.strip()


def save_vehicle_rows(db: Session, rows: list[VehicleRow], editor: str, commit: bool = True) -> None:
    """The master becomes this list: an import, a loader, or a page left open since before Q-18. A cab the list does
    not name is deleted; of a cab it does, only what differs from the table is written."""
    VEHICLES.write(db, VEHICLES.read(db), VehicleRows(rows=list(rows)).rows, editor)
    if commit:
        db.commit()


def change_vehicle_rows(db: Session, changes: list[Change], editor: str, commit: bool = True) -> None:
    """Add, Edit and Delete on a row of the page: those cabs alone are written, so what somebody else did to another
    cab since this page was opened stays. ``Refused`` says why a change cannot be taken."""
    changes = [Change(normalize_vehicle_no(change.was), change.row, change.seen) for change in changes]
    after = VEHICLES.changed(get_vehicle_rows(db), changes)
    if not after:
        raise Refused("The vehicle master cannot be left with no vehicle.")
    VEHICLES.write(db, VEHICLES.read(db), VehicleRows(rows=after).rows, editor)
    if commit:
        db.commit()


def set_availability(db: Session, vehicle_no: str, available: bool, editor: str, commit: bool = True) -> bool:
    """Mark one cab Available or Not Available, leaving every other detail of the master alone.

    The hub gate calls it (the user, 18 Dec 2026: "this Availability and Unavailability data was linked with the
    IN/OUT in appsheet app"), so a cab out of the hub is not available and is again when it comes in. Says whether
    anything changed. ``commit`` is False from the gate, so the cab and the gate entry are saved in one go.
    """
    plate = normalize_vehicle_no(vehicle_no)
    want = AVAILABILITY[0] if available else AVAILABILITY[1]
    rows = get_vehicle_rows(db)
    found = next((row for row in rows if row.vehicle_no == plate), None)
    if found is None or found.availability == want:
        return False
    found.availability = want
    # One column of one row: two guards sending two cabs out at the same moment no longer undo each other.
    VEHICLES.write(db, VEHICLES.read(db), rows, editor)
    if commit:
        db.commit()
    return True


# ---- the dispatchers a cab can be assigned to (the user, 18 Dec 2026) ----
# "Dispatcher is the name of dispatcher under which the cab is assigned keep the column with a drop down of
# dispatcher names to select from." A list an admin keeps, on the master's own row, offered on the cab's form.
MAX_DISPATCHERS = 60


def tidy_dispatchers(names: list[str]) -> list[str]:
    """The list as it is kept: trimmed, blanks dropped, the same name once (whatever its case), in the order given."""
    out: list[str] = []
    seen: set[str] = set()
    for name in names:
        text = " ".join(str(name or "").split())[:60]
        if not text or text.lower() in seen:
            continue
        seen.add(text.lower())
        out.append(text)
    if len(out) > MAX_DISPATCHERS:
        raise ValueError(f"Keep at most {MAX_DISPATCHERS} dispatchers.")
    return out


def get_dispatchers(db: Session) -> list[str]:
    stored = db.get(EeeTaxiVehicleMaster, 1)
    return tidy_dispatchers(list(stored.dispatchers)) if stored is not None and stored.dispatchers else []


def save_dispatchers(db: Session, names: list[str], editor: str, commit: bool = True) -> list[str]:
    tidied = tidy_dispatchers(names)
    stored = db.get(EeeTaxiVehicleMaster, 1)
    if stored is None:
        # No master saved on this database yet: the fleet's own list is written out, and its record made with it.
        VEHICLES.write(db, VEHICLES.read(db), get_vehicle_rows(db), editor)
        stored = db.get(EeeTaxiVehicleMaster, 1)
    stored.dispatchers = tidied
    stored.updated_by = editor
    stored.updated_at = utcnow()
    if commit:
        db.commit()
    return tidied
