"""EEE-Taxi -> Challans: the register of traffic challans on our vehicles. Its own tab, open to EEE-Taxi users."""
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import EeeTaxiChallan, User
from app.services.auth import require_permission
from app.services.eee_taxi_challans import (ChallanIn, Masters, apply, import_challans, lookups, read_workbook, row_response,
                                            same_challan)
from app.services.eee_taxi_driver_sync import sync_if_stale

router = APIRouter(prefix="/api/eee-taxi/challans", tags=["eee-taxi"])
_hr_user = require_permission("eee_taxi")
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_ROWS = 5000


def _masters(db: Session) -> Masters:
    sync_if_stale(db)
    return Masters.build(db)


def _row(db: Session, challan_id: str) -> EeeTaxiChallan:
    row = db.get(EeeTaxiChallan, challan_id)
    if row is None:
        raise HTTPException(404, "That challan is no longer in the register.")
    return row


def _save(db: Session, row: EeeTaxiChallan, data: ChallanIn, masters: Masters, user: User, vehicle_before: str = "") -> dict:
    """Checks a challan against the masters and the register, then saves it."""
    # A vehicle since sold may stay on an old challan; a new or changed vehicle must be in the master.
    if data.vehicle_no not in masters.plates and data.vehicle_no != vehicle_before:
        raise HTTPException(400, f"Vehicle {data.vehicle_no} is not in the vehicle master. Add it under Masters first.")
    if same_challan(db, data.challan_no, data.offence, but_not=row.id or ""):
        raise HTTPException(409, f"Challan {data.challan_no} is already registered for this offence.")
    try:
        apply(row, data, masters, user.email)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    db.add(row)
    db.commit()
    return row_response(row, masters)


@router.get("")
def list_challans(_: User = Depends(_hr_user), db: Session = Depends(get_db)):
    masters = _masters(db)
    rows = db.query(EeeTaxiChallan).order_by(EeeTaxiChallan.offence_at.is_(None), EeeTaxiChallan.offence_at.desc(),
                                             EeeTaxiChallan.created_at.desc()).limit(MAX_ROWS).all()
    return {"rows": [row_response(row, masters) for row in rows], "lookups": lookups(db, masters)}


@router.post("", status_code=201)
def add_challan(data: ChallanIn, user: User = Depends(_hr_user), db: Session = Depends(get_db)):
    return _save(db, EeeTaxiChallan(source="manual", created_by=user.email), data, _masters(db), user)


@router.put("/{challan_id}")
def change_challan(challan_id: str, data: ChallanIn, user: User = Depends(_hr_user), db: Session = Depends(get_db)):
    row = _row(db, challan_id)
    return _save(db, row, data, _masters(db), user, vehicle_before=row.vehicle_no)


@router.delete("/{challan_id}", status_code=204)
def remove_challan(challan_id: str, _: User = Depends(_hr_user), db: Session = Depends(get_db)):
    db.delete(_row(db, challan_id))
    db.commit()


@router.post("/upload")
def upload_challans(file: UploadFile = File(...), dry_run: bool = Form(False), user: User = Depends(_hr_user),
                    db: Session = Depends(get_db)):
    """Adds the challans of an Excel list that are not registered yet. ``dry_run`` reads the file and reports
    what would happen, with the vehicles and drivers the masters do not have, and saves nothing."""
    if not (file.filename or "").lower().endswith(".xlsx"):
        raise HTTPException(400, "Upload the challan list as an Excel file (.xlsx).")
    content = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "That file is larger than 5 MB.")
    try:
        found, refused = read_workbook(content)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if not found and not refused:
        raise HTTPException(400, "No challans were found: the sheet needs the headings Challan No and Vehicle Number.")
    report = import_challans(db, found, _masters(db), user.email)
    db.rollback() if dry_run else db.commit()
    return {**report, "dry_run": dry_run, "refused": len(refused), "refused_rows": refused[:20]}
