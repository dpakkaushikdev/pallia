"""EEE-Taxi -> Maintenance -> Spares: the workshop's own stock (``app.services.eee_taxi_spares``). Reading is
See on the page, a bill or an issue is Add, the item master is Edit, the opening count is an admin's, and
removing a bill or an issue is Delete (app/services/eee_rights.py)."""
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.api.eee_taxi_driver_entries import _evidence
from app.database import get_db
from app.models import EeeTaxiSpareDoc, EeeTaxiSpareItem, User
from app.services import eee_taxi_spares as spares
from app.services import file_store
from app.services.auth import require_admin, require_permission
from app.services.eee_taxi_files import proof_bytes, store_proof

router = APIRouter(prefix="/api/eee-taxi/spares", tags=["eee-taxi"])
_eee_user = require_permission("eee_taxi")


def _read(model: type[BaseModel], data: str) -> BaseModel:
    try:
        return model.model_validate_json(data)
    except ValidationError as exc:
        message = str(exc.errors()[0].get("msg", "")).removeprefix("Value error, ")
        raise HTTPException(400, message or "The form could not be read.") from exc


def _doc(db: Session, doc_id: str) -> EeeTaxiSpareDoc:
    doc = db.get(EeeTaxiSpareDoc, doc_id)
    if doc is None:
        raise HTTPException(404, "That entry is no longer in the list.")
    return doc


def _page(db: Session) -> dict:
    if spares.seed_items(db):
        db.commit()
    return spares.page(db)


@router.get("")
def read(_: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """The parts with their stock, the opening count, and every bill and issue."""
    return _page(db)


@router.get("/items/{item_id}/movements")
def movements(item_id: str, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    if db.get(EeeTaxiSpareItem, item_id) is None:
        raise HTTPException(404, "That item is no longer in the master.")
    return {"movements": spares.movements(db, item_id)}


@router.post("/items", status_code=201)
def add_item(data: spares.ItemIn, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    row = EeeTaxiSpareItem()
    db.add(row)
    try:
        spares.save_item(db, row, data, user.email)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return _page(db)


@router.put("/items/{item_id}")
def change_item(item_id: str, data: spares.ItemIn, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    row = db.get(EeeTaxiSpareItem, item_id)
    if row is None:
        raise HTTPException(404, "That item is no longer in the master.")
    try:
        spares.save_item(db, row, data, user.email)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return _page(db)


@router.delete("/items/{item_id}")
def drop_item(item_id: str, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    row = db.get(EeeTaxiSpareItem, item_id)
    if row is None:
        raise HTTPException(404, "That item is no longer in the master.")
    try:
        spares.remove_item(db, row)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return _page(db)


@router.put("/opening")
def opening(data: spares.OpeningIn, user: User = Depends(require_admin), db: Session = Depends(get_db, scope="function")):
    """The physical count the stock starts from: an admin's, as the kit's is."""
    try:
        spares.set_opening(db, data, user.email)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return _page(db)


@router.post("/bills", status_code=201)
def new_bill(data: str = Form(...), bill_copy: UploadFile | None = File(None), user: User = Depends(_eee_user),
             db: Session = Depends(get_db, scope="function")):
    """A purchase bill: stock in. Its photo or PDF is required, as on the kit's bills."""
    form = _read(spares.BillIn, data)
    upload = _evidence(bill_copy)
    if upload is None:
        raise HTTPException(400, "Attach the bill: a photo or PDF of it.")
    try:
        doc = spares.add_bill(db, form, user.email)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    content, content_type, suffix, name = upload
    store_proof(doc, "spare-bills", content, content_type, suffix)
    doc.proof_name, doc.proof_type = name, content_type
    db.commit()
    return _page(db)


@router.post("/issues", status_code=201)
def new_issue(data: str = Form(...), user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """Parts put on a job card: stock out at the average cost, never more than the stock."""
    form = _read(spares.IssueIn, data)
    try:
        spares.add_issue(db, form, user.email)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return _page(db)


@router.delete("/docs/{doc_id}")
def remove(doc_id: str, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    doc = _doc(db, doc_id)
    stale = [doc.proof_key] if doc.proof_key else []
    try:
        spares.remove_doc(db, doc)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    file_store.delete(stale)
    return _page(db)


@router.get("/docs/{doc_id}/bill")
def bill_copy(doc_id: str, inline: bool = False, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    doc = _doc(db, doc_id)
    if doc.kind != spares.BILL or not (doc.proof_key or doc.proof_name):
        raise HTTPException(404, "This bill's copy is not kept here.")
    disposition = "inline" if inline else "attachment"
    return Response(proof_bytes(doc), media_type=doc.proof_type or "application/octet-stream", headers={
        "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(doc.proof_name or 'bill', safe='')}",
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})
