"""EEE-Taxi -> Operations -> Cash Collection: cash and online payments a driver hands in, with his expenses."""
import re
from datetime import date, datetime, time, timedelta
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.api.eee_taxi_driver_entries import _drivers
from app.api.uploads import Kept, read_upload
from app.database import get_db
from app.models import EeeTaxiCashCollection, EeeTaxiCashFile, User, UserRole
from app.services import file_store
from app.services.auth import require_permission
from app.services.eee_taxi_cash_collection import (
    EXPENSE, ONLINE, CollectionIn, apply, appsheet_photos, collections_workbook, lookups, row_response,
)
from app.services.eee_taxi_files import THUMB_HEADERS, THUMB_TYPE, proof_bytes, proof_keys, proof_thumb
from app.services.eee_taxi_mis import of_driver
from app.services.eee_taxi_notifications import notify
from app.services.file_store import FileStoreError

router = APIRouter(prefix="/api/eee-taxi/cash-collections", tags=["eee-taxi"])
_eee_user = require_permission("eee_taxi")
MAX_ROWS = 10_000


def _row(db: Session, collection_id: str) -> EeeTaxiCashCollection:
    row = db.get(EeeTaxiCashCollection, collection_id)
    if row is None:
        raise HTTPException(404, "That collection is no longer in the list.")
    return row


def _files(db: Session, ids: list[str]) -> dict[str, list[EeeTaxiCashFile]]:
    found: dict[str, list[EeeTaxiCashFile]] = {}
    for start in range(0, len(ids), 1000):
        for file in db.query(EeeTaxiCashFile).filter(EeeTaxiCashFile.collection_id.in_(ids[start:start + 1000])).order_by(EeeTaxiCashFile.created_at):
            found.setdefault(file.collection_id, []).append(file)
    return found


def _collection(data: str) -> CollectionIn:
    try:
        return CollectionIn.model_validate_json(data)
    except ValidationError as exc:
        message = str(exc.errors()[0].get("msg", "")).removeprefix("Value error, ")
        raise HTTPException(400, message or "The collection could not be read.") from exc


def _months(month: str) -> tuple[datetime, datetime] | None:
    """"2026-12" -> that month; "2026" -> that year; "" -> every row."""
    if not month:
        return None
    if re.fullmatch(r"\d{4}", month):
        return datetime(int(month), 1, 1), datetime(int(month) + 1, 1, 1)
    if re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month):
        year, number = int(month[:4]), int(month[5:])
        return datetime(year, number, 1), datetime(year + number // 12, number % 12 + 1, 1)
    raise HTTPException(400, "Pick the month from the list.")


def _photos(online: UploadFile | None, expense: UploadFile | None) -> dict[str, Kept | None]:
    return {ONLINE: read_upload(online, "The online evidence", "evidence"), EXPENSE: read_upload(expense, "The expense evidence", "evidence")}


def _save(db: Session, row: EeeTaxiCashCollection, data: CollectionIn, uploads: dict, user: User) -> list[str]:
    """Save the collection and the photos sent with it. Returns the storage keys of photos it replaces."""
    kept = {file.kind for file in _files(db, [row.id]).get(row.id, [])} if row.id else set()
    in_appsheet = appsheet_photos(row)
    has = {kind: kind in kept or in_appsheet[kind] or uploads.get(kind) is not None for kind in (ONLINE, EXPENSE)}
    try:
        apply(row, data, _drivers(db), user.email, has, override=user.role == UserRole.ADMIN)   # an admin may change a several-client AppSheet row
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    db.add(row)
    db.flush()   # the photos are kept under the row's id
    stale: list[str] = []
    for kind, upload in uploads.items():
        if upload is None:
            continue
        for old in db.query(EeeTaxiCashFile).filter_by(collection_id=row.id, kind=kind):
            stale.extend(proof_keys(old))
            db.delete(old)
        file = EeeTaxiCashFile(collection_id=row.id, kind=kind)
        db.add(file)
        db.flush()
        upload.store(file, "cash-collections", thumb=True)
    return stale


@router.get("")
def list_collections(month: str = "", date_from: date | None = None, date_to: date | None = None, driver: str = "",
                     _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """The collections of a date range (both days included), or of a month ("2026-12") or year ("2026"), newest
    first. The page asks only when Get data is pressed, so nothing is read from the database until it is.
    ``driver`` (a Truein ID) is one driver's alone: the page opened from that driver's dashboard (eee_taxi_about)."""
    if date_from and date_to and date_to < date_from:
        raise HTTPException(422, "The To date is before the From date.")
    drivers = _drivers(db)
    query = db.query(EeeTaxiCashCollection)
    if driver:
        query = query.filter(of_driver(EeeTaxiCashCollection.driver_id, driver))
    span = _months(month)
    if date_from:
        query = query.filter(EeeTaxiCashCollection.collected_at >= datetime.combine(date_from, time.min))
    if date_to:
        query = query.filter(EeeTaxiCashCollection.collected_at < datetime.combine(date_to, time.min) + timedelta(days=1))
    if span and not (date_from or date_to):
        query = query.filter(EeeTaxiCashCollection.collected_at >= span[0], EeeTaxiCashCollection.collected_at < span[1])
    rows = query.order_by(EeeTaxiCashCollection.collected_at.desc()).limit(MAX_ROWS).all()
    files = _files(db, [row.id for row in rows])
    return {"rows": [row_response(row, files.get(row.id, []), drivers) for row in rows], "lookups": lookups(db, drivers)}


@router.post("", status_code=201)
def add_collection(data: str = Form(...), online_evidence: UploadFile | None = File(None),
                   expense_evidence: UploadFile | None = File(None), user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    row = EeeTaxiCashCollection(source="manual", created_by=user.email)
    _save(db, row, _collection(data), _photos(online_evidence, expense_evidence), user)
    shown = row_response(row, _files(db, [row.id]).get(row.id, []), _drivers(db))
    # The driver's own login is told (app/services/eee_taxi_notifications.py).
    notify(db, row.driver_id, "cash_collection", f"Cash collection of Rs {shown['cash'] + shown['online']:,} recorded",
           f"{shown['client'] or 'Several clients'} on {row.collected_at:%d %b %Y} at {row.branch}: cash Rs {shown['cash']:,}, online Rs {shown['online']:,}", row.id)
    db.commit()
    return shown


@router.put("/{collection_id}")
def change_collection(collection_id: str, data: str = Form(...), online_evidence: UploadFile | None = File(None),
                      expense_evidence: UploadFile | None = File(None), user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    row = _row(db, collection_id)
    stale = _save(db, row, _collection(data), _photos(online_evidence, expense_evidence), user)
    db.commit()
    file_store.delete(stale)
    return row_response(row, _files(db, [row.id]).get(row.id, []), _drivers(db))


@router.delete("/{collection_id}", status_code=204)
def remove_collection(collection_id: str, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    row = _row(db, collection_id)
    files = _files(db, [row.id]).get(row.id, [])
    stale = [key for file in files for key in proof_keys(file)]
    for file in files:
        db.delete(file)
    db.delete(row)
    db.commit()
    file_store.delete(stale)


@router.get("/export")
def export(date_from: date | None = None, date_to: date | None = None, driver: str = "",
           _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """The collections of a date range as Excel (the user, 17 Dec 2026). Both days are included; with no dates
    every collection is sent. ``driver`` as on the list: the file is of what the page shows."""
    if date_from and date_to and date_to < date_from:
        raise HTTPException(422, "The To date is before the From date.")
    query = db.query(EeeTaxiCashCollection)
    if driver:
        query = query.filter(of_driver(EeeTaxiCashCollection.driver_id, driver))
    if date_from:
        query = query.filter(EeeTaxiCashCollection.collected_at >= datetime.combine(date_from, time.min))
    if date_to:
        query = query.filter(EeeTaxiCashCollection.collected_at < datetime.combine(date_to, time.min) + timedelta(days=1))
    rows = query.order_by(EeeTaxiCashCollection.collected_at).limit(MAX_ROWS).all()
    files = _files(db, [row.id for row in rows])
    drivers = _drivers(db)
    shown = [row_response(row, files.get(row.id, []), drivers) for row in rows]
    span = f"{date_from or 'start'}_to_{date_to or 'latest'}"
    return Response(collections_workbook(shown),
                    headers={"Content-Disposition": f'attachment; filename="Cash_Collection_{span}.xlsx"'},
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@router.get("/{collection_id}/files/{file_id}/thumb")
def collection_thumb(collection_id: str, file_id: str, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """The small picture of a photo for the list. A replaced photo is a new file with a new address, so the
    phone keeps this one and does not ask again."""
    file = db.get(EeeTaxiCashFile, file_id)
    if file is None or file.collection_id != collection_id:
        raise HTTPException(404, "That photo is no longer kept.")
    try:
        small = proof_thumb(file)
    except FileStoreError as exc:
        raise HTTPException(503, "The photo could not be read just now. Try again.") from exc
    if small is None:
        raise HTTPException(404, "That file is not a photo.")
    return Response(small, media_type=THUMB_TYPE, headers=THUMB_HEADERS)


@router.get("/{collection_id}/files/{file_id}")
def collection_file(collection_id: str, file_id: str, inline: bool = False, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    file = db.get(EeeTaxiCashFile, file_id)
    if file is None or file.collection_id != collection_id:
        raise HTTPException(404, "That photo is no longer kept.")
    disposition = "inline" if inline else "attachment"
    return Response(proof_bytes(file), media_type=file.proof_type or "application/octet-stream", headers={
        "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(file.proof_name or 'photo', safe='')}",
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})
