"""The khata book, EEE-Taxi's cash in hand (EEE-Taxi -> Accounts -> Khata book; ``app.services.eee_taxi_khata``)."""
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.uploads import need_upload
from app.database import get_db
from app.models import EeeTaxiKhataEntry, User
from app.services import eee_taxi_khata as khata
from app.services import file_store
from app.services.auth import require_admin, require_permission
from app.services.eee_taxi_driver_entries import drivers_by_id
from app.services.eee_taxi_drivers import get_driver_rows
from app.services.eee_taxi_files import proof_bytes
from app.utils.clock import utcnow

router = APIRouter(prefix="/api/eee-taxi/khata", tags=["eee-taxi"])
_eee_user = require_permission("eee_taxi")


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
    kept = need_upload(proof, "Attach the bill or receipt: a PDF or a photo.", what="The bill", fallback=f"khata-{entry.id[:8]}")
    stale = kept.store(entry, "khata")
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
