"""EEE-Taxi -> HR -> Driver Hiring: a driver's supporting documents and the details Truein does not hold."""
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from loguru import logger
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.uploads import need_upload
from app.database import get_db
from app.models import EeeTaxiDriverDoc, EeeTaxiDriverFile, User
from app.services import file_store
from app.services.auth import require_permission
from app.services.eee_taxi_drivers import change_driver_rows, get_driver_rows
from app.services.eee_taxi_files import THUMB_TYPE, proof_bytes, proof_keys, proof_thumb
from app.services.eee_taxi_hiring import (DOC_KEYS, DOC_NAMES, MAX_ADDITIONAL, SEVERAL, FileIn, details_of, doc_response,
                                          from_truein, missing, overview, own_changes, save_details)
from app.services.master_rows import Change, Refused
from app.services.eee_taxi_mis import id_key
from app.services.file_store import FileStoreError

router = APIRouter(prefix="/api/eee-taxi/hr/hiring", tags=["eee-taxi"])
_hr_user = require_permission("eee_hr")
FOLDER = "driver-docs"
# Identity documents: a browser keeps neither the document nor its small picture after the page is closed.
PRIVATE = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}


def _driver(db: Session, truein_id: str):
    """The driver of the master a file belongs to: a file is kept only for a driver Truein has given us."""
    key = id_key(truein_id)
    found = next((driver for driver in get_driver_rows(db) if key and id_key(driver.truein_id) == key), None)
    if found is None:
        raise HTTPException(404, "That driver is not in the driver master. A driver is added in Truein first.")
    return found


def _doc(db: Session, doc_id: str) -> EeeTaxiDriverDoc:
    doc = db.get(EeeTaxiDriverDoc, doc_id)
    if doc is None:
        raise HTTPException(404, "That document is no longer kept.")
    return doc


def _file(db: Session, driver) -> dict:
    key = id_key(driver.truein_id)
    docs = db.query(EeeTaxiDriverDoc).filter_by(driver_key=key).order_by(EeeTaxiDriverDoc.created_at).all()
    typed = db.get(EeeTaxiDriverFile, key)
    kept = details_of(typed)
    return {"driver": driver.model_dump(), "details": details_of(typed, driver), "docs": [doc_response(doc) for doc in docs],
            # the boxes that show Truein's own government ID because the file has none yet: Save keeps them here
            "from_truein": [key for key in from_truein(driver) if not kept[key]],
            "missing": missing({doc.kind for doc in docs}),
            "updated_by": typed.updated_by if typed else "", "updated_at": typed.updated_at.isoformat() if typed else ""}


@router.get("")
def list_files(_: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    """Every driver of the master with the documents his file has and the required ones it lacks."""
    return overview(db, get_driver_rows(db))


@router.get("/driver")
def driver_file(driver: str, _: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    """One driver's file: Truein's record, the typed details and the documents."""
    return _file(db, _driver(db, driver))


@router.put("/details")
def put_details(data: FileIn, driver: str, user: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    """The typed details, and the licence and emergency contact on the driver's own row: those five are ours, not
    Truein's, and only the boxes the form changed are written there."""
    found = _driver(db, driver)
    try:
        ours = own_changes(found, data)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    save_details(db, found.truein_id, data, user.email)
    if ours:
        try:
            change_driver_rows(db, [Change(found.driver_id, found.model_copy(update=ours), found)], user.email)
        except Refused as exc:
            db.rollback()
            raise HTTPException(409, str(exc)) from exc
    db.commit()
    logger.info("Driver hiring: details of {} saved by {} ({} of the driver's row)", id_key(found.truein_id), user.email, len(ours))
    return _file(db, _driver(db, driver))


@router.post("/docs", status_code=201)
def add_doc(driver: str = Form(...), kind: str = Form(...), file: UploadFile = File(...),
            user: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    """Adds a document to a driver's file. One a kind: a kind already there is changed, not added again."""
    found = _driver(db, driver)
    if kind not in DOC_KEYS:
        raise HTTPException(400, "That kind of document is not known.")
    key = id_key(found.truein_id)
    there = db.query(EeeTaxiDriverDoc).filter_by(driver_key=key, kind=kind).count()
    if kind != SEVERAL and there:
        raise HTTPException(409, f"{DOC_NAMES[kind]} is already on this driver's file. Use Change to put another in its place.")
    if there >= MAX_ADDITIONAL:
        raise HTTPException(400, f"A file holds at most {MAX_ADDITIONAL} additional documents.")
    kept = need_upload(file, "Choose a photo or a PDF.", what="The document")
    doc = EeeTaxiDriverDoc(driver_key=key, kind=kind, created_by=user.email[:120])
    db.add(doc)
    try:
        db.flush()   # the file is kept under the document's id
    except IntegrityError as exc:   # two people added the same document at the same moment
        db.rollback()
        raise HTTPException(409, f"{DOC_NAMES[kind]} was just added to this driver's file. Open the file again.") from exc
    kept.store(doc, FOLDER, thumb=True)
    db.commit()
    logger.info("Driver hiring: {} added to {} by {}", kind, key, user.email)
    return _file(db, found)


@router.put("/docs/{doc_id}")
def change_doc(doc_id: str, file: UploadFile = File(...), user: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    """Puts another photo or PDF in a document's place."""
    old = _doc(db, doc_id)
    kept = need_upload(file, "Choose a photo or a PDF.", what="The document")
    doc = EeeTaxiDriverDoc(driver_key=old.driver_key, kind=old.kind, created_by=user.email[:120])
    stale = proof_keys(old)
    db.delete(old)
    db.flush()    # the old one goes first: a file holds one document a kind
    db.add(doc)   # a new id, so a small picture kept of the old one is never shown for the new
    db.flush()
    kept.store(doc, FOLDER, thumb=True)
    db.commit()
    file_store.delete(stale)
    logger.info("Driver hiring: {} of {} changed by {}", doc.kind, doc.driver_key, user.email)
    return doc_response(doc)


@router.delete("/docs/{doc_id}", status_code=204)
def remove_doc(doc_id: str, user: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    doc = _doc(db, doc_id)
    stale, kind, key = proof_keys(doc), doc.kind, doc.driver_key
    db.delete(doc)
    db.commit()
    file_store.delete(stale)
    logger.info("Driver hiring: {} of {} removed by {}", kind, key, user.email)


@router.get("/docs/{doc_id}/thumb")
def doc_thumb(doc_id: str, _: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    """The small picture of a document. Unlike a cash collection's, it is not kept by the browser: it shows an
    Aadhaar, a PAN or a bank proof, and a file opens one driver at a time, so it costs little to fetch again."""
    doc = _doc(db, doc_id)
    try:
        small = proof_thumb(doc)
    except FileStoreError as exc:
        raise HTTPException(503, "The document could not be read just now. Try again.") from exc
    if small is None:
        raise HTTPException(404, "That document is not a photo.")
    return Response(small, media_type=THUMB_TYPE, headers=PRIVATE)


@router.get("/docs/{doc_id}")
def doc_file(doc_id: str, inline: bool = False, user: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    doc = _doc(db, doc_id)
    logger.info("Driver hiring: {} of {} opened by {}", doc.kind, doc.driver_key, user.email)
    try:
        content = proof_bytes(doc)
    except FileStoreError as exc:
        raise HTTPException(503, "The document could not be read just now. Try again.") from exc
    disposition = "inline" if inline else "attachment"
    return Response(content, media_type=doc.proof_type or "application/octet-stream", headers={
        "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(doc.proof_name or 'document', safe='')}",
        **PRIVATE})
