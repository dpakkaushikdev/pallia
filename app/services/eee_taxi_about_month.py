"""The year and one month of one driver or one cab, for the dashboard the two masters show when one is picked
(``eee_taxi_about``, which has what stands now).

* **A month still running is measured against the same days of the month before**, one that is over against the whole of it.
* **What a driver earned is the Trip Fare under their Driver ID**, the figure the salary sheet reads (``fare_by_driver``) and the
  one Trip MIS adds up when it is opened on them: the corporate trips, Uber and Rapido, and the runs to the workshop they are
  credited with. A trip that names a driver and carries no Driver ID is nobody's here, though Driver Revenue places such a one by
  the phone or the name on it. **What a cab earned is the company's income**, so without those runs, as on the vehicle master's
  Overview. Hired cabs are in neither, and nothing dated after today is.
* **The attendance and the pay are asked for on their own** (``driver_attendance``): Truein takes seconds to answer, and one that
  does not answer costs those two cards and no more.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import Numeric, case, cast, distinct, func
from sqlalchemy.orm import Session

from app.models import EeeTaxiCashCollection as Collection
from app.models import EeeTaxiChallan as Challan
from app.models import EeeTaxiDriverEntry as Entry
from app.models import EeeTaxiJobCard as JobCard
from app.models import EeeTaxiMisTrip as Trip
from app.models import EeeTaxiSalaryMonth
from app.models import EeeTaxiVehicleDay as CabDay
from app.services import eee_taxi_cash_pending as cash_pending
from app.services import eee_taxi_driver_portal as portal
from app.services import eee_taxi_salary_live as salary_live
from app.services.eee_rights import PHOTO_PAGES
from app.services.eee_taxi_about import ENTRY_PAGES, any_of, challans_of, entries_of, job_lines, parts, read
from app.services.eee_taxi_business import next_month
from app.services.eee_taxi_cost_centres import normalize_vehicle_no
from app.services.eee_taxi_driver_entries import CASH, CASH_LINES, DEBIT, OPEN, drivers_by_id, month_of, status_of
from app.services.eee_taxi_drivers import DriverRow, get_driver_rows
from app.services.eee_taxi_earnings import number
from app.services.eee_taxi_home_summary import _faces, _sees
from app.services.eee_taxi_mis import id_key, of_driver
from app.services.eee_taxi_mis_platforms import hours_number
from app.services.eee_taxi_mis_query import _amount, _closed, cab_is, driver_is, fare_by_driver, field, is_income
from app.services.eee_taxi_mis_zones import PLATFORMS
from app.services.eee_taxi_notifications import month_text
from app.services.eee_taxi_revenue_report import _trip_hours
from app.services.eee_taxi_salary_months import SUBMITTED
from app.services.eee_taxi_vehicles import get_vehicle_rows

MONTHS = 12   # of the strip a month is pressed on
TRIP_KEYS = ("driver_id", "driver_name", "cab_no", "trip_fare", "total_kms", "no_of_trips", "driver_hours", "pickup_time", "trip_end_date", "drop_time")
OWN = func.lower(field("hired")) != "yes"


@dataclass(frozen=True)
class Span:
    """A month as it is counted: its days so far, and the days it is measured against."""
    first: date
    to: date
    was_first: date
    was_to: date
    running: bool

    @classmethod
    def of(cls, first: date, today: date) -> "Span":
        last, was_last = next_month(first) - timedelta(days=1), first - timedelta(days=1)
        running, was_first = first <= today <= last, was_last.replace(day=1)
        return cls(first, min(last, today), was_first, min(was_last, was_first + (today - first)) if running else was_last, running)

    @property
    def month(self) -> str:
        return self.first.isoformat()[:7]

    def has(self, day: date | None) -> bool:
        return day is not None and self.first <= day <= self.to


# ---- the trips ----

def _year(db: Session, today: date, *mine) -> list[dict]:
    """What was earned in each of the twelve months up to this one."""
    months = [today.replace(day=1)]
    while len(months) < MONTHS:
        months.insert(0, (months[0] - timedelta(days=1)).replace(day=1))
    found = {first: 0.0 for first in months}
    for day, fare in db.query(Trip.trip_date, _amount("trip_fare")).filter(Trip.trip_date >= months[0], Trip.trip_date <= today, OWN, *mine).group_by(Trip.trip_date):
        found[day.replace(day=1)] += float(fare or 0)
    return [{"month": first.isoformat()[:7], "fare": round(fare)} for first, fare in found.items()]


def _trips(db: Session, span: Span, *mine) -> tuple[list, list]:
    """The month's trips and those of the days it is measured against, in one read."""
    rows = db.query(Trip.trip_date.label("day"), Trip.company_name.label("client"), _closed().label("closed"), *(field(key).label(key) for key in TRIP_KEYS)).filter(
        Trip.trip_date >= span.was_first, Trip.trip_date <= span.to, OWN, *mine).all()
    return [row for row in rows if row.day >= span.first], [row for row in rows if row.day <= span.was_to]


def _count(row) -> int:
    """The trips a row stands for: a day on Uber or Rapido is as many as the rides it says, and may not say."""
    return round(number(row.no_of_trips)) if row.client in PLATFORMS else 1


def _hours(row) -> float:
    """As Driver Revenue has them: from pick-up to drop, and a platform's day by its hours online."""
    return hours_number(row.driver_hours) if row.client in PLATFORMS else _trip_hours(row.day, row.pickup_time, row.trip_end_date, row.drop_time)


def _figures(rows: list, first: date, last: date) -> dict:
    """What some trips come to, and day by day. ``km_fare``: the fare of the trips whose kilometres are known, for what a
    kilometre earned."""
    daily = [0.0] * ((last - first).days + 1)
    found = {"n": 0, "rides": 0, "open": 0, "km": 0.0, "km_trips": 0, "km_fare": 0.0, "hours": 0.0}
    days = set()
    for row in rows:
        fare, km, trips = number(row.trip_fare), number(row.total_kms), _count(row)
        daily[(row.day - first).days] += fare
        found["n"] += trips
        found["rides"] += trips if row.client in PLATFORMS else 0
        found["open"] += not row.closed
        found["hours"] += _hours(row)
        if km > 0:
            found["km"], found["km_trips"], found["km_fare"] = found["km"] + km, found["km_trips"] + 1, found["km_fare"] + fare
        if trips or fare:   # online all day without a ride is no day worked
            days.add(row.day)
    return {**found, "fare": round(sum(daily)), "km": round(found["km"]), "km_fare": round(found["km_fare"]), "hours": round(found["hours"], 1),
            "days": len(days), "daily": [round(fare) for fare in daily]}


def _by(rows: list, name) -> list[dict]:
    """The trips grouped by ``name`` of a row (None: left out), the one that earned most first."""
    found: dict = {}
    for row in rows:
        key = name(row)
        if key:
            one = found.setdefault(key, {"key": key, "fare": 0.0, "n": 0, "days": set(), "row": row})
            one["fare"], one["n"] = one["fare"] + number(row.trip_fare), one["n"] + _count(row)
            one["days"].add(row.day)
    return [{**one, "fare": round(one["fare"]), "days": len(one["days"])} for one in sorted(found.values(), key=lambda one: (-one["fare"], -one["n"], one["key"]))]


def _clients(rows: list) -> list[dict]:
    return [{"name": one["key"], "fare": one["fare"], "n": one["n"], "days": one["days"], "platform": one["key"] in PLATFORMS}
            for one in _by(rows, lambda row: row.client)]


def _place(earned: dict[str, float], mine: str) -> dict:
    """Where one stands among all who earned in these days, and what one of them earned on average."""
    earned = {key: fare for key, fare in earned.items() if fare > 0}
    own = earned.get(mine, 0)
    return {"place": 1 + sum(fare > own for fare in earned.values()) if own else None, "of": len(earned),
            "average": round(sum(earned.values()) / len(earned)) if earned else 0}


def _shown(span: Span) -> dict:
    return {"month": span.month, "from": span.first.isoformat(), "to": span.to.isoformat(), "was_from": span.was_first.isoformat(),
            "was_to": span.was_to.isoformat(), "running": span.running}


# ---- what else a month has ----

def _challans(rows: Iterable[Challan], span: Span) -> dict:
    here = [one for one in rows if one.offence_at and span.has(one.offence_at.date())]
    left = [one for one in here if not one.driver_debit]
    return {"n": len(here), "amount": sum(one.amount or 0 for one in here), "left": len(left), "left_amount": sum(one.amount or 0 for one in left),
            "unpaid": sum(not one.paid for one in here)}


def _entries(rows: Iterable[Entry], span: Span) -> dict:
    """The debits and credits this month's salary takes: by the date of an entry, or by its debit month (``month_of``)."""
    here = [row for row in rows if month_of(row) == span.month]
    debits = [row for row in here if row.amount_type == DEBIT]
    return {"n": len(here), "debit": sum(row.amount for row in debits), "credit": sum(row.amount for row in here if row.amount_type != DEBIT),
            "left": sum(row.amount for row in debits if status_of(row) == OPEN)}


def _handed_in_last(db: Session, truein_id: str) -> dict | None:
    """The driver's last visit to the counter: the day, and everything handed in on it (cash, online and the expenses)."""
    row = db.query(Collection).filter(of_driver(Collection.driver_id, truein_id)).order_by(Collection.collected_at.desc()).first()
    paid = [getattr(row, f"{client}_{kind}") or 0 for client in ("uber", "mmt", "rapido", "rental") for kind in ("cash", "online")] if row else []
    return {"date": row.collected_at.date().isoformat(), "amount": sum(paid) + (row.parking_toll or 0) + (row.misc_expense or 0)} if row else None


def _cash(db: Session, truein_id: str, span: Span, today: date) -> dict:
    """The cash of the rides against what was handed in, over the salary month's own days, the 7th to the 6th: the running
    ones for the month still running. Before December 2026 the ops team worked it out themselves, and only what was left is known."""
    month = cash_pending.month_of_day(today) if span.running else span.month
    start, end = cash_pending.period(month)
    end = min(end, today)
    if month < cash_pending.LIVE_FROM:
        platforms, left = {name: platform for platform, name in CASH_LINES.items()}, {}
        for row in db.query(Entry).filter(Entry.section == CASH, of_driver(Entry.driver_id, truein_id)):
            if row.entry_at.strftime("%Y-%m") == month and row.reason in platforms:
                platform = platforms[row.reason]
                left[platform] = left.get(platform, 0) + (row.amount if row.amount_type == DEBIT else -row.amount)
        rows = [{"name": cash_pending.LABEL[platform], "left": left[platform]} for platform in cash_pending.LABEL if platform in left]
        return {"from": start.isoformat(), "to": end.isoformat(), "loaded": True, "rows": rows}
    owed, _ = cash_pending.due(db, start, end, only=truein_id)
    handed, key = cash_pending.collected(db, start, end, only=truein_id), id_key(truein_id)
    rows = [{"name": name, "owed": round(owed.get((platform, key), 0)), "handed": round(handed.get((platform, key), 0)),
             "left": round(owed.get((platform, key), 0) - handed.get((platform, key), 0))} for platform, name in cash_pending.LABEL.items()]
    return {"from": start.isoformat(), "to": end.isoformat(), "loaded": False, "rows": [row for row in rows if row["owed"] or row["handed"]]}


# ---- a driver ----

def driver_year(db: Session, truein_id: str, today: date) -> list[dict]:
    return _year(db, today, driver_is(truein_id))


def driver_month(db: Session, rights: dict[str, str], truein_id: str, first: date, today: date) -> dict:
    span, key = Span.of(first, today), id_key(truein_id)
    drivers = drivers_by_id(get_driver_rows(db))
    driver = drivers.get(key)
    rental = cash_pending.is_rental(driver) if driver else False

    def trips() -> dict:
        now, was = _trips(db, span, driver_is(truein_id))
        cabs = sorted(_by(now, lambda row: normalize_vehicle_no(row.cab_no)), key=lambda one: -one["days"])
        return {"now": _figures(now, span.first, span.to), "was": _figures(was, span.was_first, span.was_to), "clients": _clients(now),
                "cabs": [{"cab": one["key"], "days": one["days"], "n": one["n"]} for one in cabs]}

    def team() -> dict:
        earned = {id_: found["fare"] for id_, found in fare_by_driver(db, span.first, span.to).items() if id_ in drivers or id_ == key}
        return _place(earned, key)

    return {**_shown(span), **parts(db, rights, {
        "trips": ((), trips),
        "team": ((), team),
        "challans": (("maint.challan",), lambda: _challans(challans_of(db, of_driver(Challan.driver_id, truein_id)), span)),
        "entries": (tuple(ENTRY_PAGES.values()), lambda: _entries(entries_of(db, rights, truein_id), span)),
        "cash": (("ops.cash_pending",), lambda: {"rental": True} if rental else _cash(db, truein_id, span, today)),
        "handed_in": (("ops.cash_collection",), lambda: _handed_in_last(db, truein_id)),
    })}


def _last_salary(db: Session, key: str, but: str) -> dict | None:
    """The newest submitted month's net pay of the driver, other than the month on show."""
    record = db.query(EeeTaxiSalaryMonth).filter(EeeTaxiSalaryMonth.status == SUBMITTED, EeeTaxiSalaryMonth.month != but).order_by(EeeTaxiSalaryMonth.month.desc()).first()
    row = _line(record.sheet, key) if record else None
    return {"month": record.month, "month_text": month_text(record.month), "net_pay": row["net_pay"]} if row and row.get("net_pay") is not None else None


def _line(sheet: dict, key: str) -> dict | None:
    return next((row for row in sheet.get("rows", []) if id_key(row.get("truein_id") or "") == key), None)


def driver_attendance(db: Session, rights: dict[str, str], driver: DriverRow, first: date, today: date) -> dict:
    """The month's calendar, for whoever sees Attendance, and the driver's line of the salary sheet, for whoever sees Salary."""
    span, key = Span.of(first, today), id_key(driver.truein_id)
    days, pay = _sees(rights, "hr.attendance"), _sees(rights, "hr.salary")
    kept = salary_live.kept(db, span.month) if pay else None
    found: dict = {"month": span.month}
    if pay:
        found["last"] = read(db, "last salary", lambda: _last_salary(db, key, span.month))
    if not (days or pay):
        return found
    drivers, taken, why = get_driver_rows(db), None, ""
    if days or not kept:
        db.commit()   # nothing is held on the database while Truein answers
        try:
            taken = salary_live.read_attendance(span.first, span.to, today, day_before=True)
        except salary_live.SheetUnread as exc:
            why = str(exc)
    if days:
        found["attendance"] = {"unread": why} if taken is None else {"log": taken.punches is not None, **portal.month_attendance(
            driver, taken.summary, taken.shifts, span.first, span.to, today, (taken.missed() or {}).get(key, []), taken.days().get(key, {}), db)}
    if pay:
        try:
            sheet = kept or (salary_live.work_out(db, drivers, taken, today) if taken else None)
        except salary_live.SheetUnread as exc:
            sheet, why = None, str(exc)
        found["salary"] = {"unread": why} if sheet is None else {"row": _line(sheet, key), "submitted": bool(kept), "full": bool(sheet.get("full_month"))}
    return found


# ---- a cab ----

def cab_year(db: Session, plate: str, today: date) -> list[dict]:
    return _year(db, today, cab_is(plate), is_income())


def _fleet(db: Session, span: Span, plate: str) -> dict:
    """Where the cab stands among ours, and what a kilometre earned them all. By the typed kilometres of the trips."""
    ours = {normalize_vehicle_no(row.vehicle_no) for row in get_vehicle_rows(db)} | {plate}
    fare, km = (cast(func.nullif(field(key), ""), Numeric(16, 2)) for key in ("trip_fare", "total_kms"))
    # Grouped by the column's label: Postgres does not see two spellings of the same JSON lookup as one column.
    rows = db.query(field("cab_no").label("plate"), func.coalesce(func.sum(fare), 0), func.coalesce(func.sum(km), 0),
                    func.coalesce(func.sum(case((km > 0, fare), else_=0)), 0)).filter(
        Trip.trip_date >= span.first, Trip.trip_date <= span.to, OWN, is_income()).group_by("plate").all()
    rows = [(normalize_vehicle_no(typed), float(earned), float(kms), float(of_them)) for typed, earned, kms, of_them in rows]
    rows = [row for row in rows if row[0] in ours]
    earned: dict[str, float] = {}
    for found, money, _, _ in rows:
        earned[found] = earned.get(found, 0) + money
    kms = sum(row[2] for row in rows)
    return {**_place(earned, plate), "a_km": round(sum(row[3] for row in rows) / kms, 1) if kms else None}


def _tracker(db: Session, plate: str, first: date, last: date, today: date) -> dict | None:
    """What the tracker counted: the kilometres and the days the cab moved. None unless the fleet's own day table has every
    day (it begins on 15 December 2026): a few days of a month are not the month. Today's own figure comes in during the day,
    so the day still running may be missing; a month with no day at all is not the tracker's to tell."""
    known = db.query(func.count(distinct(CabDay.day))).filter(CabDay.day >= first, CabDay.day <= last, CabDay.distance_km > 0).scalar() or 0
    if known < max(1, (last - first).days + (last != today)):
        return None
    km, days = db.query(func.coalesce(func.sum(CabDay.distance_km), 0), func.count(CabDay.day)).filter(
        CabDay.vehicle_no == plate, CabDay.day >= first, CabDay.day <= last, CabDay.distance_km > 0).one()
    return {"km": round(float(km)), "days": int(days)}


def cab_month(db: Session, rights: dict[str, str], plate: str, first: date, today: date) -> dict:
    span = Span.of(first, today)

    def trips() -> dict:
        now, was = _trips(db, span, cab_is(plate), is_income())
        drivers = _by(now, lambda row: id_key(row.driver_id) or row.driver_name.strip())
        faces = _faces(db, [one["key"] for one in drivers]) if any_of(rights, PHOTO_PAGES) else {}
        return {"now": _figures(now, span.first, span.to), "was": _figures(was, span.was_first, span.was_to), "clients": _clients(now),
                "drivers": [{"id": one["row"].driver_id, "name": one["row"].driver_name, "photo": faces.get(one["key"]), "fare": one["fare"],
                             "n": one["n"], "days": one["days"]} for one in drivers]}

    def repairs() -> dict:
        lines = [line for line in job_lines(db, JobCard.vehicle_no == plate) if span.first.isoformat() <= line["date"] <= span.to.isoformat()]
        return {"n": len(lines), "cost": sum(line["cost"] for line in lines), "days": round(sum(line["days"] for line in lines), 1)}

    return {**_shown(span), **parts(db, rights, {
        "trips": ((), trips),
        "team": ((), lambda: _fleet(db, span, plate)),
        "tracker": ((), lambda: {"now": _tracker(db, plate, span.first, span.to, today), "was": _tracker(db, plate, span.was_first, span.was_to, today)}),
        "repairs": (("maint.jobs",), repairs),
        "challans": (("maint.challan",), lambda: _challans(challans_of(db, Challan.vehicle_no == plate), span)),
    })}

