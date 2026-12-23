"""Attendance in this app (``app.services.eee_taxi_app_attendance``): the attendance master -- branches with
their spots, and the shifts -- and HR's side-by-side of our punches with Truein's. The driver's own punch is
on his ``/me`` routes (``eee_taxi_driver_portal``).

Rights (app/services/eee_rights.py): the master is See / Edit on Masters, Attendance master; the punches of
a month and a selfie are See on HR, Attendance.
"""
import calendar
import re
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import EeeTaxiAppPunch, User
from app.services import eee_taxi_app_attendance as att
from app.services.auth import get_current_active_user, require_permission
from app.services.eee_taxi_driver_entries import drivers_by_id
from app.services.eee_taxi_drivers import get_driver_rows
from app.services.eee_taxi_mis import id_key
from app.services.eee_taxi_files import THUMB_HEADERS, THUMB_TYPE, proof_bytes, proof_thumb
from app.services.eee_taxi_mis_query import ist_today
from app.services.file_store import FileStoreError

router = APIRouter(prefix="/api/eee-taxi", tags=["eee-taxi"])
_eee_user = require_permission("eee_taxi")
NO_STORE = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}


class BranchesIn(BaseModel):
    branches: list[dict] = Field(max_length=50)


class ShiftsIn(BaseModel):
    shifts: list[dict] = Field(max_length=100)


def _master(db: Session) -> dict:
    return {"branches": [att.branch_response(one) for one in att.branches(db)],
            "shifts": [att.shift_response(one) for one in att.shifts(db)],
            "spots_a_branch": att.SPOTS_A_BRANCH, "radius": {"default": att.RADIUS_DEFAULT, "min": att.RADIUS_MIN, "max": att.RADIUS_MAX}}


@router.get("/attendance-master")
def master(_: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """The branches with their locations and the shifts. The shifts are seeded from the driver master the
    first time, so the roster starts with what Truein holds."""
    if att.seed_shifts(db, get_driver_rows(db)):
        db.commit()
    return _master(db)


@router.put("/attendance-master/branches")
def save_branches(body: BranchesIn, user: User = Depends(get_current_active_user), db: Session = Depends(get_db, scope="function")):
    try:
        att.save_branches(db, body.branches, user.email)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from exc
    db.commit()
    return _master(db)


@router.put("/attendance-master/shifts")
def save_shifts(body: ShiftsIn, user: User = Depends(get_current_active_user), db: Session = Depends(get_db, scope="function")):
    try:
        att.save_shifts(db, body.shifts, user.email)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from exc
    db.commit()
    return _master(db)


# ---- HR: our punches of a month, to read beside Truein's register ----

def _month(month: str) -> tuple[date, date]:
    found = re.fullmatch(r"(\d{4})-(\d{2})", (month or "").strip())
    if not found or not 1 <= int(found.group(2)) <= 12 or int(found.group(1)) < 2000:
        raise HTTPException(400, "Pick a month.")
    start = date(int(found.group(1)), int(found.group(2)), 1)
    if start > ist_today():
        raise HTTPException(400, "That month has not begun.")
    return start, min(start.replace(day=calendar.monthrange(start.year, start.month)[1]), ist_today())


@router.get("/hr/app-punches")
def app_punches(month: str = Query(default=""), _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    start, end = _month(month)
    return att.month_rows(db, start, end)


def _punch(db: Session, punch_id: str) -> EeeTaxiAppPunch:
    row = db.get(EeeTaxiAppPunch, punch_id)
    if row is None or not (row.proof_key or row.proof_name):
        raise HTTPException(404, "No selfie with that punch.")
    return row


# ---- HR's hand on a punch: correct, add, remove -- each with a reason, the original kept ----

class CorrectIn(BaseModel):
    time: str = Field(max_length=5)
    reason: str = Field(max_length=200)


class AddIn(BaseModel):
    driver_id: str = Field(max_length=40)
    day: date
    kind: str = Field(max_length=3)
    time: str = Field(max_length=5)
    reason: str = Field(max_length=200)


class RemoveIn(BaseModel):
    reason: str = Field(max_length=200)


def _row(db: Session, punch_id: str) -> EeeTaxiAppPunch:
    row = db.get(EeeTaxiAppPunch, punch_id)
    if row is None:
        raise HTTPException(404, "No such punch.")
    return row


@router.put("/hr/app-punches/{punch_id}")
def correct_punch(punch_id: str, body: CorrectIn, user: User = Depends(get_current_active_user), db: Session = Depends(get_db, scope="function")):
    row = _row(db, punch_id)
    try:
        att.correct(db, row, body.time, body.reason, user.email)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from exc
    db.commit()
    return {"punch": att.punch_response(row)}


@router.post("/hr/app-punches")
def add_punch(body: AddIn, user: User = Depends(get_current_active_user), db: Session = Depends(get_db, scope="function")):
    driver = drivers_by_id(get_driver_rows(db)).get(id_key(body.driver_id))
    if driver is None:
        raise HTTPException(404, "That driver is not in the driver master.")
    if body.day > ist_today():
        raise HTTPException(422, "That day has not come.")
    try:
        row = att.add_by_hr(db, driver, body.day, body.kind.strip().lower(), body.time, body.reason, user.email)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from exc
    db.commit()
    return {"punch": att.punch_response(row)}


@router.post("/hr/app-punches/{punch_id}/remove")
def remove_punch(punch_id: str, body: RemoveIn, user: User = Depends(get_current_active_user), db: Session = Depends(get_db, scope="function")):
    row = _row(db, punch_id)
    try:
        att.remove(db, row, body.reason, user.email)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from exc
    db.commit()
    return {"punch": att.punch_response(row)}


@router.get("/hr/app-punches/{punch_id}/thumb")
def punch_thumb(punch_id: str, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    row = _punch(db, punch_id)
    try:
        small = proof_thumb(row)
    except FileStoreError as exc:
        raise HTTPException(502, str(exc)) from exc
    if not small:
        raise HTTPException(404, "No small picture.")
    return Response(small, media_type=THUMB_TYPE, headers=THUMB_HEADERS)


@router.get("/hr/app-punches/{punch_id}/selfie")
def punch_selfie(punch_id: str, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    row = _punch(db, punch_id)
    try:
        data = proof_bytes(row)
    except FileStoreError as exc:
        raise HTTPException(502, str(exc)) from exc
    return Response(data, media_type=row.proof_type or "application/octet-stream", headers=NO_STORE)
