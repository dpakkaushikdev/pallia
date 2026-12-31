"""Cash pending worked out by the app (the user, 8 Dec 2026), from the December 2026 salary on.

Up to 6 Dec 2026 cash pending was the ops team's own report, loaded with ``scripts.load_cash_pending``. From then
on, for each driver and platform (MMT, Uber, Rapido) and salary month (the 7th to the 6th of the next month):

    cash pending = Cash to be Collected in the MIS - what he handed in on the Cash Collection page

What he handed in is the client's cash and online, plus the parking, toll and other expenses he paid on that
collection (counted with the row's client; on an older AppSheet row with several clients, with the one with the
most money). Daily Rental is not cash pending, and a Daily Rental driver (his department in Truein) has none at
all: he pays us a daily rent, the cash of his rides is his own and what he hands in is rent (the user, 9 Dec
2026), so his rides and collections are left out of the entries and the Cash report. The result is kept as one Cash Pending entry a driver a platform
(``source`` "mis"), so the Cash Pending page, the salary sheet, submitting and Recoverable work as for any entry.
``sync`` brings those entries up to date; an entry a submitted salary has dealt with is never changed.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import EeeTaxiCashCollection as Collection
from app.models import EeeTaxiDriverEntry as Entry
from app.models import EeeTaxiMisTrip as Trip
from app.services.eee_taxi_driver_entries import (BRANCHES, CASH, CASH_LINES, CREDIT, DEBIT, NOT_FIXED, SETTLED, TO_RECOVER,
                                                  all_types, now_ist, status_of)
from app.services.eee_taxi_drivers import get_driver_rows
from app.services.eee_taxi_earnings import number
from app.services.eee_taxi_mis import id_key, of_driver
from app.services.eee_taxi_mis_query import driver_is, field as trip_field
from app.utils.clock import utcnow

LIVE_FROM = "2026-12"   # before it, the loaded report stands
PERIOD_END_DAY = 6      # the 6th ends a salary month's period (the user, 8 Dec 2026)
SOURCE, EDITOR = "mis", "Worked out from the MIS"
ENTRY_DAY = 28          # the day the entry is dated, as the loaded report's were
PLATFORM_OF = {"MMT": "mmt", "Uber": "uber", "Rapido": "rapido"}   # MIS company / Cash Collection client -> key
LABEL = {"mmt": "MMT", "uber": "Uber", "rapido": "Rapido"}

Key = tuple[str, str]   # (platform, id_key of the driver's Truein ID)
RENTAL = "daily rental"   # in a driver's department in Truein


def is_rental(driver) -> bool:
    """A Daily Rental driver runs our taxi on rent: he keeps the cash of his rides and pays us the rent."""
    return RENTAL in " ".join(str(getattr(driver, "department", "") or "").lower().replace("-", " ").split())


def rental_keys(drivers: dict) -> set[str]:
    """The drivers (by id_key of the Truein ID) who have no cash pending: the Daily Rental ones."""
    return {key for key, driver in drivers.items() if is_rental(driver)}


def _next_month(month: str) -> tuple[int, int]:
    year, number_ = int(month[:4]), int(month[5:])
    return (year + 1, 1) if number_ == 12 else (year, number_ + 1)


def period(month: str) -> tuple[date, date]:
    """The days of a salary month's cash: the 7th of the month to the 6th of the next, both included."""
    year, number_ = int(month[:4]), int(month[5:])
    return date(year, number_, PERIOD_END_DAY + 1), date(*_next_month(month), PERIOD_END_DAY)


def month_of_day(day: date) -> str:
    """The salary month whose cash a day belongs to."""
    if day.day > PERIOD_END_DAY:
        return f"{day.year}-{day.month:02d}"
    return f"{day.year - 1}-12" if day.month == 1 else f"{day.year}-{day.month - 1:02d}"


def due(db: Session, start: date, end: date, skip: frozenset[str] | set[str] = frozenset(), only: str = "") -> tuple[dict[Key, float], int]:
    """Cash to be Collected in the MIS by driver and platform, and how many rows with cash have no driver.
    ``skip``: drivers left out (Daily Rental). ``only``: one driver's, by his Truein ID."""
    found: dict[Key, float] = defaultdict(float)
    unplaced = 0
    rows = db.query(Trip.company_name, trip_field("driver_id"), trip_field("cash_to_receive")).filter(
        Trip.company_name.in_(PLATFORM_OF), Trip.trip_date >= start, Trip.trip_date <= end, *([driver_is(only)] if only else []))
    for company, typed, amount in rows:
        cash = number(amount)
        if not cash:
            continue
        driver = id_key(typed)
        if not driver:
            unplaced += 1
            continue
        if driver in skip:
            continue
        found[(PLATFORM_OF[company], driver)] += cash
    return {key: round(value, 2) for key, value in found.items()}, unplaced


def _handed_in(row: Collection) -> dict[str, int]:
    """What one collection hands in for each platform, its expenses with the row's client."""
    money = {key: (getattr(row, f"{key}_cash") or 0) + (getattr(row, f"{key}_online") or 0) for key in LABEL}
    expenses = (row.parking_toll or 0) + (row.misc_expense or 0)
    client = PLATFORM_OF.get(row.client)
    if expenses and not row.client and any(money.values()):
        client = max(money, key=money.get)   # an older AppSheet row with several clients
    if expenses and client:
        money[client] += expenses
    return money


def collected(db: Session, start: date, end: date, skip: frozenset[str] | set[str] = frozenset(), only: str = "") -> dict[Key, float]:
    """What the drivers handed in on the Cash Collection page, by driver and platform (``skip`` and ``only`` as in ``due``)."""
    found: dict[Key, float] = defaultdict(float)
    rows = db.query(Collection).filter(Collection.collected_at >= datetime.combine(start, time.min),
                                       Collection.collected_at <= datetime.combine(end, time.max), *([of_driver(Collection.driver_id, only)] if only else []))
    for row in rows:
        driver = id_key(row.driver_id or "")
        if driver in skip:
            continue
        for platform, amount in _handed_in(row).items():
            if driver and amount:
                found[(platform, driver)] += amount
    return dict(found)


def _source_id(month: str, key: Key) -> str:
    return f"mis|{month[2:4]}{month[5:]}|{key[0]}|{key[1]}"[:40]


def _values(month: str, key: Key, owed: float, handed: float, drivers: dict, codes: dict[str, str]) -> dict:
    platform, driver_key = key
    driver = drivers.get(driver_key)
    pending = round(owed - handed)
    start, end = period(month)
    values = {"entry_at": datetime(int(month[:4]), int(month[5:]), ENTRY_DAY), "branch": BRANCHES[0],
              "driver_id": driver.truein_id if driver else driver_key, "driver_name": driver.name if driver else driver_key,
              "amount_type": DEBIT if pending > 0 else CREDIT, "sub_type": NOT_FIXED,
              "reason_code": codes.get(CASH_LINES[platform]), "reason": CASH_LINES[platform], "amount": abs(pending),
              "section": CASH, "debit_month": month, "settled_as": None, "entered_by_name": EDITOR,
              "remarks": (f"{LABEL[platform]} cash to be collected {owed:,.0f}, handed in {handed:,.0f}, "
                          f"{start:%d %b %Y} to {end:%d %b %Y}")}
    if driver is None or driver.status == "Deactive":
        values["settled_as"], values["debit_month"] = TO_RECOVER, None   # he has left: to be recovered from him
    return values


def sync(db: Session, month: str) -> dict:
    """Brings the month's worked-out Cash Pending entries up to date and commits. Does nothing before LIVE_FROM or
    once the month's salary is submitted."""
    from app.services.eee_taxi_salary_months import locked_months   # it reads the entries service too

    if month < LIVE_FROM or month in locked_months(db):
        return {"added": 0, "updated": 0, "removed": 0, "unplaced": 0}
    start, end = period(month)
    drivers = {id_key(driver.truein_id): driver for driver in get_driver_rows(db) if driver.truein_id}
    rental = rental_keys(drivers)
    owed, unplaced = due(db, start, end, rental)
    handed = collected(db, start, end, rental)
    codes = {line.name: line.code for line in all_types(db) if line.section == CASH}
    prefix = _source_id(month, ("", ""))[:-2]
    kept = {row.source_id: row for row in db.query(Entry).filter(Entry.source == SOURCE, Entry.source_id.startswith(prefix))}
    done = {"added": 0, "updated": 0, "removed": 0, "unplaced": unplaced}
    wanted = set()
    for key in set(owed) | set(handed):
        values = _values(month, key, owed.get(key, 0), handed.get(key, 0), drivers, codes)
        source_id = _source_id(month, key)
        row = kept.get(source_id)
        if row is not None and (row.settled_in or row.recovered_in):
            wanted.add(source_id)   # a submitted salary dealt with it
            continue
        if not values["amount"]:
            continue
        wanted.add(source_id)
        if row is None:
            db.add(Entry(**values, source=SOURCE, source_id=source_id, created_by=EDITOR, updated_by=EDITOR,
                         updated_at=utcnow()))
            done["added"] += 1
        elif any(getattr(row, field) != value for field, value in values.items()):
            for field, value in values.items():
                setattr(row, field, value)
            row.updated_at = utcnow()
            done["updated"] += 1
    for source_id, row in kept.items():
        if source_id not in wanted and not (row.settled_in or row.recovered_in):
            db.delete(row)   # nothing is pending any more
            done["removed"] += 1
    try:
        db.commit()
    except IntegrityError:
        db.rollback()   # another request wrote the same entries at the same moment; theirs stand
    return done


def open_months(today: date) -> list[str]:
    """The salary months whose cash is worked out now: from LIVE_FROM to the one today is in."""
    months, month = [], LIVE_FROM
    last = month_of_day(today)
    while month <= last:
        months.append(month)
        month = "%d-%02d" % _next_month(month)
    return months


def standing(db: Session, truein_id: str, rental: bool = False) -> dict[str, int]:
    """One driver's cash pending, platform by platform, as the Cash Pending page will show it once it has brought its
    entries up to date (``sync``): what no submitted salary has taken yet. Nothing is written here, so the months still
    worked out from the MIS are worked out again, for this driver alone. ``rental``: a Daily Rental driver has none of those."""
    from app.services.eee_taxi_salary_months import locked_months   # it reads the entries service too

    locked, key = locked_months(db), id_key(truein_id)
    months = [month for month in open_months(now_ist().date()) if month not in locked]
    worked_out = tuple(_source_id(month, ("", ""))[:-2] for month in months)
    platforms = {name: platform for platform, name in CASH_LINES.items()}
    found = {**{platform: 0 for platform in LABEL}, "other": 0}   # other: a line added to the cash pending master
    kept = db.query(Entry.reason, Entry.amount_type, Entry.amount, Entry.section, Entry.entry_at, Entry.debit_month, Entry.settled_in, Entry.recovered_in,
                    Entry.settled_as, Entry.source, Entry.source_id).filter(Entry.section == CASH, of_driver(Entry.driver_id, truein_id)).all()
    settled = {row.source_id for row in kept if row.settled_in or row.recovered_in}
    for row in kept:
        if row.source == SOURCE and not (row.settled_in or row.recovered_in) and (row.source_id or "").startswith(worked_out):
            continue
        if status_of(row) != SETTLED:
            found[platforms.get(row.reason, "other")] += row.amount if row.amount_type == DEBIT else -row.amount
    for month in [] if rental else months:
        owed, _ = due(db, *period(month), only=truein_id)
        handed = collected(db, *period(month), only=truein_id)
        for platform in LABEL:
            if _source_id(month, (platform, key)) not in settled:
                found[platform] += round(owed.get((platform, key), 0) - handed.get((platform, key), 0))
    return found




def by_day(db: Session, start: date, end: date, client: str = "") -> list[dict]:
    """The Cash by day report: one line a driver a day a client, with the cash to be collected (MIS), what he
    handed in (Cash Collection: cash, online and the row's expenses) and the difference. A MIS row with no
    Driver ID is shown under its own name, so it can be found and fixed."""
    platforms = [client] if client in PLATFORM_OF else list(PLATFORM_OF)
    lines: dict[tuple, dict] = {}
    drivers = {id_key(driver.truein_id): driver for driver in get_driver_rows(db) if driver.truein_id}
    rental = rental_keys(drivers)

    def line(day: date, company: str, driver: str, name: str, phone: str) -> dict:
        known = drivers.get(driver)
        key = (day, company, driver or f"?{name}{phone}")
        return lines.setdefault(key, {"date": day.isoformat(), "client": company,
                                      "driver_id": known.truein_id if known else "",
                                      "driver_name": known.name if known else name,
                                      "mobile": (known.mobile if known else phone) or "",
                                      "to_collect": 0.0, "collected": 0.0})

    trips = db.query(Trip.trip_date, Trip.company_name, Trip.data).filter(
        Trip.company_name.in_(platforms), Trip.trip_date >= start, Trip.trip_date <= end)
    for day, company, data in trips:
        data = data or {}
        cash = number(data.get("cash_to_receive"))
        driver = id_key(data.get("driver_id", ""))
        if driver in rental:
            continue
        if cash or driver:
            line(day, company, driver, data.get("driver_name", ""), data.get("driver_contact", ""))["to_collect"] += cash
    rows = db.query(Collection).filter(Collection.collected_at >= datetime.combine(start, time.min),
                                       Collection.collected_at <= datetime.combine(end, time.max))
    names = {key: name for name, key in PLATFORM_OF.items()}
    for row in rows:
        if id_key(row.driver_id or "") in rental:
            continue
        for platform, amount in _handed_in(row).items():
            if amount and names[platform] in platforms:
                found = line(row.collected_at.date(), names[platform], id_key(row.driver_id or ""), row.driver_name, "")
                found["collected"] += amount
    # To the paisa: the page rounds what it shows, so its totals agree with Uber's own (not a rupee a line off).
    result = [{**values, "to_collect": round(values["to_collect"], 2), "collected": round(values["collected"], 2),
               "pending": round(values["to_collect"] - values["collected"], 2)}
              for values in lines.values() if values["to_collect"] or values["collected"]]
    result.sort(key=lambda r: (r["date"], r["driver_name"].lower(), r["client"]))
    return result   # every line of the dates: the endpoint takes 93 days at most, and a list cut short gave totals that were short
