"""EEE-Taxi -> Driver Revenue: one row a driver a day, in the columns of the ops team's revenue workbook.

All of it is read from the MIS. Uber and Rapido are the MIS rows of the two (one a driver's day: Trip Fare is the
day's earnings, Driver Hours the hours online). Corporate is every other trip: the day's Trip Fare, the number of
trips, and the hours from pick-up to drop. A run to the workshop (client Maintenance) counts as one: it is no income of
the company, but a driver must not lose an incentive by it (the user, 24 Dec 2026), and ``totals.maintenance`` says how
much of the revenue it is. Hired cabs are left out, as their driver is not ours. Bench, Bench Hour, OT and Truein Hours are kept empty, as the workbook keeps them.
"""
from __future__ import annotations

import io
from collections import defaultdict
from datetime import date

from sqlalchemy.orm import Session

from app.models import EeeTaxiMisTrip as Trip
from app.services.eee_taxi_challans import Masters, _digits
from app.services.eee_taxi_cost_centres import normalize_vehicle_no
from app.services.eee_taxi_earnings import PLATFORM_NAMES, RAPIDO, UBER, UBER_DETAILS, driver_key, number, place
from app.services.eee_taxi_mis import id_key, trip_duration
from app.services.eee_taxi_mis_platforms import CASH, MIS_CASH, hours_number
from app.services.eee_taxi_mis_query import field
from app.services.eee_taxi_mis_zones import NOT_INCOME, PLATFORMS
from app.utils.clock import utcnow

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
# The columns that belong to the Uber day alone, so they go when Uber is filtered out.
UBER_KEYS = ("uber_earning", "hours_online", "trips_taken", CASH) + tuple(key for key, _ in UBER_DETAILS if key != CASH)
RAPIDO_KEYS = ("rapido_earning", "rapido_hours")
CORP_KEYS = ("corporate_revenue", "corporate_trips", "corporate_hour")
NO_MODEL = ""          # a trip with no cab of ours: Uber and Rapido days, and a plate not in the master
NUMBER_KEYS = tuple(key for key, _ in REPORT_COLUMNS[4:19]) + ("total_hours", "total_revenue", "eph")
NOT_NAMED = "Driver not named"
MAX_TRIP_HOURS = 7 * 24   # a longer pick-up to drop is a mistyped date, not a duty


def _blank(day: date, key: str, name: str, phone: str, code: str, team: str) -> dict:
    row = {key_: 0 for key_ in NUMBER_KEYS}
    # splits: one [client, cab model, revenue, trips, hours] a pair, so the page can narrow by either without
    # asking again. team is the driver's department in Truein, as the Day report names it.
    return {**row, **{key_: None for key_ in EMPTY_KEYS}, "date": day.isoformat(), "driver_key": key, "driver_name": name,
            "driver_phone": phone, "driver_code": code, "team": team, "splits": [], "updated_by": ""}


def _split(row: dict, client: str, model: str, revenue: float, trips: float, hours: float) -> None:
    for one in row["splits"]:
        if one[0] == client and one[1] == model:
            one[2] += revenue
            one[3] += trips
            one[4] += hours
            return
    row["splits"].append([client, model, revenue, trips, hours])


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
            self.rows[(day, key)] = _blank(day, key, found_name, _digits(master.mobile if master else phone), found_id,
                                           (master.department if master else "").strip())
        return self.rows[(day, key)]

    def model(self, cab_no: str) -> str:
        """The cab's make in the vehicle master (TIGOR-EV, CITREON -EC3). A plate the master does not hold is a
        hired cab or a typing slip and has no model here (the user, 19 Dec 2026: the master holds only Tigor and
        Citroen; BYD and MGZS are hired on a client's ask, and a hired trip is left out of this report anyway)."""
        return self.masters.makes.get(normalize_vehicle_no(cab_no or ""), NO_MODEL)


def _add_platform_days(rows: _Rows, db: Session, start: date, end: date) -> None:
    """Adds the MIS rows of Uber and Rapido: each is one driver's day there."""
    for trip in db.query(Trip).filter(Trip.company_name.in_(PLATFORMS), Trip.trip_date >= start, Trip.trip_date <= end):
        data = trip.data or {}
        row = rows.row(trip.trip_date, data.get("driver_id", ""), data.get("driver_name", ""), data.get("driver_contact", ""))
        earned, hours = number(data.get("trip_fare")), hours_number(data.get("driver_hours"))
        _split(row, trip.company_name.strip(), rows.model(data.get("cab_no", "")), earned,
               number(data.get("no_of_trips")), hours)
        if trip.company_name == PLATFORM_NAMES[RAPIDO]:
            row["rapido_earning"] += earned
            row["rapido_hours"] += hours
        else:
            taken, details = number(data.get("no_of_trips")), data.get("platform_details") or {}
            # Uber's own two rates when its file gave them; else worked out from the row.
            rates = {"earnings_per_hour": earned / hours if hours else 0, "trips_per_hour": taken / hours if hours else 0}
            row["uber_earning"] += earned
            row["hours_online"] += hours
            row["trips_taken"] += taken
            row[CASH] += number(data.get(MIS_CASH) or data.get(CASH))
            for key, _ in UBER_DETAILS:
                if key != CASH:
                    row[key] += number(details.get(key)) or rates.get(key, 0)
        row["updated_by"] = trip.updated_by or trip.created_by or row["updated_by"]


def _add_trips(rows: _Rows, db: Session, start: date, end: date) -> dict:
    """Adds the MIS trips that are not Uber or Rapido as Corporate; returns what was left out as hired."""
    hired = {"trips": 0, "fare": 0.0}
    trips = db.query(Trip.trip_date, Trip.company_name, field("driver_id"), field("driver_name"), field("driver_contact"),
                     field("trip_fare"), field("pickup_time"), field("trip_end_date"), field("drop_time"), field("hired"),
                     field("cab_no")).filter(
        Trip.trip_date >= start, Trip.trip_date <= end, Trip.company_name.notin_(PLATFORMS))
    for day, company, driver_id, name, phone, fare, pickup, end_date, drop, is_hired, cab_no in trips:
        if is_hired.strip().lower() == "yes":
            hired["trips"] += 1
            hired["fare"] += number(fare)
            continue
        row = rows.row(day, driver_id, name, phone)
        hours = _trip_hours(day, pickup, end_date, drop)
        row["corporate_revenue"] += number(fare)
        row["corporate_trips"] += 1
        row["corporate_hour"] += hours
        _split(row, (company or "").strip(), rows.model(cab_no), number(fare), 1, hours)
    return {"trips": hired["trips"], "fare": round(hired["fare"], 2)}


def _finished(row: dict) -> dict:
    hours = row["rapido_hours"] + row["hours_online"] + row["corporate_hour"]
    revenue = row["rapido_earning"] + row["uber_earning"] + row["corporate_revenue"]
    done = {**row, "total_hours": hours, "total_revenue": revenue, "eph": revenue / hours if hours else 0}
    return {key: round(value, 2) if key in NUMBER_KEYS else value for key, value in done.items()}


PLATFORM_SET = {name.strip() for name in PLATFORMS}


def _choices(rows: list[dict]) -> dict:
    """What there is to pick, counted over the whole period so a chip does not vanish once it is on."""
    clients: dict[str, list] = {}
    models: dict[str, list] = {}
    teams: dict[str, set] = {}
    for row in rows:
        for client, model, revenue, trips, _hours in row["splits"]:
            for found, key in ((clients, client), (models, model)):
                got = found.setdefault(key, [0.0, 0])
                got[0] += revenue
                got[1] += trips
        teams.setdefault(row["team"], set()).add(row["driver_key"])
    order = lambda found: sorted(([name, round(money, 2), round(trips, 2)] for name, (money, trips) in found.items()),
                                 key=lambda one: -one[1])
    return {"clients": order(clients), "models": order(models),
            "teams": sorted(([name, len(keys)] for name, keys in teams.items()), key=lambda one: -one[1])}


def _narrowed(row: dict, clients: set[str], models: set[str]) -> dict | None:
    """The row with only the picked clients' and models' money on it, or None when nothing of it is left.
    A column of the Uber day (hours online, trips taken, the rates) goes with its own split."""
    kept = [one for one in row["splits"] if (not clients or one[0] in clients) and (not models or one[1] in models)]
    if not kept:
        return None
    if len(kept) == len(row["splits"]):
        return row
    names = {one[0] for one in kept}
    corporate = [one for one in kept if one[0] not in PLATFORM_SET]
    narrowed = {**row, "splits": kept,
                "corporate_revenue": sum(one[2] for one in corporate),
                "corporate_trips": sum(one[3] for one in corporate),
                "corporate_hour": sum(one[4] for one in corporate)}
    for name, keys in ((PLATFORM_NAMES[UBER], UBER_KEYS), (PLATFORM_NAMES[RAPIDO], RAPIDO_KEYS)):
        if name not in names:
            narrowed.update({key: 0 for key in keys})
    return narrowed


def revenue_report(db: Session, start: date, end: date, masters: Masters, clients: set[str] | None = None,
                   models: set[str] | None = None, teams: set[str] | None = None) -> dict:
    rows = _Rows(masters)
    _add_platform_days(rows, db, start, end)
    hired = _add_trips(rows, db, start, end)
    done = sorted((_finished(row) for row in rows.rows.values()), key=lambda row: (row["date"], row["driver_name"].lower()))
    choices = _choices(done)
    clients, models, teams = set(clients or ()), set(models or ()), set(teams or ())
    if clients or models or teams:
        done = [_finished(found) for row in done if not teams or row["team"] in teams
                if (found := _narrowed(row, clients, models)) is not None]
    totals = {key: round(sum(row[key] for row in done), 2) for key in ("rapido_earning", "uber_earning", "corporate_revenue",
                                                                         "total_revenue", "total_hours", "corporate_trips")}
    days: dict[str, set] = defaultdict(set)
    for row in done:
        for key, source in (("uber_earning", UBER), ("rapido_earning", RAPIDO)):
            if row[key]:
                days[source].add(row["date"])
    return {"from": start.isoformat(), "to": end.isoformat(), "columns": [list(column) for column in REPORT_COLUMNS], "rows": done,
            "choices": choices, "picked": {"clients": sorted(clients), "models": sorted(models), "teams": sorted(teams)},
            # The one rule for narrowing, so the page's chips drop exactly the columns the server would.
            "narrow_keys": {"uber": list(UBER_KEYS), "rapido": list(RAPIDO_KEYS), "platforms": sorted(PLATFORM_SET),
                            "uber_name": PLATFORM_NAMES[UBER], "rapido_name": PLATFORM_NAMES[RAPIDO]},
            "totals": {**totals, "eph": round(totals["total_revenue"] / totals["total_hours"], 2) if totals["total_hours"] else 0,
                       "drivers": len({row["driver_key"] for row in done}), "uber_days": len(days[UBER]),
                       "rapido_days": len(days[RAPIDO]),
                       "maintenance": round(sum(maintenance_of(row) for row in done), 2),
                       "no_code": sum(1 for row in done if not row["driver_code"])},
            "hired_left_out": hired}


DRIVER_COLUMNS = (
    ("driver_name", "Driver"), ("driver_code", "Driver Code"), ("driver_phone", "Phone"), ("team", "Team"), ("days", "Days"),
    ("corporate_revenue", "Corporate Revenue"), ("corporate_trips", "Corporate Trips"), ("corporate_hour", "Corporate Hours"),
    ("uber_earning", "Uber"), ("hours_online", "Uber Hours"), ("rapido_earning", "Rapido"), ("rapido_hours", "Rapido Hours"),
    ("total_hours", "Total Hours"), ("total_revenue", "Total Revenue"), ("eph", "Earnings an hour"),
    ("maintenance", "Of it Maintenance runs"),
)
_DRIVER_SUMS = tuple(key for key, _ in DRIVER_COLUMNS[5:14])


def maintenance_of(row: dict) -> float:
    """What a driver's day was credited for taking a cab to the workshop."""
    return sum(one[2] for one in row["splits"] if one[0] in NOT_INCOME)


def by_driver(rows: list[dict]) -> list[dict]:
    """The period's total for each driver, the best first: what the page's "Who earned what" is, for the Excel."""
    found: dict[str, dict] = {}
    for row in rows:
        one = found.setdefault(row["driver_key"], {**{key: row[key] for key in ("driver_name", "driver_code", "driver_phone", "team")},
                                                   "days": 0, "maintenance": 0.0, **dict.fromkeys(_DRIVER_SUMS, 0.0)})
        one["days"] += 1
        one["maintenance"] += maintenance_of(row)
        for key in _DRIVER_SUMS:
            one[key] += row[key] or 0
    for one in found.values():
        one.update({key: round(one[key], 2) for key in (*_DRIVER_SUMS, "maintenance")})
        one["eph"] = round(one["total_revenue"] / one["total_hours"], 2) if one["total_hours"] else 0
    return sorted(found.values(), key=lambda one: (-one["total_revenue"], one["driver_name"].lower()))


def _drivers_sheet(book, rows: list[dict]) -> None:
    """A row a driver, with the Total line at the foot (the user, 24 Dec 2026: "in download excel let user fetch the
    Driver revenue table")."""
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    page, drivers = book.create_sheet("Drivers"), by_driver(rows)
    page.append([heading for _, heading in DRIVER_COLUMNS])
    for cell in page[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="FFE600")
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    for one in drivers:
        page.append([one[key] for key, _ in DRIVER_COLUMNS])
        for cell in page[page.max_row]:
            if isinstance(cell.value, str):
                cell.data_type = "s"
    page.auto_filter.ref = page.dimensions       # before the Total line, so a filter never hides or sorts it
    if drivers:
        whole = {key: round(sum(one[key] for one in drivers), 2) for key in ("days", *_DRIVER_SUMS, "maintenance")}
        whole["eph"] = round(whole["total_revenue"] / whole["total_hours"], 2) if whole["total_hours"] else 0
        page.append(["Total", f"{len(drivers)} drivers", "", "", *(whole[key] for key, _ in DRIVER_COLUMNS[4:])])
        for cell in page[page.max_row]:
            cell.font = Font(bold=True)
    for index, (key, heading) in enumerate(DRIVER_COLUMNS, 1):
        longest = max([len(heading), *(len(str(one[key])) for one in drivers)])
        page.column_dimensions[get_column_letter(index)].width = min(max(longest + 2, 10), 34)
        if key not in ("driver_name", "driver_code", "driver_phone", "team", "days"):
            for cell in page[get_column_letter(index)][1:]:
                cell.number_format = "#,##0" if key == "corporate_trips" else "#,##0.00"
    page.freeze_panes = "B2"


def revenue_workbook(report: dict) -> bytes:
    """The report as Excel: the ops team's own sheet first, in the workbook's columns and named like the workbook's
    ('Nov-26'), then a row a driver with the period's totals."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    start, finish = date.fromisoformat(report["from"]), date.fromisoformat(report["to"])
    book = Workbook()
    page = book.active
    # The workbook's own tab is a month ("Nov-26"); a period inside one keeps that name, any other says its days.
    one_month = start.day == 1 and (start.year, start.month) == (finish.year, finish.month) and finish.day >= 28
    page.title = f"{start:%b-%y}" if one_month else f"{start:%d %b}-{finish:%d %b %y}"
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
    _drivers_sheet(book, report["rows"])
    about = book.create_sheet("About")
    picked = report.get("picked") or {}
    narrowed = [f"{kind.title()}: {', '.join(names)}" for kind, names in picked.items() if names]
    for line in (f"Driver revenue for {report['from']} to {report['to']}, made on {utcnow():%d %b %Y %H:%M} UTC.",
                 *( [f"Narrowed to -- {'; '.join(narrowed)}"] if narrowed else [] ),
                 "Uber and Rapido: their rows in the MIS, one a driver's day (Trip Fare is the day's earnings).",
                 "Corporate: the other MIS trips. Revenue is the Trip Fare, No. of Trips the trips of the day, Corporate Hour the time "
                 "from pick-up to drop. Hired cabs are left out.",
                 "A Maintenance run (the cab taken to the workshop) is counted for its driver and is no income of the company.",
                 "Total Hours = Rapido Hours + Uber Hours Online + Corporate Hour. EPH = Total Revenue / Total Hours.",
                 "Bench, Bench Hour, OT and Truein Hours are kept empty."):
        about.append([line])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
