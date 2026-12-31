"""EEE-Taxi -> Challans: the register of traffic challans on our vehicles. Its own tab, open to EEE-Taxi users."""
import json
from datetime import date, datetime, timedelta
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.uploads import MAX_BYTES, MAX_MB, need_upload
from app.database import get_db
from app.models import EeeTaxiChallan, User, UserRole
from app.services import file_store
from app.services.auth import require_permission
from app.services.eee_taxi_challans import (ChallanIn, Masters, apply, import_challans, lookups, mark_paid, mark_unpaid,
                                            read_workbook, row_response, same_challan)
from app.services.eee_taxi_cost_centres import normalize_vehicle_no
from app.services.eee_taxi_mis import of_driver
from app.services.eee_taxi_salary_months import locked_months
from app.services.eee_taxi_files import proof_bytes

router = APIRouter(prefix="/api/eee-taxi/challans", tags=["eee-taxi"])
_hr_user = require_permission("eee_taxi")
MAX_ROWS = 5000
MAX_REPLACE_KEYS = 20_000


def _masters(db: Session) -> Masters:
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
def list_challans(date_from: date | None = None, date_to: date | None = None, driver: str = "", cab: str = "",
                  _: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    """The challans whose offence date is in the dates asked for, the last changed first (the page filters, adds up
    and pages them). A challan with no offence date rides along whatever the dates: it is one to fix. With no
    dates, every challan (the page always sends them: the register grows, and a byte read is egress).
    ``driver`` (a Truein ID) or ``cab`` is one's challans alone: the page opened from that card (eee_taxi_about)."""
    if date_from and date_to and date_to < date_from:
        raise HTTPException(400, "The To date is before the From date.")
    masters = _masters(db)
    query = db.query(EeeTaxiChallan)
    if driver:
        query = query.filter(of_driver(EeeTaxiChallan.driver_id, driver))
    if cab:
        query = query.filter(EeeTaxiChallan.vehicle_no == normalize_vehicle_no(cab))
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
def remove_challan(challan_id: str, user: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    """A challan a submitted salary has debited is deleted by an admin alone, as a Debited entry of Driver Debit
    Credit is: the kept sheet still shows the debit, and without the challan nothing stands behind it."""
    row = _row(db, challan_id)
    if row.debited_in and user.role != UserRole.ADMIN:
        raise HTTPException(400, "This challan was debited from a submitted salary: it cannot be deleted. An admin can.")
    stale = [row.proof_key] if row.proof_key else []
    db.delete(row)
    db.commit()
    file_store.delete(stale)


@router.post("/{challan_id}/payment")
def pay_challan(challan_id: str, proof: UploadFile = File(...), note: str = Form(""), user: User = Depends(_hr_user),
                db: Session = Depends(get_db, scope="function")):
    """Marks a challan paid. Needs the proof of payment, a PDF or a photo, which is kept with the challan."""
    row = _row(db, challan_id)
    kept = need_upload(proof, "Attach the proof of payment: a PDF or a photo.", what="The proof of payment", fallback=f"payment-{row.challan_no}")
    stale = kept.store(row, "challans")
    mark_paid(row, kept.name, kept.content_type, " ".join(note.split())[:120], user.email)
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
    content = file.file.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise HTTPException(413, f"That file must be {MAX_MB} MB or smaller.")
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
