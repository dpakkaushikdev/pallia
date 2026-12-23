"""The hub gate, IN/OUT (EEE-Taxi -> Operations -> IN/OUT; ``app.services.eee_taxi_gate``).

The guard's account has See and Add on the page: taking a cab out, bringing it in and its photos are all Add.
A correction of a reading is Edit; removing an entry Delete (app/services/eee_rights.py).
"""
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.eee_taxi_documents import validate_file
from app.database import get_db
from app.models import EeeTaxiGateEntry, EeeTaxiGateFile, User
from app.services import eee_taxi_gate as gate
from app.services import file_store
from app.services.auth import require_permission
from app.services.eee_taxi_files import THUMB_HEADERS, THUMB_TYPE, proof_bytes, proof_keys, proof_thumb, shrink_image, store_proof
from app.services.eee_taxi_hiring import photo_ids
from app.services.eee_taxi_vehicles import set_availability
from app.services.file_store import FileStoreError

router = APIRouter(prefix="/api/eee-taxi/gate", tags=["eee-taxi"])
_eee_user = require_permission("eee_taxi")
MAX_PHOTO_BYTES = 4 * 1024 * 1024   # Vercel refuses a request over about 4.5 MB; the page shrinks photos first


def _entry(db: Session, entry_id: str) -> EeeTaxiGateEntry:
    entry = db.get(EeeTaxiGateEntry, entry_id)
    if entry is None:
        raise HTTPException(404, "No such gate entry.")
    return entry


def _one(db: Session, entry: EeeTaxiGateEntry) -> dict:
    return gate.entry_response(entry, gate.photos_of(db, [entry.id]).get(entry.id, []), photo_ids(db))


@router.get("")
def read(days: int = gate.DAYS, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    return gate.page(db, max(1, min(days, 31)))


@router.get("/lookups")
def lookups(_: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    return gate.lookups(db)


@router.post("", status_code=201)
def take_out(body: gate.GateOut, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    try:
        entry = gate.take_out(db, body, user.email)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return _one(db, entry)


@router.post("/{entry_id}/in")
def bring_in(entry_id: str, body: gate.GateIn, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    entry = _entry(db, entry_id)
    try:
        gate.bring_in(db, entry, body, user.email)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return _one(db, entry)


@router.put("/{entry_id}")
def correct(entry_id: str, body: gate.GateFix, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    entry = _entry(db, entry_id)
    try:
        gate.correct(db, entry, body, user.email)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return _one(db, entry)


@router.delete("/{entry_id}", status_code=204)
def remove(entry_id: str, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    entry = _entry(db, entry_id)
    stale = [key for photo in gate.photos_of(db, [entry.id]).get(entry.id, []) for key in proof_keys(photo)]
    if entry.status == gate.OUT:   # the cab never came in through the gate: it is at the hub again
        set_availability(db, entry.vehicle_no, True, "gate entry removed", commit=False)
    db.delete(entry)
    db.commit()
    file_store.delete(stale)
    return Response(status_code=204)


@router.post("/{entry_id}/photos/{phase}/{kind}")
async def add_photo(entry_id: str, phase: str, kind: str, file: UploadFile = File(...),
                    _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """One photo of the way out or in; the same side again replaces the earlier one."""
    entry = _entry(db, entry_id)
    if phase not in gate.PHASES or kind not in {key for key, _ in gate.PHOTOS[phase]}:
        raise HTTPException(400, "That is not one of the gate's photos.")
    if phase == gate.IN and entry.status != gate.IN:
        raise HTTPException(400, "Bring the cab in first, then add the photos of the way in.")
    data = await file.read()
    if not data:
        raise HTTPException(400, "The photo is empty.")
    if len(data) > MAX_PHOTO_BYTES:
        raise HTTPException(413, "The photo is over 4 MB.")
    content_type, suffix = validate_file(data)
    if not content_type.startswith("image/"):
        raise HTTPException(400, "A gate photo is a picture, not a PDF.")
    data, content_type, suffix = shrink_image(data, content_type, suffix)
    stale: list[str] = []
    for old in db.query(EeeTaxiGateFile).filter(EeeTaxiGateFile.entry_id == entry.id, EeeTaxiGateFile.phase == phase,
                                                EeeTaxiGateFile.kind == kind).all():
        stale.extend(proof_keys(old))
        db.delete(old)
    photo = EeeTaxiGateFile(entry_id=entry.id, phase=phase, kind=kind, proof_name=(file.filename or f"{kind}{suffix}")[:240],
                            proof_type=content_type)
    db.add(photo)
    db.flush()
    store_proof(photo, "gate", data, content_type, suffix, thumb=True)
    db.commit()
    file_store.delete(stale)
    return _one(db, entry)


def _photo(db: Session, entry_id: str, file_id: str) -> EeeTaxiGateFile:
    photo = db.get(EeeTaxiGateFile, file_id)
    if photo is None or photo.entry_id != entry_id:
        raise HTTPException(404, "That photo is no longer kept.")
    return photo


@router.get("/{entry_id}/photos/{file_id}/thumb")
def photo_thumb(entry_id: str, file_id: str, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """The small picture for the list; a replaced photo has a new address, so the phone keeps this one."""
    photo = _photo(db, entry_id, file_id)
    try:
        small = proof_thumb(photo)
    except FileStoreError as exc:
        raise HTTPException(503, "The photo could not be read just now. Try again.") from exc
    if small is None:
        raise HTTPException(404, "That file is not a photo.")
    return Response(small, media_type=THUMB_TYPE, headers=THUMB_HEADERS)


@router.get("/{entry_id}/photos/{file_id}")
def photo_file(entry_id: str, file_id: str, inline: bool = False, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    photo = _photo(db, entry_id, file_id)
    disposition = "inline" if inline else "attachment"
    return Response(proof_bytes(photo), media_type=photo.proof_type or "application/octet-stream", headers={
        "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(photo.proof_name or 'photo', safe='')}",
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})
