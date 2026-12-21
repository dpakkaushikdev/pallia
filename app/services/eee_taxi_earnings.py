"""Reading what a driver earned on Uber or Rapido in a day, before it goes into the MIS.

Uber's figures come from the "driver performance" file of its portal: one row a driver, no date inside (the day is
in the file's name) and no Driver ID (the driver is found by phone in the driver master). Each day becomes one MIS
row (``app.services.eee_taxi_mis_platforms``).
"""
from __future__ import annotations

import csv
import io
import re
from itertools import islice
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta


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

def uber_range(filename: str) -> tuple[date, date] | None:
    """(first day, last day) a file covers, from a name like '20261207-20261207-driver_performance-...'.

    Both days are in the file: '20261207-20261208' holds the 7th and the 8th added together (found 9 Dec 2026,
    when such a file was read as the 7th alone and the early trips of the 8th were counted on both days).
    """
    match = re.search(r"(\d{8})-(\d{8})", filename or "")
    if not match:
        return None
    try:
        start, end = (datetime.strptime(text, "%Y%m%d").date() for text in match.groups())
    except ValueError:
        return None
    return (start, end) if end >= start else None


def _file_rows(content: bytes, filename: str) -> list[dict]:
    """The file's rows as heading -> cell, from Uber's .csv or the same sheet saved as .xlsx."""
    from openpyxl import load_workbook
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


# ---- the same driver twice ----

def _merged(first: Found, second: Found) -> Found:
    """Two rows for the same driver, day and platform in one file count as one."""
    trips = None if first.trips is None and second.trips is None else (first.trips or 0) + (second.trips or 0)
    details = {key: round(first.details.get(key, 0) + second.details.get(key, 0), 2) for key in {**first.details, **second.details}}
    return Found(first.platform, first.day, first.name, first.phone, first.earnings + second.earnings, first.hours + second.hours,
                 trips, first.driver_id, details)


def month_range(month: str) -> tuple[date, date]:
    """The first and last day of 'YYYY-MM'."""
    try:
        start = datetime.strptime(month, "%Y-%m").date()
    except ValueError as exc:
        raise ValueError("Pick a month.") from exc
    return start, (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)

