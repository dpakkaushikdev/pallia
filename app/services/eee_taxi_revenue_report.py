"""EEE-Taxi -> Driver Revenue: one row a driver a day, in the columns of the ops team's revenue workbook.

Uber and Rapido come from the earnings kept on the Uber & Rapido page; Corporate comes live from the MIS: the
day's Trip Fare, the number of trips, and the hours from pick-up to drop. Hired cabs are left out, as their driver
is not ours. Bench, Bench Hour, OT and Truein Hours are kept empty, as the workbook keeps them.
"""
from __future__ import annotations

import io
from collections import defaultdict
from datetime import date, datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy.orm import Session

from app.models import EeeTaxiMisTrip as Trip
from app.models import EeeTaxiPlatformEarning as Earning
from app.services.eee_taxi_challans import Masters, _digits
from app.services.eee_taxi_earnings import RAPIDO, UBER, UBER_DETAILS, driver_key, number, place
from app.services.eee_taxi_mis import id_key, trip_duration
from app.services.eee_taxi_mis_query import field

REPORT_COLUMNS = (
    ("date", "Date"), ("driver_name", "Driver Name"), ("driver_phone", "Driver Phone"), ("driver_code", "Driver Code"),
    ("rapido_earning", "Rapido Earning"), ("rapido_hours", "Rapido Hours"), ("uber_earning", "Uber Earning"),
    ("earnings_per_hour", "Earnings / hr"), ("cash_collected", "Cash Collected"), ("trips_per_hour", "Trips / hr"),
    ("hours_online", "Hours Online"), ("hours_on_trip", "Hours on Trip"), ("hours_on_job", "Hours on Job"),
    ("trips_taken", "Trips Taken"), ("confirmation_rate", "Confirmation Rate"), ("cancellation_rate", "Cancellation Rate"),
    ("corporate_hour", "Corporate Hour"), ("corporate_revenue", "Corporate Revenue"), ("corporate_trips", "No. of Trips"),
    ("bench", "Bench"), ("ot", "OT"), ("bench_hour", "Bench Hour"), ("truein_hours", "Truein Hours"),
    ("total_hours", "Total Hours"), ("total_revenue", "Total Revenue"), ("ot_after", "OT"), ("eph", "EPH"),
    ("updated_by", "Updated By"),
)
EMPTY_KEYS = ("bench", "ot", "bench_hour", "truein_hours", "ot_after")
NUMBER_KEYS = tuple(key for key, _ in REPORT_COLUMNS[4:19]) + ("total_hours", "total_revenue", "eph")
NOT_NAMED = "Driver not named"
MAX_TRIP_HOURS = 7 * 24   # a longer pick-up to drop is a mistyped date, not a duty


def _blank(day: date, key: str, name: str, phone: str, code: str) -> dict:
    row = {key_: 0 for key_ in NUMBER_KEYS}
    return {**row, **{key_: None for key_ in EMPTY_KEYS}, "date": day.isoformat(), "driver_key": key, "driver_name": name,
            "driver_phone": phone, "driver_code": code, "updated_by": ""}


def _trip_hours(day: date, pickup: str, end_date: str, drop: str) -> float:
    try:
        text = trip_duration(day.isoformat(), pickup, end_date, drop)
    except ValueError:
        return 0.0
    if not text:
        return 0.0
    hours, minutes = text.split(":")
    found = int(hours) + int(minutes) / 60
    return found if found <= MAX_TRIP_HOURS else 0.0


class _Rows:
    """The report's rows as they are built: one for a driver's day, whichever source names the driver first."""

    def __init__(self, masters: Masters):
        self.masters = masters
        self.rows: dict[tuple[date, str], dict] = {}
        self._placed: dict[tuple, tuple[str, str, str]] = {}

    def who(self, driver_id: str, name: str, phone: str) -> tuple[str, str, str]:
        """(key, the master's name, the master's Truein ID) for a driver as some sheet names him."""
        asked = (id_key(driver_id), name.strip().lower(), _digits(phone))
        if asked not in self._placed:
            found_id, found_name = place(self.masters, driver_id, name, phone)
            self._placed[asked] = (driver_key(found_id, found_name, phone), found_name.strip() or NOT_NAMED, found_id)
        return self._placed[asked]

    def row(self, day: date, driver_id: str, name: str, phone: str) -> dict:
        key, found_name, found_id = self.who(driver_id, name, phone)
        if (day, key) not in self.rows:
            master = self.masters.by_id.get(id_key(found_id))
            self.rows[(day, key)] = _blank(day, key, found_name, _digits(master.mobile if master else phone), found_id)
        return self.rows[(day, key)]


def _add_earnings(rows: _Rows, db: Session, start: date, end: date) -> None:
    for earning in db.query(Earning).filter(Earning.day >= start, Earning.day <= end):
        row = rows.row(earning.day, earning.driver_id or "", earning.driver_name, earning.driver_phone)
        if earning.platform == RAPIDO:
            row["rapido_earning"] += float(earning.earnings or 0)
            row["rapido_hours"] += float(earning.hours or 0)
        elif earning.platform == UBER:
            row["uber_earning"] += float(earning.earnings or 0)
            row["hours_online"] += float(earning.hours or 0)
            row["trips_taken"] += earning.trips or 0
            for key, _ in UBER_DETAILS:
                row[key] += number((earning.details or {}).get(key))
        row["updated_by"] = earning.updated_by or earning.created_by or row["updated_by"]


def _add_trips(rows: _Rows, db: Session, start: date, end: date) -> dict:
    """Adds the MIS trips as Corporate; returns what was left out as hired."""
    hired = {"trips": 0, "fare": 0.0}
    trips = db.query(Trip.trip_date, field("driver_id"), field("driver_name"), field("driver_contact"), field("trip_fare"),
                     field("pickup_time"), field("trip_end_date"), field("drop_time"), field("hired")).filter(
        Trip.trip_date >= start, Trip.trip_date <= end)
    for day, driver_id, name, phone, fare, pickup, end_date, drop, is_hired in trips:
        if is_hired.strip().lower() == "yes":
            hired["trips"] += 1
            hired["fare"] += number(fare)
            continue
        row = rows.row(day, driver_id, name, phone)
        row["corporate_revenue"] += number(fare)
        row["corporate_trips"] += 1
        row["corporate_hour"] += _trip_hours(day, pickup, end_date, drop)
    return {"trips": hired["trips"], "fare": round(hired["fare"], 2)}


def _finished(row: dict) -> dict:
    hours = row["rapido_hours"] + row["hours_online"] + row["corporate_hour"]
    revenue = row["rapido_earning"] + row["uber_earning"] + row["corporate_revenue"]
    done = {**row, "total_hours": hours, "total_revenue": revenue, "eph": revenue / hours if hours else 0}
    return {key: round(value, 2) if key in NUMBER_KEYS else value for key, value in done.items()}


def revenue_report(db: Session, start: date, end: date, masters: Masters) -> dict:
    rows = _Rows(masters)
    _add_earnings(rows, db, start, end)
    hired = _add_trips(rows, db, start, end)
    done = sorted((_finished(row) for row in rows.rows.values()), key=lambda row: (row["date"], row["driver_name"].lower()))
    totals = {key: round(sum(row[key] for row in done), 2) for key in ("rapido_earning", "uber_earning", "corporate_revenue",
                                                                         "total_revenue", "total_hours", "corporate_trips")}
    days: dict[str, set] = defaultdict(set)
    for row in done:
        for key, source in (("uber_earning", UBER), ("rapido_earning", RAPIDO)):
            if row[key]:
                days[source].add(row["date"])
    return {"from": start.isoformat(), "to": end.isoformat(), "columns": [list(column) for column in REPORT_COLUMNS], "rows": done,
            "totals": {**totals, "eph": round(totals["total_revenue"] / totals["total_hours"], 2) if totals["total_hours"] else 0,
                       "drivers": len({row["driver_key"] for row in done}), "uber_days": len(days[UBER]),
                       "rapido_days": len(days[RAPIDO]),
                       "no_code": sum(1 for row in done if not row["driver_code"])},
            "hired_left_out": hired}


def revenue_workbook(report: dict) -> bytes:
    """The report as Excel, in the workbook's columns: one sheet named like the workbook's ('Nov-26')."""
    start = date.fromisoformat(report["from"])
    book = Workbook()
    page = book.active
    page.title = f"{start:%b-%y}"
    page.append([heading for _, heading in REPORT_COLUMNS])
    for cell in page[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="FFE600")
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    for row in report["rows"]:
        page.append([date.fromisoformat(row["date"]) if key == "date" else row.get(key) for key, _ in REPORT_COLUMNS])
        last = page[page.max_row]
        last[0].number_format = "DD/MM/YYYY"
        for cell in last:
            if isinstance(cell.value, str):
                cell.data_type = "s"   # a name starting with "=" stays text
    for index, (key, heading) in enumerate(REPORT_COLUMNS, 1):
        longest = max([len(heading), *(len(str(row.get(key) or "")) for row in report["rows"][:500])])
        page.column_dimensions[get_column_letter(index)].width = min(max(longest + 2, 10), 34)
    page.freeze_panes = "E2"
    page.auto_filter.ref = page.dimensions
    about = book.create_sheet("About")
    for line in (f"Driver revenue for {report['from']} to {report['to']}, made on {datetime.utcnow():%d %b %Y %H:%M} UTC.",
                 "Uber and Rapido: the earnings kept on the Uber & Rapido page.",
                 "Corporate: the MIS. Revenue is the Trip Fare, No. of Trips the trips of the day, Corporate Hour the time "
                 "from pick-up to drop. Hired cabs are left out.",
                 "Total Hours = Rapido Hours + Uber Hours Online + Corporate Hour. EPH = Total Revenue / Total Hours.",
                 "Bench, Bench Hour, OT and Truein Hours are kept empty."):
        about.append([line])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
