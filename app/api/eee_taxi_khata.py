"""The khata book, EEE-Taxi's cash in hand (EEE-Taxi -> Accounts -> Khata book; ``app.services.eee_taxi_khata``)."""
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.eee_taxi_documents import validate_file
from app.database import get_db
from app.models import EeeTaxiKhataEntry, User
from app.services import eee_taxi_khata as khata
from app.services import file_store
from app.services.auth import require_admin, require_permission
from app.services.eee_taxi_driver_entries import drivers_by_id
from app.services.eee_taxi_drivers import get_driver_rows
from app.services.eee_taxi_files import proof_bytes, shrink_image, store_proof
from app.utils.clock import utcnow

router = APIRouter(prefix="/api/eee-taxi/khata", tags=["eee-taxi"])
_eee_user = require_permission("eee_taxi")
MAX_PROOF_BYTES = 5 * 1024 * 1024


def _drivers(db: Session):
    return drivers_by_id(get_driver_rows(db))


def _entry(db: Session, entry_id: str) -> EeeTaxiKhataEntry:
    entry = db.get(EeeTaxiKhataEntry, entry_id)
    if entry is None:
        raise HTTPException(404, "No such khata line.")
    return entry


@router.get("")
def read(month: str = "", branch: str = "", _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    if month and not (len(month) == 7 and month[4] == "-" and month[:4].isdigit() and month[5:].isdigit()):
        raise HTTPException(400, "Give the month as YYYY-MM.")
    return khata.page(db, _drivers(db), month or None, branch)


@router.put("/opening")
def set_opening(body: khata.OpeningIn, user: User = Depends(require_admin), db: Session = Depends(get_db, scope="function")):
    """The cash in hand on the day the khata starts (an admin)."""
    try:
        khata.set_opening(db, body, user.email)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return khata.page(db, _drivers(db))


@router.post("")
def add(body: khata.KhataIn, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    try:
        entry = khata.add(db, body, _drivers(db), user.email)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return khata.entry_response(entry)


@router.put("/{entry_id}")
def update(entry_id: str, body: khata.KhataIn, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    entry = _entry(db, entry_id)
    try:
        khata.update(db, entry, body, _drivers(db), user.email)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return khata.entry_response(entry)


@router.delete("/{entry_id}")
def remove(entry_id: str, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    entry = _entry(db, entry_id)
    try:
        stale = khata.remove(db, entry)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    file_store.delete(stale)
    return {"ok": True}


@router.post("/{entry_id}/proof")
def proof_upload(entry_id: str, proof: UploadFile = File(...), user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """A bill or receipt for the line, a photo or PDF."""
    entry = _entry(db, entry_id)
    if entry.ref_type == khata.OPENING:
        raise HTTPException(400, "The opening balance has no proof.")
    data = proof.file.read(MAX_PROOF_BYTES + 1)
    if not data:
        raise HTTPException(400, "Attach the bill or receipt: a PDF or a photo.")
    if len(data) > MAX_PROOF_BYTES:
        raise HTTPException(413, "The file must be 5 MB or smaller.")
    content_type, suffix = validate_file(data)
    if content_type != "application/pdf":
        data, content_type, suffix = shrink_image(data, content_type, suffix)
    name = "".join(ch for ch in (proof.filename or "").replace("\\", "/").split("/")[-1] if ord(ch) >= 32).strip()
    stem = name.rsplit(".", 1)[0] if "." in name else name
    stale = store_proof(entry, "khata", data, content_type, suffix)
    entry.proof_name, entry.proof_type = (stem or f"khata-{entry.id[:8]}")[:200] + suffix, content_type
    entry.updated_by, entry.updated_at = user.email, utcnow()
    db.commit()
    file_store.delete(stale)
    return khata.entry_response(entry)


@router.get("/{entry_id}/proof")
def proof(entry_id: str, inline: bool = False, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    entry = _entry(db, entry_id)
    if not entry.proof_name:
        raise HTTPException(404, "This line has no bill or receipt attached.")
    disposition = "inline" if inline else "attachment"
    return Response(proof_bytes(entry), media_type=entry.proof_type or "application/octet-stream", headers={
        "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(entry.proof_name, safe='')}",
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})
