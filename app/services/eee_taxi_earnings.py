"""EEE-Taxi -> Uber & Rapido: what each driver earned on Uber and on Rapido, day by day.

Uber's figures come from the "driver performance" file of its portal: one row a driver, no date inside (the day is
in the file's name) and no Driver ID (the driver is found by phone in the driver master). Rapido's are typed in from
its portal. A driver has one row a day on each platform; the Driver Revenue report reads them.
"""
from __future__ import annotations

import csv
import io
import re
from itertools import islice
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Literal

from openpyxl import load_workbook
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.models import EeeTaxiPlatformEarning as Earning
from app.services.eee_taxi_challans import Masters, _digits, _squash
from app.services.eee_taxi_mis import id_key

UBER, RAPIDO = "uber", "rapido"
PLATFORM_NAMES = {UBER: "Uber", RAPIDO: "Rapido"}
# The columns only Uber gives, as (key kept in ``details``, heading in Uber's file and in the revenue report).
UBER_DETAILS = (("earnings_per_hour", "Earnings / hr"), ("cash_collected", "Cash Collected"), ("trips_per_hour", "Trips / hr"),
                ("hours_on_trip", "Hours on Trip"), ("hours_on_job", "Hours on Job"),
                ("confirmation_rate", "Confirmation Rate"), ("cancellation_rate", "Cancellation Rate"))
UBER_NEEDED = ("Driver Phone", "Total Earnings", "Hours Online", "Trips Taken")
MAX_FILE_ROWS = 2000
MAX_FILE_COLUMNS = 40
MAX_LIST_ROWS = 6000   # a month is about 900 rows


class EarningIn(BaseModel):
    """One driver's day on a platform, as typed in the form."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    platform: Literal["uber", "rapido"]
    day: date
    driver_id: str = Field(min_length=1, max_length=40)
    earnings: float = Field(ge=0, le=1_000_000)
    hours: float = Field(default=0, ge=0, le=24)
    trips: int | None = Field(default=None, ge=0, le=500)


@dataclass(frozen=True)
class Found:
    """One driver's day on a platform, as read from a file."""
    platform: str
    day: date
    name: str
    phone: str
    earnings: float
    hours: float
    trips: int | None
    driver_id: str = ""
    details: dict = field(default_factory=dict)


def number(value: object) -> float:
    """A cell as a number; an empty or unreadable cell is 0."""
    try:
        found = float(str(value if value is not None else "").replace(",", "").strip() or 0)
    except ValueError:
        return 0.0
    return found if found == found and abs(found) != float("inf") else 0.0


def _is_number(value: object) -> bool:
    text = str(value if value is not None else "").replace(",", "").strip()
    try:
        return not text or float(text) == float(text)
    except ValueError:
        return False


def place(masters: Masters, driver_id: str, name: str, phone: str) -> tuple[str, str]:
    """(the master's Truein ID, the master's name); ("", the name as typed) when the master has nobody it can be."""
    try:
        return masters.driver(driver_id, name, phone)
    except ValueError:   # a Driver ID the master does not have: the phone or the name may still say who it is
        return masters.driver("", name, phone)


def driver_key(driver_id: str, name: str, phone: str) -> str:
    if id_key(driver_id):
        return id_key(driver_id)
    return f"P{_digits(phone)}" if len(_digits(phone)) == 10 else f"N{_squash(name)}"[:80]


# ---- Uber's file ----

def uber_days(filename: str) -> tuple[date, int] | None:
    """(the day, how many days the file covers) from a name like '20261202-20261203-driver_performance-...'."""
    match = re.search(r"(\d{8})-(\d{8})", filename or "")
    if not match:
        return None
    try:
        start, end = (datetime.strptime(text, "%Y%m%d").date() for text in match.groups())
    except ValueError:
        return None
    return start, max((end - start).days, 1)


def _file_rows(content: bytes, filename: str) -> list[dict]:
    """The file's rows as heading -> cell, from Uber's .csv or the same sheet saved as .xlsx."""
    if filename.lower().endswith(".xlsx"):
        book = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        try:   # only as many rows and columns as Uber's file can have are read, whatever the sheet claims to hold
            cells = islice(book.worksheets[0].iter_rows(values_only=True, max_col=MAX_FILE_COLUMNS), MAX_FILE_ROWS + 1)
            rows = [[("" if cell is None else str(cell)).strip() for cell in row] for row in cells]
        finally:
            book.close()
    else:
        rows = [[cell.strip() for cell in row] for row in csv.reader(io.StringIO(content.decode("utf-8-sig", errors="replace")))]
    rows = [row for row in rows if any(row)]
    if not rows:
        return []
    return [dict(zip(rows[0], row)) for row in rows[1:MAX_FILE_ROWS + 1]]


def read_uber_file(content: bytes, filename: str, day: date) -> list[Found]:
    """The drivers of Uber's driver performance file who were online that day (a row of all zeros is nobody)."""
    rows = _file_rows(content, filename)
    missing = [heading for heading in UBER_NEEDED if not rows or heading not in rows[0]]
    if missing:
        raise ValueError("This is not Uber's driver performance file: it has no column " + ", ".join(missing) + ".")
    found = []
    for line, row in enumerate(rows, 2):
        for heading in ("Total Earnings", "Hours Online"):   # a cell that is not a number must not pass as "not online"
            if not _is_number(row[heading]):
                raise ValueError(f"Row {line} of the file: {heading} is {row[heading]!r}, which is not a number.")
        earnings, hours = number(row["Total Earnings"]), number(row["Hours Online"])
        if earnings <= 0 and hours <= 0:
            continue
        names = [part for part in (row.get("Driver first name", ""), row.get("Driver surname", "")) if part and part != "-"]
        if len(names) == 2 and names[0].lower().endswith(names[1].lower()):   # "KM ANEETA" + "ANEETA"
            names = names[:1]
        found.append(Found(UBER, day, " ".join(names), row["Driver Phone"], earnings, hours, int(number(row["Trips Taken"])),
                           details={key: number(row.get(heading)) for key, heading in UBER_DETAILS}))
    return found


# ---- saving ----

def _same(row: Earning, item: Found) -> bool:
    return (round(float(row.earnings or 0), 2) == round(item.earnings, 2) and round(float(row.hours or 0), 2) == round(item.hours, 2)
            and row.trips == item.trips and (row.details or {}) == item.details)


def _merged(first: Found, second: Found) -> Found:
    """Two rows for the same driver, day and platform in one file count as one."""
    trips = None if first.trips is None and second.trips is None else (first.trips or 0) + (second.trips or 0)
    details = {key: round(first.details.get(key, 0) + second.details.get(key, 0), 2) for key in {**first.details, **second.details}}
    return Found(first.platform, first.day, first.name, first.phone, first.earnings + second.earnings, first.hours + second.hours,
                 trips, first.driver_id, details)


def save_found(db: Session, items: list[Found], masters: Masters, editor: str, source: str) -> dict:
    """Adds the rows that are new and updates those that changed; nothing is removed. The caller commits."""
    wanted: dict[tuple, tuple[Found, str, str]] = {}
    repeated = 0
    for item in items:
        driver_id, name = place(masters, item.driver_id, item.name, item.phone)
        key = (item.platform, item.day, driver_key(driver_id, name, item.phone))
        if key in wanted:
            repeated += 1
            item = _merged(wanted[key][0], item)
        wanted[key] = (item, driver_id, name)
    days = {key[1] for key in wanted}
    stored = {(row.platform, row.day, row.driver_key): row
              for row in (db.query(Earning).filter(Earning.day >= min(days), Earning.day <= max(days)) if days else [])}
    report = {"read": len(items), "added": 0, "updated": 0, "same": 0, "repeated_in_file": repeated, "amount": 0.0, "not_in_master": []}
    now = datetime.utcnow()
    for key, (item, driver_id, name) in wanted.items():
        row = stored.get(key)
        if row is None and driver_id:
            # Saved before the driver master had this driver, under the phone or the name: the same row, now placed.
            row = stored.pop((item.platform, item.day, driver_key("", item.name, item.phone)), None)
            if row is not None:
                row.driver_key = key[2]
        report["amount"] += item.earnings
        if not driver_id:
            report["not_in_master"].append(f"{name} ({_digits(item.phone) or 'no phone'})")
        if row is not None and _same(row, item) and (row.driver_id or "") == driver_id:
            report["same"] += 1
            continue
        if row is None:
            row = Earning(platform=item.platform, day=item.day, driver_key=key[2], source=source, created_by=editor)
            db.add(row)
            report["added"] += 1
        else:
            report["updated"] += 1
        row.driver_id, row.driver_name, row.driver_phone = driver_id or None, name[:120], _digits(item.phone)
        row.earnings, row.hours = Decimal(str(round(item.earnings, 2))), Decimal(str(round(item.hours, 2)))
        row.trips, row.details = item.trips, item.details
        row.updated_by, row.updated_at = editor, now
    report["amount"] = round(report["amount"], 2)
    report["not_in_master"] = sorted(set(report["not_in_master"]))
    return report


def apply(row: Earning, data: EarningIn, masters: Masters, editor: str, today: date) -> None:
    """Puts the form's values on a row. The driver must be in the driver master and the day not still to come."""
    if data.day > today:
        raise ValueError("That date is still to come.")
    driver = masters.by_id.get(id_key(data.driver_id))
    if driver is None:
        raise ValueError("Pick the driver from the list: drivers come from the driver master.")
    row.platform, row.day = data.platform, data.day
    row.driver_id, row.driver_name, row.driver_key = driver.truein_id, driver.name, id_key(driver.truein_id)
    row.driver_phone = _digits(driver.mobile)
    row.earnings, row.hours, row.trips = Decimal(str(round(data.earnings, 2))), Decimal(str(round(data.hours, 2))), data.trips
    # Uber's other columns came with its file; the two rates are worked out again from what was typed.
    row.details = {**(row.details or {}), "earnings_per_hour": round(data.earnings / data.hours, 2) if data.hours else 0,
                   "trips_per_hour": round((data.trips or 0) / data.hours, 2) if data.hours else 0} if data.platform == UBER else {}
    row.updated_by, row.updated_at = editor, datetime.utcnow()


def taken(db: Session, platform: str, day: date, driver_id: str, masters: Masters, but_not: str = "") -> bool:
    """This driver already has a row for the day on the platform, under the Driver ID or, from before the driver
    master had the driver, under one of the driver's phones."""
    driver = masters.by_id.get(id_key(driver_id))
    phones = [_digits(phone) for phone in ((driver.mobile, driver.alternate_mobile) if driver else ())]
    keys = [id_key(driver_id), *(f"P{phone}" for phone in phones if len(phone) == 10)]
    rows = db.query(Earning.id).filter(Earning.platform == platform, Earning.day == day, Earning.driver_key.in_(keys)).all()
    return any(found != but_not for (found,) in rows)


def row_response(row: Earning) -> dict:
    return {"id": row.id, "platform": row.platform, "day": row.day.isoformat(), "driver_id": row.driver_id or "",
            "driver_name": row.driver_name, "driver_phone": row.driver_phone, "earnings": float(row.earnings or 0),
            "hours": float(row.hours or 0), "trips": row.trips, "source": row.source, "updated_by": row.updated_by or row.created_by}


def month_range(month: str) -> tuple[date, date]:
    """The first and last day of 'YYYY-MM'."""
    try:
        start = datetime.strptime(month, "%Y-%m").date()
    except ValueError as exc:
        raise ValueError("Pick a month.") from exc
    return start, (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


def month_rows(db: Session, start: date, end: date) -> list[Earning]:
    return (db.query(Earning).filter(Earning.day >= start, Earning.day <= end)
            .order_by(Earning.day.desc(), Earning.platform, Earning.driver_name).limit(MAX_LIST_ROWS).all())


def driver_list(masters: Masters) -> list[dict]:
    drivers = sorted(masters.by_id.values(), key=lambda driver: driver.name.lower())
    return [{"id": driver.truein_id, "name": driver.name, "active": driver.status != "Deactive"} for driver in drivers]
