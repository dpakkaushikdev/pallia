"""EEE-Taxi -> Challans: the register of traffic challans on our vehicles. Its own tab, open to EEE-Taxi users."""
import json
from datetime import date, datetime, timedelta
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.eee_taxi_documents import validate_file
from app.database import get_db
from app.models import EeeTaxiChallan, User
from app.services import file_store
from app.services.auth import require_permission
from app.services.eee_taxi_challans import (ChallanIn, Masters, apply, import_challans, lookups, mark_paid, mark_unpaid,
                                            read_workbook, row_response, same_challan)
from app.services.eee_taxi_driver_sync import sync_if_stale
from app.services.eee_taxi_salary_months import locked_months
from app.services.eee_taxi_files import proof_bytes, shrink_image, store_proof

router = APIRouter(prefix="/api/eee-taxi/challans", tags=["eee-taxi"])
_hr_user = require_permission("eee_taxi")
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_PROOF_BYTES = 5 * 1024 * 1024
MAX_ROWS = 5000
MAX_REPLACE_KEYS = 20_000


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
        apply(row, data, masters, user.email, locked_months=locked_months(db))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    db.add(row)
    db.commit()
    return row_response(row, masters)


@router.get("")
def list_challans(date_from: date | None = None, date_to: date | None = None, _: User = Depends(_hr_user),
                  db: Session = Depends(get_db, scope="function")):
    """The challans whose offence date is in the dates asked for, the last changed first (the page filters, adds up
    and pages them). A challan with no offence date rides along whatever the dates: it is one to fix. With no
    dates, every challan (the page always sends them: the register grows, and a byte read is egress)."""
    if date_from and date_to and date_to < date_from:
        raise HTTPException(400, "The To date is before the From date.")
    masters = _masters(db)
    query = db.query(EeeTaxiChallan)
    if date_from:
        query = query.filter(or_(EeeTaxiChallan.offence_at.is_(None), EeeTaxiChallan.offence_at >= datetime.combine(date_from, datetime.min.time())))
    if date_to:
        query = query.filter(or_(EeeTaxiChallan.offence_at.is_(None), EeeTaxiChallan.offence_at < datetime.combine(date_to + timedelta(days=1), datetime.min.time())))
    rows = query.order_by(EeeTaxiChallan.updated_at.desc(), EeeTaxiChallan.created_at.desc()).limit(MAX_ROWS).all()
    return {"rows": [row_response(row, masters) for row in rows], "lookups": lookups(db, masters)}


@router.post("", status_code=201)
def add_challan(data: ChallanIn, user: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    return _save(db, EeeTaxiChallan(source="manual", created_by=user.email, paid=False), data, _masters(db), user)


@router.put("/{challan_id}")
def change_challan(challan_id: str, data: ChallanIn, user: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    row = _row(db, challan_id)
    return _save(db, row, data, _masters(db), user, vehicle_before=row.vehicle_no)


@router.delete("/{challan_id}", status_code=204)
def remove_challan(challan_id: str, _: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    row = _row(db, challan_id)
    stale = [row.proof_key] if row.proof_key else []
    db.delete(row)
    db.commit()
    file_store.delete(stale)


@router.post("/{challan_id}/payment")
def pay_challan(challan_id: str, proof: UploadFile = File(...), note: str = Form(""), user: User = Depends(_hr_user),
                db: Session = Depends(get_db, scope="function")):
    """Marks a challan paid. Needs the proof of payment, a PDF or a photo, which is kept with the challan."""
    row = _row(db, challan_id)
    data = proof.file.read(MAX_PROOF_BYTES + 1)
    if not data:
        raise HTTPException(400, "Attach the proof of payment: a PDF or a photo.")
    if len(data) > MAX_PROOF_BYTES:
        raise HTTPException(413, "The proof of payment must be 5 MB or smaller.")
    content_type, suffix = validate_file(data)
    if content_type != "application/pdf":
        data, content_type, suffix = shrink_image(data, content_type, suffix)
    name = "".join(ch for ch in (proof.filename or "").replace("\\", "/").split("/")[-1] if ord(ch) >= 32).strip()
    stem = name.rsplit(".", 1)[0] if "." in name else name
    stale = store_proof(row, "challans", data, content_type, suffix)
    mark_paid(row, ((stem or f"payment-{row.challan_no}")[:200] + suffix), content_type, " ".join(note.split())[:120], user.email)
    db.commit()
    file_store.delete(stale)
    return row_response(row, _masters(db))


@router.delete("/{challan_id}/payment")
def unpay_challan(challan_id: str, user: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    """Not paid after all: the proof of payment is removed with it."""
    row = _row(db, challan_id)
    stale = mark_unpaid(row, user.email)
    db.commit()
    file_store.delete([stale] if stale else [])
    return row_response(row, _masters(db))


@router.get("/{challan_id}/proof")
def challan_proof(challan_id: str, inline: bool = False, _: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    row = _row(db, challan_id)
    if not row.proof_name:
        raise HTTPException(404, "This challan has no proof of payment.")
    disposition = "inline" if inline else "attachment"
    return Response(proof_bytes(row), media_type=row.proof_type or "application/octet-stream", headers={
        "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(row.proof_name, safe='')}",
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


def _replace_keys(text: str) -> set[str]:
    if not text.strip():
        return set()
    try:
        keys = json.loads(text)
    except ValueError as exc:
        raise HTTPException(400, "The challans to replace could not be read.") from exc
    if not isinstance(keys, list) or len(keys) > MAX_REPLACE_KEYS or not all(isinstance(key, str) for key in keys):
        raise HTTPException(400, "The challans to replace could not be read.")
    return set(keys)


@router.post("/upload")
def upload_challans(file: UploadFile = File(...), dry_run: bool = Form(False), replace: str = Form(""),
                    user: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    """Adds the challans of an Excel list that are not registered yet. ``dry_run`` reads the file and reports
    what would happen, listing the challans already in the register, and saves nothing. Of those, the ones named
    in ``replace`` (a JSON list of their keys) are overwritten from the file; the rest are left out. Paid is
    never set by an upload."""
    if not (file.filename or "").lower().endswith(".xlsx"):
        raise HTTPException(400, "Upload the challan list as an Excel file (.xlsx).")
    content = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "That file is larger than 5 MB.")
    keys = _replace_keys(replace)
    try:
        found, refused = read_workbook(content)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if not found and not refused:
        raise HTTPException(400, "No challans were found: the sheet needs the headings Challan No and Vehicle Number.")
    report = import_challans(db, found, _masters(db), user.email, keys)
    db.rollback() if dry_run else db.commit()
    return {**report, "dry_run": dry_run, "refused": len(refused), "refused_rows": refused[:20]}
