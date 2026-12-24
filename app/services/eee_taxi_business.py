"""Reports -> Business dashboard: the business by client, driver, cab, place and hour.

The user, 24 Dec 2026: "a very highly detailed interactive dashboard which give great insights about business, client
wise revenue, top drivers, cabs, location based ... yearly and monthly filter and more interactive filter".

**The server sends the trips of the months asked for once, as short columns, and the page does the rest.** Every
filter, ranking, chart and comparison is worked out in the browser from those rows, so a click on a client, a driver
or a place costs no request and answers at once, and a month already in the browser is never asked for again. A
month is about 4,000 rows; as columns of small numbers against four name lists it is about 40 KB on the wire.

What is counted, the same as the MIS, the home and Driver Revenue:

* revenue is the Trip Fare: corporate trips, and a driver's day on Uber or Rapido (one row, with its No of Trips);
* a fixed monthly contract (Tata Play ETS) is revenue with no trip behind it, so it goes out on its own
  (``contracts``) and the page spreads it over the days of the month, as the Day report does;
* **a run to the workshop (client "Maintenance") is no income** (the user, 24 Dec 2026: "a way to show that driver was on
  ride till the maintenance shop ... it doesnt generate any revenue for us but we show it as a part of driver revenue").
  It goes out with no client, cab or place, only its driver, day, fare and hours, so the page counts it for the driver,
  as Driver Revenue does, and nowhere else; ``around`` says how much of it there was each month;
* a trip dated after today is a booking, not business done, and is left out (``ahead`` says how many);
* a driver is found in the driver master as Driver Revenue finds him, and a hired cab's driver is nobody of ours.

It is revenue and never profit: fuel, salaries and rent are not kept against a trip anywhere in the app.
"""
from __future__ import annotations

import io
import re
from datetime import date
from difflib import SequenceMatcher
from functools import lru_cache

from sqlalchemy import func, not_
from sqlalchemy.orm import Session

from app.models import EeeTaxiBranchExpense as Expense
from app.models import EeeTaxiCashCollection as Collection
from app.models import EeeTaxiChallan as Challan
from app.models import EeeTaxiDriverEntry as Entry
from app.models import EeeTaxiMisTrip as Trip
from app.services.eee_taxi_challans import Masters, _digits
from app.services.eee_taxi_contracts import CONTRACTS
from app.services.eee_taxi_cost_centres import normalize_vehicle_no
from app.services.eee_taxi_earnings import driver_key, number, place
from app.services.eee_taxi_mis import id_key
from app.services.eee_taxi_mis_platforms import hours_number
from app.services.eee_taxi_mis_query import _amount, _closed, _closed_count, _trip_count, field, is_income, ist_today
from app.services.eee_taxi_mis_zones import NOT_INCOME, PLATFORMS, ZONES, canonical_zone
from app.services.eee_taxi_revenue_report import NOT_NAMED, _trip_hours

MAX_MONTHS = 6          # a request: a year is asked for in two, so an answer stays far under Vercel's 4.5 MB
CLOSED, HIRED = 1, 2    # the bits of a row's ``x``
OTHER_ZONE, NO_ZONE = "Elsewhere", "Not given"
# What the fuzzy match cannot reach: short forms, and places inside a zone.
_ZONE_WORDS = (("greater noida", "Greater Noida"), ("grater noida", "Greater Noida"), ("gr noida", "Greater Noida"), ("g noida", "Greater Noida"),
               ("noida", "Noida"), ("ghaziabad", "Ghaziabad"), ("gurgaon", "Gurgaon"), ("delhi", "Delhi"),
               ("terminal", "Airport"), ("rohini", "Delhi"), ("najafgarh", "Delhi"), ("sohna", "Gurgaon"),
               ("south zone", "Delhi"), ("disposal", "Disposal"))
_ZONE_SHORT = {"de": "Delhi", "dee": "Delhi", "gu": "Gurgaon", "ghz": "Ghaziabad", "gnoida": "Greater Noida",
               "grugaon": "Gurgaon"}   # as near to "Gr Gurgaon" by its letters
_CLOSE = 0.72           # "Grugaon", "Faidabad", "Dellhi" are one zone typed badly; "Haryana" is not Bahadurgarh


@lru_cache(maxsize=2048)
def report_zone(typed: str) -> str:
    """The zone a typed one stands for. The sheets hold about ninety spellings of nine zones ("Gurgoan", "Airrport",
    "Faidabad"); the MIS keeps what was typed, and a report that listed each would split a place into ten lines."""
    text = canonical_zone(typed or "")
    if text in ZONES:
        return text
    words = " ".join(re.sub(r"[^a-z]+", " ", text.lower()).split())
    if not words:
        return NO_ZONE
    squashed = words.replace(" ", "")
    if squashed in _ZONE_SHORT:
        return _ZONE_SHORT[squashed]
    for word, zone in _ZONE_WORDS:
        if word in words:
            return zone
    best = max(ZONES, key=lambda zone: SequenceMatcher(None, squashed, zone.lower().replace(" ", "")).ratio())
    close = SequenceMatcher(None, squashed, best.lower().replace(" ", "")).ratio() >= _CLOSE
    return best if close and len(squashed) >= 4 else OTHER_ZONE


def _plain(value: float) -> float | int:
    """A number as short as it can be written: 850 and not 850.0, paise kept where there are any."""
    value = round(value, 2)
    return int(value) if value == int(value) else value


class _Names:
    """One list of names, each given its place the first time it is met."""

    def __init__(self) -> None:
        self.items: list = []
        self._at: dict = {}

    def at(self, key, item) -> int:
        if key not in self._at:
            self._at[key] = len(self.items)
            self.items.append(item)
        return self._at[key]


def month_start(month: str) -> date:
    """The first day of "2026-12"; ValueError for anything else."""
    if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", month or ""):
        raise ValueError(f"'{month}' is not a month: it is written 2026-12.")
    return date(int(month[:4]), int(month[5:]), 1)


def next_month(first: date) -> date:
    return date(first.year + first.month // 12, first.month % 12 + 1, 1)


COLUMNS = ("d", "c", "v", "b", "p", "q", "h", "k", "f", "t", "n", "x")


def trips_of(db: Session, months: list[str], photos: dict[str, str] | None = None) -> dict:
    """The trips of each month up to today as columns, with the names their numbers stand for.

    ``d`` day of the month, ``c`` client, ``v`` driver and ``b`` cab (-1 for none of ours), ``p`` and ``q`` the
    pick-up and drop zones and ``h`` the pick-up hour (-1 on a platform's day), ``k`` kms, ``f`` Trip Fare,
    ``t`` hours, ``n`` trips the row stands for, ``x`` CLOSED and HIRED. A row with client -1 is a run to the
    workshop: the driver's credit and no business of the company's.
    """
    today = ist_today()
    masters = Masters.build(db)
    clients, drivers, cabs, zones = _Names(), _Names(), _Names(), _Names()
    placed: dict[tuple, int] = {}
    photos = photos or {}

    def driver_at(driver_id: str, name: str, phone: str) -> int:
        asked = (id_key(driver_id), name.strip().lower(), _digits(phone))
        if not any(asked):
            return -1
        if asked not in placed:
            found_id, found_name = place(masters, driver_id, name, phone)
            key = driver_key(found_id, found_name, phone)
            master = masters.by_id.get(id_key(found_id))
            placed[asked] = drivers.at(key, {"k": key, "n": found_name.strip() or NOT_NAMED, "id": found_id,
                                             "team": (master.department if master else "").strip(),
                                             "photo": photos.get(id_key(found_id), "")})
        return placed[asked]

    def cab_at(typed: str) -> int:
        plate = normalize_vehicle_no(typed or "")
        if not plate:
            return -1
        return cabs.at(plate, {"n": plate, "make": masters.makes.get(plate, ""), "ours": int(plate in masters.plates)})

    out: dict[str, dict] = {}
    for month in months:
        first = month_start(month)
        cols: dict[str, list] = {key: [] for key in COLUMNS}
        rows = db.query(Trip.trip_date, Trip.company_name, _closed(), field("driver_id"), field("driver_name"),
                        field("driver_contact"), field("cab_no"), field("hired"), field("pickup_zone"),
                        field("drop_zone"), field("pickup_time"), field("trip_end_date"), field("drop_time"),
                        field("total_kms"), field("trip_fare"), field("driver_hours"), field("no_of_trips"),
                        ).filter(Trip.trip_date >= first, Trip.trip_date < next_month(first), Trip.trip_date <= today)
        for (day, company, closed, driver_id, driver, phone, cab, hired, pickup_zone, drop_zone, pickup, end_date,
             drop, kms, fare, hours, rides) in rows:
            company = (company or "").strip()
            platform, is_hired = company in PLATFORMS, hired.strip().lower() == "yes"
            if company in NOT_INCOME:
                if not is_hired:
                    credit = (day.day, -1, driver_at(driver_id, driver, phone), -1, -1, -1, -1, _plain(number(kms)), _plain(number(fare)),
                              _plain(_trip_hours(day, pickup, end_date, drop)), 1, CLOSED if closed else 0)
                    for key, value in zip(COLUMNS, credit):
                        cols[key].append(value)
                continue
            line = (day.day, clients.at(company, company), -1 if is_hired else driver_at(driver_id, driver, phone),
                    cab_at(cab),
                    -1 if platform else zones.at(report_zone(pickup_zone), report_zone(pickup_zone)),
                    -1 if platform else zones.at(report_zone(drop_zone), report_zone(drop_zone)),
                    int(pickup[:2]) if not platform and re.match(r"([01]\d|2[0-3]):", pickup) else -1,
                    0 if platform else _plain(number(kms)), _plain(number(fare)),
                    _plain(hours_number(hours) if platform else _trip_hours(day, pickup, end_date, drop)),
                    int(number(rides)) if platform else 1, (CLOSED if closed else 0) | (HIRED if is_hired else 0))
            for key, value in zip(COLUMNS, line):
                cols[key].append(value)
        out[month] = cols
    return {"clients": clients.items, "drivers": drivers.items, "cabs": cabs.items, "zones": zones.items, "months": out,
            "fleet": sorted(masters.plates)}


def year_table(db: Session, year: int) -> list[list]:
    """The year by month and client, added up by the database: what the strip of months and the client-by-month
    table show without reading the year's trips. [month, client, trips, open rows, revenue, kms]."""
    today = ist_today()
    month = func.extract("month", Trip.trip_date).label("month")
    rows = (db.query(month, Trip.company_name, _trip_count(), func.count(Trip.id), _closed_count(), _amount("trip_fare"),
                     _amount("total_kms"))
            .filter(Trip.trip_date >= date(year, 1, 1), Trip.trip_date < date(year + 1, 1, 1), Trip.trip_date <= today, is_income())
            .group_by(month, Trip.company_name).all())
    return [[int(at), (company or "").strip(), int(trips), int(entries) - int(closed), _plain(float(fare)), _plain(float(kms))]
            for at, company, trips, entries, closed, fare, kms in sorted(rows, key=lambda row: (int(row[0]), row[1]))]


def around_table(db: Session, year: int) -> list[dict]:
    """What else the app holds of each month, beside its trips: traffic challans by the day of the offence, the cash
    drivers handed in, what was debited to drivers, the branches' cash expenses, and the runs to the workshop credited to
    drivers. It follows no filter of the page."""
    first, after = date(year, 1, 1), date(year + 1, 1, 1)
    found: dict[int, dict] = {}

    def put(rows, *keys) -> None:
        for at, *values in rows:
            if at is not None:
                found.setdefault(int(at), {}).update({key: int(value or 0) for key, value in zip(keys, values)})

    def of(column):
        return func.extract("month", column).label("month")

    at = of(Challan.offence_at)
    put(db.query(at, func.count(Challan.id), func.sum(Challan.amount))
        .filter(Challan.offence_at >= first, Challan.offence_at < after).group_by(at), "challans", "penalty")
    at = of(Collection.collected_at)
    handed = sum((getattr(Collection, f"{who}_{how}") for who in ("uber", "mmt", "rapido", "rental") for how in ("cash", "online")),
                 Collection.parking_toll * 0)
    put(db.query(at, func.sum(handed)).filter(Collection.collected_at >= first, Collection.collected_at < after)
        .group_by(at), "handed_in")
    at = of(Entry.entry_at)
    put(db.query(at, func.sum(Entry.amount)).filter(Entry.entry_at >= first, Entry.entry_at < after,
                                                    Entry.amount_type == "Debit",
                                                    func.coalesce(Entry.section, "") != "cash").group_by(at), "debits")
    at = of(Expense.expense_date)
    put(db.query(at, func.sum(Expense.amount)).filter(Expense.expense_date >= first, Expense.expense_date < after,
                                                      Expense.status == "approved").group_by(at), "expenses")
    at = of(Trip.trip_date)
    put(db.query(at, func.count(Trip.id), _amount("trip_fare"))
        .filter(Trip.trip_date >= first, Trip.trip_date < after, Trip.trip_date <= ist_today(), not_(is_income()),
                func.lower(field("hired")) != "yes").group_by(at), "runs", "credited")
    return [{"month": key, "challans": 0, "penalty": 0, "handed_in": 0, "debits": 0, "expenses": 0, "runs": 0, "credited": 0, **found[key]}
            for key in sorted(found)]


def business(db: Session, months: list[str], year: int | None, photos: dict[str, str] | None = None) -> dict:
    """The answer to the page: the trips of ``months`` and, when ``year`` is asked, the year's own tables."""
    today = ist_today()
    out: dict = {"today": today.isoformat(), **trips_of(db, months, photos)}
    if year:
        first, last = db.query(func.min(Trip.trip_date), func.max(Trip.trip_date)).filter(Trip.trip_date <= today).one()
        ahead = db.query(func.count(Trip.id)).filter(Trip.trip_date > today).scalar() or 0
        out["span"] = {"first": f"{first or today:%Y-%m}", "last": f"{last or today:%Y-%m}", "ahead": ahead}
        out["year"] = {"year": year, "clients": year_table(db, year), "around": around_table(db, year)}
        out["contracts"] = [{"name": one.day_label or one.name, "from": f"{one.first_month:%Y-%m}", "monthly": one.basic,
                             "trips_a_day": one.trips_a_day} for one in CONTRACTS]
    return out


def tables_workbook(title: str, about: list[tuple[str, str]], sheets: list[dict]) -> bytes:
    """The tables on screen as Excel, a sheet a table, after an About sheet naming the period and the filters.

    The page sends them as it shows them, so the file is what the user is looking at. Text stays text: a name that
    begins with "=" is never written as a formula."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    formats = {"money": '#,##0', "rate": '#,##0.00', "number": '#,##0', "percent": '0.0"%"'}
    book = Workbook()
    page = book.active
    page.title = "About"
    page.append([title])
    page["A1"].font = Font(bold=True, size=14)
    for label, value in about:
        page.append([label, value])
        for cell in page[page.max_row]:
            cell.data_type = "s"
        page.cell(row=page.max_row, column=1).font = Font(bold=True)
    page.column_dimensions["A"].width, page.column_dimensions["B"].width = 22, 90
    names: set[str] = set()
    for one in sheets:
        name = base = re.sub(r"[\[\]:*?/\\]", " ", one["name"]).strip()[:28] or "Sheet"
        many = 2
        while name.lower() in names or name.lower() == "about":
            name, many = f"{base} {many}", many + 1
        names.add(name.lower())
        sheet = book.create_sheet(name)
        sheet.append([label for label, _kind in one["columns"]])
        for cell in sheet[1]:
            cell.font = Font(bold=True)
            cell.fill = PatternFill("solid", fgColor="DBEAFE")
            cell.alignment = Alignment(vertical="center", wrap_text=True)
        for row in one["rows"]:
            sheet.append(row)
            for cell, (_label, kind) in zip(sheet[sheet.max_row], one["columns"]):
                if isinstance(cell.value, str):
                    cell.data_type = "s"
                elif kind in formats:
                    cell.number_format = formats[kind]
        for at, (label, _kind) in enumerate(one["columns"], 1):
            longest = max([len(label), *(len(str(row[at - 1])) for row in one["rows"][:400] if at <= len(row))])
            sheet.column_dimensions[get_column_letter(at)].width = min(max(longest + 2, 10), 40)
        sheet.freeze_panes = "B2"
        sheet.auto_filter.ref = sheet.dimensions
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
