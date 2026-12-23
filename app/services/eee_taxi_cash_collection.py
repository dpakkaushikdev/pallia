"""EEE-Taxi -> Operations -> Cash Collection: what a driver hands in at the branch for a client's rides.

It takes over the AppSheet form "Cash Collection Form". A collection names a driver from the driver master and
one client (Uber, MMT, Rapido or Daily Rental); the client decides the fields: its cash, its online payment with
the order ID and a photo of it, and for Daily Rental the cab. Every collection also has the parking or toll and
other expenses the driver paid, with a photo. AppSheet's older form had all the clients at once, so a row loaded
from it can carry money on several clients (``client`` empty).

Nothing here touches the salary yet: Cash Pending is still loaded from the ops team's cash sheet.
"""
from __future__ import annotations

import re
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from sqlalchemy.orm import Session

from app.models import EeeTaxiCashCollection, EeeTaxiCashFile
from app.services.eee_taxi_driver_entries import BRANCHES, now_ist
from app.services.eee_taxi_drivers import DriverRow
from app.services.eee_taxi_mis import id_key
from app.utils.clock import utcnow

# The form's clients and the column prefix each one's money is kept under.
CLIENTS = {"Uber": "uber", "MMT": "mmt", "Rapido": "rapido", "Daily Rental": "rental"}
DAILY_RENTAL = "Daily Rental"
SEVERAL = "Several"            # an AppSheet row with money on more than one client
ONLINE, EXPENSE = "online", "expense"
FILE_KINDS = (ONLINE, EXPENSE)
MAX_AMOUNT = 1_000_000


def _one_line(value: str) -> str:
    return " ".join(str(value or "").split())


class CollectionIn(BaseModel):
    """A collection as the form sends it: one client's money and the expenses."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    collected_date: date
    branch: str = Field(max_length=40)
    driver_id: str = Field(default="", max_length=40)
    client: str
    cash: int = Field(default=0, ge=0, le=MAX_AMOUNT)
    online: int = Field(default=0, ge=0, le=MAX_AMOUNT)
    order_id: str = Field(default="", max_length=60)
    vehicle_no: str = Field(default="", max_length=20)
    parking_toll: int = Field(default=0, ge=0, le=MAX_AMOUNT)
    misc_expense: int = Field(default=0, ge=0, le=MAX_AMOUNT)
    remarks: str = Field(default="", max_length=500)

    @field_validator("branch")
    @classmethod
    def a_known_branch(cls, value: str) -> str:
        for branch in BRANCHES:
            if branch.lower() == value.lower():
                return branch
        raise ValueError("Pick the branch: " + " or ".join(BRANCHES) + ".")

    @field_validator("client")
    @classmethod
    def a_known_client(cls, value: str) -> str:
        for client in CLIENTS:
            if client.lower() == value.lower():
                return client
        raise ValueError("Pick the client: " + ", ".join(CLIENTS) + ".")

    @field_validator("vehicle_no")
    @classmethod
    def a_plate(cls, value: str) -> str:
        return re.sub(r"[^A-Z0-9]", "", value.upper())

    @field_validator("order_id", "remarks")
    @classmethod
    def tidy(cls, value: str) -> str:
        return _one_line(value)


def clients_of(row: EeeTaxiCashCollection) -> list[str]:
    """The clients a row has money or an order ID on."""
    return [client for client, key in CLIENTS.items()
            if getattr(row, f"{key}_cash") or getattr(row, f"{key}_online") or getattr(row, f"{key}_order")]


def client_of(row: EeeTaxiCashCollection) -> str:
    """The row's client: its own, else the one an AppSheet row has money on ("Several", or "" when none)."""
    if row.client:
        return row.client
    found = clients_of(row)
    return found[0] if len(found) == 1 else SEVERAL if found else ""


def can_edit(row: EeeTaxiCashCollection) -> bool:
    """The form handles one client: an AppSheet row with money on several is shown, not changed."""
    return client_of(row) != SEVERAL


def appsheet_photos(row: EeeTaxiCashCollection) -> dict[str, bool]:
    """Which photos an AppSheet row has in AppSheet (by their file names): they count as attached."""
    names = row.source_files or ""
    return {ONLINE: any(f"Evidence {word}" in names or f"Evidense {word}" in names for word in ("Uber", "MMT", "Rapido", "Daily Rental")),
            EXPENSE: "Expense Evidence" in names}


def apply(row: EeeTaxiCashCollection, data: CollectionIn, drivers: dict[str, DriverRow], editor: str,
          files: dict[str, bool], override: bool = False) -> None:
    """Put the form's values on ``row`` (new when it has no created_at yet). Raises ``ValueError`` with a message.
    ``files``: whether the collection has (or is being sent) an online photo and an expense photo. ``override``
    is an admin's (the user, 16 Dec 2026): an AppSheet row with money on several clients may be changed, and
    then keeps the one client of the form, the others cleared as for any row."""
    new = not row.created_at
    if not new and not can_edit(row) and not override:
        raise ValueError("This collection from AppSheet has money on several clients: it cannot be changed here. An admin can.")
    same_driver = not new and id_key(data.driver_id) == id_key(row.driver_id or "")
    driver = drivers.get(id_key(data.driver_id)) if data.driver_id else None
    if driver is None and not same_driver:
        raise ValueError("Pick the driver from the list: drivers come from the driver master.")
    if data.collected_date > now_ist().date():
        raise ValueError("The date cannot be in the future.")
    if data.client == DAILY_RENTAL and not data.vehicle_no:
        raise ValueError("Enter the vehicle number of the cab rented.")
    if not (data.cash or data.online or data.parking_toll or data.misc_expense):
        raise ValueError("Enter the cash, the online amount or the expenses: all of them are 0.")
    if data.online and not data.order_id:
        raise ValueError(f"Enter the order ID of the {data.client} online payment.")
    # As in AppSheet, a photo is asked for only when its amount is filled (the user, 8 Dec 2026).
    if data.online and not files.get(ONLINE):
        raise ValueError(f"Attach the photo of the {data.client} online payment.")
    if (data.parking_toll or data.misc_expense) and not files.get(EXPENSE):
        raise ValueError("Attach the expense evidence: a photo of the parking, toll or other expense.")
    if driver is not None:
        row.driver_id, row.driver_name, row.driver_code = driver.truein_id, driver.name, driver.driver_id or row.driver_code
    for key in CLIENTS.values():   # one client a collection: the others are cleared
        setattr(row, f"{key}_cash", 0)
        setattr(row, f"{key}_online", 0)
        setattr(row, f"{key}_order", "")
    key = CLIENTS[data.client]
    setattr(row, f"{key}_cash", data.cash)
    setattr(row, f"{key}_online", data.online)
    setattr(row, f"{key}_order", data.order_id if data.online else "")
    row.client, row.branch = data.client, data.branch
    row.vehicle_no = data.vehicle_no if data.client == DAILY_RENTAL else ""
    row.parking_toll, row.misc_expense, row.remarks = data.parking_toll, data.misc_expense, data.remarks
    clock = row.collected_at.time() if row.collected_at else now_ist().time()
    row.collected_at = datetime.combine(data.collected_date, clock)
    row.updated_by, row.updated_at = editor, utcnow()


def _money(row: EeeTaxiCashCollection) -> dict:
    return {client: {"cash": getattr(row, f"{key}_cash"), "online": getattr(row, f"{key}_online"),
                     "order": getattr(row, f"{key}_order")} for client, key in CLIENTS.items()}


def row_response(row: EeeTaxiCashCollection, files: list[EeeTaxiCashFile], drivers: dict[str, DriverRow]) -> dict:
    money = _money(row)
    driver = drivers.get(id_key(row.driver_id)) if row.driver_id else None
    in_master = driver is not None
    return {
        "id": row.id, "collected_at": row.collected_at.isoformat(timespec="minutes"), "branch": row.branch,
        "driver_id": row.driver_id or "", "driver_name": row.driver_name, "client": client_of(row),
        # The driver's mobile is the master's, never typed here (the user, 23 Dec 2026: "driver contact column
        # ... next to driver ID" on the Excel); a driver the master cannot place has none.
        "driver_mobile": (driver.mobile or "") if driver else "",
        "vehicle_no": row.vehicle_no, "money": money,
        "cash": sum(one["cash"] for one in money.values()), "online": sum(one["online"] for one in money.values()),
        "order_ids": ", ".join(one["order"] for one in money.values() if one["order"]),
        "parking_toll": row.parking_toll, "misc_expense": row.misc_expense, "remarks": row.remarks,
        "files": [{"id": file.id, "kind": file.kind, "name": file.proof_name,
                   "image": (file.proof_type or "").startswith("image/")} for file in files],
        "in_appsheet": bool(row.source_files), "appsheet_photos": appsheet_photos(row), "source": row.source, "editable": can_edit(row),
        "entered_by": row.entered_by_name or row.created_by,
        "issues": [] if in_master else ["Driver not in the driver master"],
    }


def lookups(db: Session, drivers: dict[str, DriverRow]) -> dict:
    """What the form offers: the drivers of the master (each with the id of his photo), the branches and the clients."""
    from app.services.eee_taxi_hiring import photo_ids
    from app.services.eee_taxi_rental import current_vehicles
    people = sorted(drivers.values(), key=lambda driver: (driver.status == "Deactive", driver.name.lower()))
    photos, cabs = photo_ids(db), current_vehicles(db)
    return {"drivers": [{"id": driver.truein_id, "name": driver.name, "active": driver.status != "Deactive",
                         "mobile": driver.mobile, "photo": photos.get(id_key(driver.truein_id)),
                         # a Daily Rental driver's cab, for the form's vehicle number (app.services.eee_taxi_rental)
                         "rental_vehicle": cabs.get(id_key(driver.truein_id))} for driver in people],
            "branches": list(BRANCHES), "clients": list(CLIENTS)}


def import_rows(db, found: list[dict], loader: str) -> dict:
    """Add AppSheet's rows, or bring those added before up to date. A row is known by its ``source_id``; one a
    person has since changed here is left alone, and nothing is ever removed."""
    known = {row.source_id: row for row in db.query(EeeTaxiCashCollection).filter(EeeTaxiCashCollection.source_id.isnot(None))}
    added = updated = same = left_alone = 0
    for values in found:
        row = known.get(values["source_id"])
        if row is None:
            row = EeeTaxiCashCollection(**values, source="appsheet", created_by=loader, updated_by=loader, updated_at=utcnow())
            db.add(row)
            known[row.source_id] = row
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


# ---- the Excel download (the user, 17 Dec 2026: "need date based filter to download cash collection excel file") ----

# (key of row_response, heading, kind): "money" is a rupee column, "date" the day and time of the collection.
EXPORT_COLUMNS = (
    ("collected_at", "Date", "date"),
    ("branch", "Branch", ""),
    ("driver_name", "Driver", ""),
    ("driver_id", "Driver ID", ""),
    ("driver_mobile", "Driver contact", ""),
    ("client", "Client", ""),
    ("vehicle_no", "Vehicle No.", ""),
    ("cash", "Cash", "money"),
    ("online", "Online", "money"),
    ("order_ids", "Order ID", ""),
    ("parking_toll", "Parking/Toll", "money"),
    ("misc_expense", "Misc. expense", "money"),
    ("total", "Total handed in", "money"),
    ("photos", "Photos", ""),
    ("remarks", "Remarks", ""),
    ("entered_by", "Entered by", ""),
)


def export_row(shown: dict) -> dict:
    """One collection as the sheet shows it. Total is cash + online + the expenses the driver paid, the figure the
    phone's card shows (the user, 16 Dec 2026)."""
    return {
        **shown,
        "total": shown["cash"] + shown["online"] + shown["parking_toll"] + shown["misc_expense"],
        "photos": "Kept here" if shown["files"] else "In AppSheet" if shown["in_appsheet"] else "None",
    }


def collections_workbook(rows: list[dict]) -> bytes:
    """The collections of the dates chosen, oldest first, one row each, with a Total line at the foot."""
    import io

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    book = Workbook()
    sheet = book.active
    sheet.title = "Cash Collection"
    sheet.append([heading for _key, heading, _kind in EXPORT_COLUMNS])
    for cell in sheet[1]:
        cell.font = Font(name="Arial", size=10, bold=True)
        cell.fill = PatternFill("solid", fgColor="FFE600")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for shown in rows:
        line = export_row(shown)
        sheet.append([datetime.fromisoformat(line[key]) if kind == "date" else line.get(key, "")
                      for key, _heading, kind in EXPORT_COLUMNS])
    money = [index for index, (_k, _h, kind) in enumerate(EXPORT_COLUMNS, 1) if kind == "money"]
    if rows:
        sheet.append([])
        total_at = sheet.max_row + 1
        sheet.cell(row=total_at, column=1, value=f"Total of {len(rows)} collections").font = Font(bold=True)
        for index in money:
            letter = get_column_letter(index)
            cell = sheet.cell(row=total_at, column=index, value=f"=SUM({letter}2:{letter}{len(rows) + 1})")
            cell.font = Font(bold=True)
    for index, (_key, _heading, kind) in enumerate(EXPORT_COLUMNS, 1):
        letter = get_column_letter(index)
        sheet.column_dimensions[letter].width = 22 if kind == "date" else 16
        if kind == "date":
            for cell in sheet[letter][1:]:
                cell.number_format = "dd-mm-yyyy hh:mm"
    sheet.freeze_panes = "A2"
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
