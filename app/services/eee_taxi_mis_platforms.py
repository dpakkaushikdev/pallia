"""Uber and Rapido in the MIS: one row for a driver's whole day on the platform.

The platforms give the day's totals, not trips, so the row's Trip Fare is the day's earnings, Driver Hours the
hours online (Rapido: total login time), No of Trips the rides of the day and Cash Collected the cash the driver
took. Uber's rows come from its "driver performance" file, Rapido's are typed in as a new trip with Rapido as
the client. A driver has one row a day on each platform.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.models import EeeTaxiMisTrip as Trip
from app.services.eee_taxi_challans import Masters, _digits
from app.services.eee_taxi_earnings import PLATFORM_NAMES, Found, _merged, driver_key, number, place
from app.services.eee_taxi_mis import MisTrip, id_key, name_key, normalize_phone, parse_trip, store_trip
from app.services.eee_taxi_mis_zones import PLATFORMS

CASH = "cash_collected"   # Uber's file and the Driver Revenue report call it so
MIS_CASH = "cash_to_receive"   # the MIS column it goes in: Cash to be Collected
DRIVER_CELLS = ("driver_id", "driver_name", "driver_contact")


def hours_number(text: object) -> float:
    """Driver Hours as a number: '4.61' and '4:37' are both hours; anything else is 0."""
    value = str(text if text is not None else "").strip()
    if ":" in value:
        whole, _, minutes = value.partition(":")
        return number(whole) + number(minutes) / 60
    return number(value)


def _text(value: float) -> str:
    return format(round(value, 2), "f").rstrip("0").rstrip(".") or "0"


def same_driver(one: dict, other: dict) -> bool:
    """Two MIS rows name the same driver: by Driver ID when both have one (two drivers can share a phone), else by
    the phone in the platform's file when both came from one, else by mobile, else by name."""
    ids = id_key(one.get("driver_id", "")), id_key(other.get("driver_id", ""))
    if all(ids):
        return ids[0] == ids[1]
    filed = one.get("platform_phone", ""), other.get("platform_phone", "")
    if all(filed) and filed[0] == filed[1]:
        return True
    phones = normalize_phone(one.get("driver_contact", "")), normalize_phone(other.get("driver_contact", ""))
    if all(phones):
        return phones[0] == phones[1]
    names = name_key(one.get("driver_name", "")), name_key(other.get("driver_name", ""))
    return bool(names[0]) and names[0] == names[1]


def find_platform_day(db: Session, trip: MisTrip, exclude_id: str | None = None) -> Trip | None:
    """The row this driver already has on Uber or Rapido for the day; None for a corporate trip."""
    if not trip.platform or not (trip.driver_id or trip.driver_contact or trip.driver_name):
        return None
    rows = db.query(Trip).filter(Trip.company_name == trip.company_name, Trip.trip_date == date.fromisoformat(trip.date))
    wanted = trip.model_dump()
    return next((row for row in rows if row.id != exclude_id and same_driver(row.data or {}, wanted)), None)


def day_values(item: Found, driver_id: str, name: str, masters: Masters) -> dict:
    """The MIS cells a platform's day fills. A figure the source does not give leaves its cell as it is."""
    master = masters.by_id.get(id_key(driver_id))
    details = {key: value for key, value in item.details.items() if key != CASH}
    values = {
        "date": item.day.isoformat(), "company_name": PLATFORM_NAMES[item.platform], "driver_id": driver_id,
        "driver_name": name[:120], "driver_contact": normalize_phone(master.mobile) if master else _digits(item.phone),
        "trip_fare": _text(item.earnings), "driver_hours": _text(item.hours),
    }
    if _digits(item.phone):
        values["platform_phone"] = _digits(item.phone)
    if item.trips is not None:
        values["no_of_trips"] = str(item.trips)
    if CASH in item.details:
        values[MIS_CASH] = _text(item.details[CASH])
    if details:
        values["platform_details"] = details
    return values


REPEAT_DAYS = 2   # an upload is checked against the rows of this many days before its own (the user, 10 Dec 2026)
FIGURES = ("trip_fare", "driver_hours", "no_of_trips", MIS_CASH, "platform_details")


def row_problems(db: Session, items: list[Found], masters: Masters) -> dict[int, str]:
    """Why each row of a file cannot go in the MIS, by its place in the file; a row with no entry is fine.

    One bad row must never stop the rest (the user, 19 Dec 2026: "just bcos a driver had a negative amount you
    stopped whole upload isnt right way to do it. show user that this is the issue and let him accept or
    cancel"). Two things stop a row:

    * the figures are not ones a trip can hold — Uber's file of 18 Dec 2026 had a driver on -15.00 earnings,
      a clawback, and ``parse_trip`` refuses a negative amount (this used to reach the browser as a bare 500);
    * every figure is exactly that driver's row on one of the two days before, which is the sign of an
      earlier day's file uploaded again.
    """
    days = {item.day for item in items}
    if not days:
        return {}
    earliest, latest = min(days) - timedelta(days=REPEAT_DAYS), max(days) - timedelta(days=1)
    before: dict[tuple, list[Trip]] = defaultdict(list)
    for row in db.query(Trip).filter(Trip.company_name.in_(PLATFORMS), Trip.trip_date >= earliest, Trip.trip_date <= latest):
        before[(row.company_name, row.trip_date)].append(row)
    problems: dict[int, str] = {}
    for at, item in enumerate(items):
        driver_id, name = place(masters, item.driver_id, item.name, item.phone)
        try:
            new = parse_trip(day_values(item, driver_id, name, masters)).model_dump()
        except ValueError as exc:
            problems[at] = str(exc)
            continue
        for back in range(1, REPEAT_DAYS + 1):
            day = item.day - timedelta(days=back)
            for row in before[(PLATFORM_NAMES[item.platform], day)]:
                old = MisTrip(**row.data).model_dump()
                if same_driver(row.data or {}, new) and all(new.get(key) == old.get(key) for key in FIGURES):
                    problems[at] = f"Every figure is the same as on {day:%d %b %Y}, so this looks like that day's file."
                    break
            else:
                continue
            break
    return problems


def row_driver(item: Found, masters: Masters) -> str:
    """The name to show a person beside a row's problem."""
    _, name = place(masters, item.driver_id, item.name, item.phone)
    return name or item.name or _digits(item.phone) or "A driver with no name"


def save_days(db: Session, items: list[Found], masters: Masters, editor: str, source: str,
              skip: set[int] | frozenset[int] = frozenset()) -> dict:
    """Adds the days that are new to the MIS and updates those that changed; nothing is removed. The caller commits.

    ``skip`` is the places in ``items`` to leave out — the rows ``row_problems`` could not take. The rest go in,
    so one bad row costs its own day and not the file's (the user, 19 Dec 2026).
    """
    wanted: dict[tuple, tuple[Found, str, str]] = {}
    repeated = 0
    for at, item in enumerate(items):
        if at in skip:
            continue
        driver_id, name = place(masters, item.driver_id, item.name, item.phone)
        key = (item.platform, item.day, driver_key(driver_id, name, item.phone))
        if key in wanted:   # the same driver twice in one file is one day
            repeated += 1
            item = _merged(wanted[key][0], item)
        wanted[key] = (item, driver_id, name)
    days = {key[1] for key in wanted}
    stored: dict[tuple, list[Trip]] = defaultdict(list)
    if days:
        db.flush()   # the session does not flush by itself: rows added a moment ago must be found, not added twice
        for row in db.query(Trip).filter(Trip.company_name.in_(PLATFORMS), Trip.trip_date >= min(days), Trip.trip_date <= max(days)):
            stored[(row.company_name, row.trip_date)].append(row)
    report = {"read": len(items), "added": 0, "updated": 0, "same": 0, "repeated_in_file": repeated,
              "skipped": len(skip), "amount": 0.0, "not_in_master": []}
    for item, driver_id, name in wanted.values():
        values = day_values(item, driver_id, name, masters)
        report["amount"] += item.earnings
        rows = stored[(values["company_name"], item.day)]
        row = next((found for found in rows if same_driver(found.data or {}, values)), None)
        if not driver_id and row is not None and id_key((row.data or {}).get("driver_id", "")):
            # The master cannot place the file's driver, but a person has since put the driver on the row: that stays.
            values = {key: value for key, value in values.items() if key not in DRIVER_CELLS}
        elif not driver_id:
            report["not_in_master"].append(f"{name} ({_digits(item.phone) or 'no phone'})")
        if row is None:
            row = store_trip(Trip(source=source, created_by=editor), parse_trip({**values, "duty_closed_by": editor[:120]}), editor)
            db.add(row)
            rows.append(row)
            report["added"] += 1
            continue
        trip = parse_trip({**row.data, **values})
        if trip.model_dump() == MisTrip(**row.data).model_dump():
            report["same"] += 1
            continue
        store_trip(row, trip, editor)
        report["updated"] += 1
    report["amount"] = round(report["amount"], 2)
    report["not_in_master"] = sorted(set(report["not_in_master"]))
    return report
