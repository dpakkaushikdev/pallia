"""EEE-Taxi -> Driver Revenue: the report for a period. Uber and Rapido themselves are entered in the MIS."""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.services.auth import require_permission
from app.services.eee_taxi_challans import Masters
from app.services.eee_taxi_driver_sync import sync_if_stale
from app.services.eee_taxi_earnings import month_range
from app.services.eee_taxi_mis_query import ist_today
from app.services.eee_taxi_revenue_report import revenue_report, revenue_workbook
from app.services.eee_taxi_salary import XLSX_MEDIA_TYPE

router = APIRouter(prefix="/api/eee-taxi/revenue", tags=["eee-taxi"])
_eee_user = require_permission("eee_taxi")
MAX_DAYS = 400          # a year and a bit: longer is a mistyped date, not a report somebody wants


def whole_month(start: date, end: date) -> bool:
    """A period that is a month of its own, so the file and the sheet can be named for it. The month in
    progress counts: the report never goes past today."""
    if start.day != 1 or (start.year, start.month) != (end.year, end.month):
        return False
    return end == month_range(f"{start:%Y-%m}")[1] or end >= ist_today()


def _masters(db: Session) -> Masters:
    sync_if_stale(db)
    return Masters.build(db)


def _period(month: str, date_from: str, date_to: str) -> tuple[date, date]:
    """The month as before, or the From and To days the page now sends (the user, 19 Dec 2026: "today,
    yesterday, This Month, Last Month fixed filter over that, Date range based filter")."""
    if date_from or date_to:
        if not (date_from and date_to):
            raise HTTPException(400, "Give both From and To, or a month.")
        try:
            start, end = date.fromisoformat(date_from), date.fromisoformat(date_to)
        except ValueError as exc:
            raise HTTPException(400, "A date reads DD/MM/YYYY on the page and YYYY-MM-DD here.") from exc
        if end < start:
            raise HTTPException(400, "To is before From.")
        if (end - start).days + 1 > MAX_DAYS:
            raise HTTPException(400, f"That is more than {MAX_DAYS} days. Ask for a shorter period.")
        return start, end
    if not month:
        raise HTTPException(400, "Give a month, or a From and To.")
    try:
        return month_range(month)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


def _report(db: Session, month: str, date_from: str, date_to: str, clients: list[str], models: list[str],
            teams: list[str]) -> dict:
    start, end = _period(month, date_from, date_to)
    # Nothing is reported for a day that has not happened; a period wholly in the future gives its first day.
    return revenue_report(db, start, min(end, max(ist_today(), start)), _masters(db),
                          clients=set(clients), models=set(models), teams=set(teams))


@router.get("/report")
def report(month: str = Query(default=""), date_from: str = Query(default=""), date_to: str = Query(default=""),
           clients: list[str] = Query(default=[]), models: list[str] = Query(default=[]),
           teams: list[str] = Query(default=[]), _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    return _report(db, month, date_from, date_to, clients, models, teams)


@router.get("/report/export")
def report_export(month: str = Query(default=""), date_from: str = Query(default=""), date_to: str = Query(default=""),
                  clients: list[str] = Query(default=[]), models: list[str] = Query(default=[]),
                  teams: list[str] = Query(default=[]), _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """The same report as the screen, narrowed the same way, so the file always matches what was asked for."""
    found = _report(db, month, date_from, date_to, clients, models, teams)
    start, end = date.fromisoformat(found["from"]), date.fromisoformat(found["to"])
    named = f"{start:%b-%y}" if whole_month(start, end) else f"{start:%Y-%m-%d}_{end:%Y-%m-%d}"
    return Response(revenue_workbook(found), media_type=XLSX_MEDIA_TYPE,
                    headers={"Content-Disposition": f'attachment; filename="Driver_Revenue_{named}.xlsx"'})
