"""The salary sheet as it stands: what the Salary page shows, and where a driver's dashboard reads that driver's line
(25 Dec 2026).

One place works it out, so the two can never say different pay. A submitted month is the sheet kept that day. Any other is
worked out afresh from Truein, the MIS, the challans and the debits and credits, and nothing of it is kept; the cash pending
entries are brought up to date first, as on every page that shows them.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Callable

from loguru import logger
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.services import eee_taxi_cash_pending as cash_pending
from app.services import eee_taxi_salary_months as salary_months
from app.services import truein
from app.services.eee_taxi_challans import challans_by_driver, debits_by_driver
from app.services.eee_taxi_driver_entries import entries_by_driver, recoverables_by_driver
from app.services.eee_taxi_driver_sync import sync_drivers
from app.services.eee_taxi_drivers import DriverRow, get_driver_rows
from app.services.eee_taxi_mis_query import IST_OFFSET, fare_by_driver, ist_today
from app.services.eee_taxi_punches import missed_punch_outs, punch_days
from app.services.eee_taxi_salary import salary_sheet
from app.services.eee_taxi_salary_grants import adjustments_by_driver, departments_by_driver, grants_by_driver, holds_by_driver
from app.services.eee_taxi_salary_payments import kept_sheet
from app.utils.clock import utcnow


class SheetUnread(Exception):
    """Why there is no sheet, in words for the page, and the HTTP status that goes with them."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Attendance:
    """What Truein has of everyone for some dates of one month."""
    start: date
    end: date
    summary: list[dict]          # a row a person: the days present, the hours worked
    shifts: list[dict]
    punches: list[dict] | None   # None when the log could not be read: the sheet still comes

    def missed(self) -> dict[str, list[dict]] | None:
        """The missed punch-outs, by driver."""
        return None if self.punches is None else missed_punch_outs(self.punches, self.start, self.end, utcnow() + IST_OFFSET)

    def days(self) -> dict[str, dict[date, dict]]:
        """Each driver's first In and last Out of each day. The log must have been read from the day before."""
        return punch_days(self.punches or [], self.start, self.end, utcnow() + IST_OFFSET)


def _punch_log(start: date, end: date, today: date) -> list[dict] | None:
    # The day after is read as well: a night shift's Out falls there.
    read_to = min(end + timedelta(days=1), today)
    try:
        return truein.fetch_punch_log(datetime.combine(start, time.min), datetime.combine(read_to, time(23, 59, 59)))
    except truein.TrueinError as exc:
        logger.warning("Truein punch log not read for {} to {}: {}", start, end, exc)
        return None


def read_attendance(start: date, end: date, today: date, day_before: bool = False) -> Attendance:
    """The days, the shifts and the punches, asked for side by side: one after the other they take three times as long.
    ``day_before``: the log from the day before, for ``days``. No connection to the database may be held meanwhile."""
    if not truein.has_timesheet_keys():
        raise SheetUnread(503, "The Truein attendance keys are not set on the server, so attendance cannot be read.")
    with ThreadPoolExecutor(2) as pool:
        punches = pool.submit(_punch_log, start - timedelta(days=1) if day_before else start, end, today)
        shifts = pool.submit(truein.fetch_shifts)
        try:
            return Attendance(start, end, truein.fetch_timesheet_summary(start, end), shifts.result(), punches.result())
        except truein.TrueinError as exc:
            raise SheetUnread(502, f"Attendance could not be read from Truein. {exc}") from exc


def _or_unknown(db: Session, what: str, read: Callable):
    """What decides an incentive and no more: None when it cannot be read, which the sheet shows as "Not known"."""
    try:
        return read()
    except SQLAlchemyError as exc:
        db.rollback()
        logger.warning("{} not read for the salary sheet: {}", what, exc)
        return None


def _or_no_sheet(db: Session, message: str, read: Callable):
    """What comes off the pay: without it no pay may be shown at all."""
    try:
        return read()
    except SQLAlchemyError as exc:
        db.rollback()
        raise SheetUnread(503, message) from exc


def kept(db: Session, month: str) -> dict | None:
    """The sheet of a submitted month, with what has been paid of it since: it no longer follows Truein."""
    record = salary_months.submitted(db, month)
    return {**kept_sheet(db, record), "submission": salary_months.info(record)} if record else None


def work_out(db: Session, drivers: list[DriverRow], read: Attendance, today: date) -> dict:
    """The sheet of the dates ``read`` is of, for everyone in Truein: the incentive of the three who earned most is decided
    between them all, so one driver's line cannot be worked out alone."""
    month = read.start.isoformat()[:7]

    def entries() -> dict[str, list[dict]]:
        cash_pending.sync(db, month)   # the cash pending worked out from the MIS, from December 2026 on
        return entries_by_driver(db, month)

    sheet = salary_sheet(
        read.summary, drivers, read.shifts, read.start, read.end, today, read.missed(),
        _or_unknown(db, "MIS trip fares", lambda: fare_by_driver(db, read.start, read.end)),
        _or_unknown(db, "Challan register", lambda: challans_by_driver(db, month)),
        _or_no_sheet(db, "The challan register could not be read, so the challans to debit are not known. Try again.", lambda: debits_by_driver(db, month)),
        _or_no_sheet(db, "The driver debits and credits could not be read, so the pay is not known. Try again.", entries),
        grants_by_driver(db, month), adjustments_by_driver(db, month), departments_by_driver(db, month),
        _or_no_sheet(db, "What is to be recovered could not be read, so the pay is not known. Try again.", lambda: recoverables_by_driver(db, month)),
        holds_by_driver(db, month))
    # A whole month that is over can be submitted: its salary is then kept as it is now.
    return {**sheet, "submission": None, "can_submit": sheet["full_month"] and read.end < today}


def sheet(db: Session, start: date, end: date) -> dict:
    """The sheet of these dates of one month, as the Salary page asks for it."""
    locked = kept(db, start.isoformat()[:7])
    if locked:
        return locked
    today = ist_today()
    if start > today:
        raise SheetUnread(400, "The From date is in the future: there is no attendance yet.")
    if end < start:
        raise SheetUnread(400, "The From date is after the To date.")
    if (start.year, start.month) != (end.year, end.month):
        raise SheetUnread(400, "Pick dates inside one month: salary is worked out month by month.")
    drivers = get_driver_rows(db)
    if truein.is_configured() and drivers and not any(driver.shift for driver in drivers):
        # The master was last copied before shifts and gender were kept: copy it again now.
        sync_drivers(db)
        drivers = get_driver_rows(db)
    db.commit()   # nothing is held on the database while Truein answers
    return work_out(db, drivers, read_attendance(start, min(end, today), today), today)
