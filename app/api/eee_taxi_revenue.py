"""EEE-Taxi -> Driver Revenue: the month's report. Uber and Rapido themselves are entered in the MIS."""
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


def _masters(db: Session) -> Masters:
    sync_if_stale(db)
    return Masters.build(db)


def _month(month: str) -> tuple[date, date]:
    try:
        return month_range(month)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/report")
def report(month: str = Query(), _: User = Depends(_eee_user), db: Session = Depends(get_db)):
    start, end = _month(month)
    return revenue_report(db, start, min(end, max(ist_today(), start)), _masters(db))


@router.get("/report/export")
def report_export(month: str = Query(), _: User = Depends(_eee_user), db: Session = Depends(get_db)):
    start, end = _month(month)
    content = revenue_workbook(revenue_report(db, start, min(end, max(ist_today(), start)), _masters(db)))
    return Response(content, media_type=XLSX_MEDIA_TYPE,
                    headers={"Content-Disposition": f'attachment; filename="Driver_Revenue_{start:%b-%y}.xlsx"'})
