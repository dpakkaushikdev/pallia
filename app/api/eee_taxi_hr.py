"""HR page: the attendance-based salary sheet, read from Truein for the dates asked for."""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.services import truein
from app.services.auth import require_permission
from app.services.eee_taxi_driver_sync import sync_drivers, sync_if_stale
from app.services.eee_taxi_drivers import get_driver_rows
from app.services.eee_taxi_mis_query import ist_today
from app.services.eee_taxi_salary import XLSX_MEDIA_TYPE, salary_sheet, salary_workbook

router = APIRouter(prefix="/api/eee-taxi/hr", tags=["eee-taxi"])
# Salaries are not for everyone who bills EEE-Taxi trips: the HR page has its own tick on the Users page.
_hr_user = require_permission("eee_hr")


def _day(text: str, label: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise HTTPException(400, f"The {label} date is not a date.") from None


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
    return salary_sheet(summary, drivers, shifts, start, end, today)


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
