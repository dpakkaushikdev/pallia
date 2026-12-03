"""HR page: the attendance-based salary sheet and the month's attendance register, read from Truein."""
import calendar
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from loguru import logger
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import User
from app.services import truein
from app.services.auth import require_permission
from app.services.eee_taxi_attendance import attendance_register
from app.services.eee_taxi_challans import challans_by_driver
from app.services.eee_taxi_driver_sync import sync_drivers, sync_if_stale
from app.services.eee_taxi_drivers import get_driver_rows
from app.services.eee_taxi_mis_query import IST_OFFSET, fare_by_driver, ist_today
from app.services.eee_taxi_punches import missed_punch_outs
from app.services.eee_taxi_salary import XLSX_MEDIA_TYPE, salary_sheet, salary_workbook

router = APIRouter(prefix="/api/eee-taxi/hr", tags=["eee-taxi"])
# Salaries are not for everyone who bills EEE-Taxi trips: the HR page has its own tick on the Users page.
_hr_user = require_permission("eee_hr")


def _day(text: str, label: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise HTTPException(400, f"The {label} date is not a date.") from None


def _missed(start: date, end: date, today: date) -> dict[str, list[dict]] | None:
    """Missed punch-outs for the dates; None when the punch log cannot be read (the salary sheet still comes)."""
    # The day after is read as well: a night shift's Out falls there.
    read_to = min(end + timedelta(days=1), today)
    try:
        punches = truein.fetch_punch_log(datetime.combine(start, time.min), datetime.combine(read_to, time(23, 59, 59)))
    except truein.TrueinError as exc:
        logger.warning("Truein punch log not read for {} to {}: {}", start, end, exc)
        return None
    return missed_punch_outs(punches, start, end, datetime.utcnow() + IST_OFFSET)


def _revenue(db: Session, start: date, end: date) -> dict[str, dict] | None:
    """Each driver's Trip Fare in the MIS for the dates; None when it cannot be read (the sheet still comes)."""
    try:
        return fare_by_driver(db, start, end)
    except SQLAlchemyError as exc:
        db.rollback()
        logger.warning("MIS trip fares not read for {} to {}: {}", start, end, exc)
        return None


def _challans(db: Session, start: date, end: date) -> dict[str, list[dict]] | None:
    """Each driver's challans of the dates, for the quality incentive; None when the register cannot be read."""
    try:
        return challans_by_driver(db, start, end)
    except SQLAlchemyError as exc:
        db.rollback()
        logger.warning("Challan register not read for {} to {}: {}", start, end, exc)
        return None


def _sheet(db: Session, start_text: str, end_text: str) -> dict:
    start, end, today = _day(start_text, "From"), _day(end_text, "To"), ist_today()
    if start > today:
        raise HTTPException(400, "The From date is in the future: there is no attendance yet.")
    if end < start:
        raise HTTPException(400, "The From date is after the To date.")
    if (start.year, start.month) != (end.year, end.month):
        raise HTTPException(400, "Pick dates inside one month: salary is worked out month by month.")
    end = min(end, today)
    if not truein.has_timesheet_keys():
        raise HTTPException(503, "The Truein attendance keys are not set on the server, so attendance cannot be read.")
    sync_if_stale(db)
    drivers = get_driver_rows(db)
    if truein.is_configured() and drivers and not any(driver.shift for driver in drivers):
        # The master was last copied before shifts and gender were kept: copy it again now.
        sync_drivers(db)
        drivers = get_driver_rows(db)
    try:
        summary, shifts = truein.fetch_timesheet_summary(start, end), truein.fetch_shifts()
    except truein.TrueinError as exc:
        raise HTTPException(502, f"Attendance could not be read from Truein. {exc}") from exc
    return salary_sheet(summary, drivers, shifts, start, end, today, _missed(start, end, today), _revenue(db, start, end),
                        _challans(db, start, end))


@router.get("/salary")
def salary(start: str = Query(alias="from"), end: str = Query(alias="to"),
           _: User = Depends(_hr_user), db: Session = Depends(get_db)):
    return _sheet(db, start, end)


@router.get("/salary/export")
def salary_export(start: str = Query(alias="from"), end: str = Query(alias="to"),
                  _: User = Depends(_hr_user), db: Session = Depends(get_db)):
    sheet = _sheet(db, start, end)
    filename = f"Salary_{sheet['from']}_to_{sheet['to']}.xlsx"
    return Response(salary_workbook(sheet), media_type=XLSX_MEDIA_TYPE,
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


def _punches_around(start: date, read_to: date, today: date) -> list[dict] | None:
    """The punch log from the day before to the day after (night shifts cross midnight); None when it cannot be read."""
    try:
        return truein.fetch_punch_log(datetime.combine(start - timedelta(days=1), time.min),
                                      datetime.combine(min(read_to + timedelta(days=1), today), time(23, 59, 59)))
    except truein.TrueinError as exc:
        logger.warning("Truein punch log not read for the register from {}: {}", start, exc)
        return None


def _dashboard_url() -> str:
    url = settings.truein_dashboard_url.strip()
    return url if re.match(r"https?://", url) else "https://dashboard.truein.com/account/login"


@router.get("/attendance")
def attendance(month: str = Query(), _: User = Depends(_hr_user), db: Session = Depends(get_db)):
    found = re.fullmatch(r"(\d{4})-(\d{2})", month.strip())
    if not found or not 1 <= int(found.group(2)) <= 12 or int(found.group(1)) < 2000:
        raise HTTPException(400, "Pick a month.")
    start, today = date(int(found.group(1)), int(found.group(2)), 1), ist_today()
    if start > today:
        raise HTTPException(400, "That month has not begun: there is no attendance yet.")
    if not truein.has_timesheet_keys():
        raise HTTPException(503, "The Truein attendance keys are not set on the server, so attendance cannot be read.")
    read_to = min(start.replace(day=calendar.monthrange(start.year, start.month)[1]), today)
    sync_if_stale(db)
    drivers = get_driver_rows(db)
    # The punch log is read alongside the days: together they take a few seconds, one after the other twice that.
    with ThreadPoolExecutor(1) as pool:
        log = pool.submit(_punches_around, start, read_to, today)
        try:
            daily = truein.fetch_daily_summaries(start, read_to)
        except truein.TrueinError as exc:
            raise HTTPException(502, f"Attendance could not be read from Truein. {exc}") from exc
        punches = log.result()
    register = attendance_register(daily, punches, drivers, start, today, datetime.utcnow() + IST_OFFSET)
    return {**register, "truein_url": _dashboard_url()}
