"""EEE-Taxi -> Uber & Rapido (what drivers earned on the two platforms) and -> Driver Revenue (the month's report)."""
from datetime import date

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import EeeTaxiPlatformEarning, User
from app.services.auth import require_permission
from app.services.eee_taxi_challans import Masters
from app.services.eee_taxi_driver_sync import sync_if_stale
from app.services.eee_taxi_earnings import (UBER, EarningIn, apply, driver_list, month_range, month_rows, read_uber_file,
                                            row_response, save_found, taken, uber_days)
from app.services.eee_taxi_mis_query import ist_today
from app.services.eee_taxi_revenue_report import revenue_report, revenue_workbook
from app.services.eee_taxi_salary import XLSX_MEDIA_TYPE

router = APIRouter(prefix="/api/eee-taxi/revenue", tags=["eee-taxi"])
_eee_user = require_permission("eee_taxi")
MAX_UPLOAD_BYTES = 2 * 1024 * 1024


def _masters(db: Session) -> Masters:
    sync_if_stale(db)
    return Masters.build(db)


def _month(month: str) -> tuple[date, date]:
    try:
        return month_range(month)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


def _row(db: Session, earning_id: str) -> EeeTaxiPlatformEarning:
    row = db.get(EeeTaxiPlatformEarning, earning_id)
    if row is None:
        raise HTTPException(404, "That entry is no longer there.")
    return row


def _save(db: Session, row: EeeTaxiPlatformEarning, data: EarningIn, user: User) -> dict:
    masters, already = _masters(db), HTTPException(409, f"This driver already has an entry for {data.day:%d %b %Y}. Change that one.")
    if taken(db, data.platform, data.day, data.driver_id, masters, but_not=row.id or ""):
        raise already
    try:
        apply(row, data, masters, user.email, ist_today())
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    db.add(row)
    try:
        db.commit()
    except IntegrityError as exc:   # the same entry saved twice at once: the table allows one
        db.rollback()
        raise already from exc
    return row_response(row)


@router.get("/earnings")
def list_earnings(month: str = Query(), _: User = Depends(_eee_user), db: Session = Depends(get_db)):
    start, end = _month(month)
    return {"month": month, "rows": [row_response(row) for row in month_rows(db, start, end)], "drivers": driver_list(_masters(db))}


@router.post("/earnings", status_code=201)
def add_earning(data: EarningIn, user: User = Depends(_eee_user), db: Session = Depends(get_db)):
    return _save(db, EeeTaxiPlatformEarning(source="manual", created_by=user.email), data, user)


@router.put("/earnings/{earning_id}")
def change_earning(earning_id: str, data: EarningIn, user: User = Depends(_eee_user), db: Session = Depends(get_db)):
    return _save(db, _row(db, earning_id), data, user)


@router.delete("/earnings/{earning_id}", status_code=204)
def remove_earning(earning_id: str, _: User = Depends(_eee_user), db: Session = Depends(get_db)):
    db.delete(_row(db, earning_id))
    db.commit()


@router.post("/uber/upload")
def upload_uber(file: UploadFile = File(...), day: str = Form(""), dry_run: bool = Form(False),
                user: User = Depends(_eee_user), db: Session = Depends(get_db)):
    """Saves Uber's driver performance file for one day. ``dry_run`` reads it and reports what would happen."""
    name = file.filename or ""
    if not name.lower().endswith((".csv", ".xlsx")):
        raise HTTPException(400, "Upload Uber's driver performance file (.csv or .xlsx).")
    content = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "That file is larger than 2 MB.")
    named = uber_days(name)
    if named and named[1] > 1:
        raise HTTPException(400, f"This file covers {named[1]} days. Download one day at a time from Uber: "
                                 "the file has no dates inside, so several days cannot be told apart.")
    try:
        the_day = date.fromisoformat(day) if day else (named[0] if named else None)
    except ValueError as exc:
        raise HTTPException(400, "The date is not a date.") from exc
    if the_day is None:
        raise HTTPException(400, "The file's name does not say which day it is for. Pick the date.")
    if the_day > ist_today():
        raise HTTPException(400, "That date is still to come.")
    try:
        found = read_uber_file(content, name, the_day)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:   # a file that is not really a .csv or .xlsx
        raise HTTPException(400, "That file could not be read.") from exc
    if not found:
        raise HTTPException(400, "No driver in this file was online.")
    report = save_found(db, found, _masters(db), user.email, "upload")
    db.rollback() if dry_run else db.commit()
    return {**report, "dry_run": dry_run, "day": the_day.isoformat(), "day_from_name": bool(named) and named[0] == the_day,
            "platform": UBER}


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
