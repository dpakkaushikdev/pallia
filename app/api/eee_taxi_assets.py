"""EEE-Taxi -> Operations -> Uniform & Kit: the driver asset inventory (items, opening count, bills, issues)."""
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.api.eee_taxi_driver_entries import _drivers
from app.api.uploads import need_upload, read_upload
from app.database import get_db
from app.models import EeeTaxiAssetDoc, EeeTaxiAssetItem, User
from app.services import eee_taxi_expense_links as links
from app.services import file_store
from app.services.auth import require_admin, require_permission
from app.services.eee_taxi_assets import (BILL, BillIn, IssueIn, ItemIn, OpeningIn, PaidIn, add_bill, add_issue, page, pay_bill,
                                          remove_doc, save_item, seed_items, set_opening, unpay_bill)
from app.services.eee_taxi_expenses import Payment
from app.services.eee_taxi_files import proof_bytes
from app.services.eee_taxi_notifications import notify

router = APIRouter(prefix="/api/eee-taxi/assets", tags=["eee-taxi"])
_eee_user = require_permission("eee_taxi")


def _read(model: type[BaseModel], data: str) -> BaseModel:
    try:
        return model.model_validate_json(data)
    except ValidationError as exc:
        message = str(exc.errors()[0].get("msg", "")).removeprefix("Value error, ")
        raise HTTPException(400, message or "The form could not be read.") from exc


def _doc(db: Session, doc_id: str) -> EeeTaxiAssetDoc:
    doc = db.get(EeeTaxiAssetDoc, doc_id)
    if doc is None:
        raise HTTPException(404, "That entry is no longer in the list.")
    return doc


def _page(db: Session) -> dict:
    seed_items(db)
    db.commit()
    return page(db, _drivers(db))


@router.get("")
def assets(_: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """The items with their stock, the opening count, and every bill and issue (AppSheet's as history)."""
    return _page(db)


@router.post("/items", status_code=201)
def add_item(data: ItemIn, user: User = Depends(require_admin), db: Session = Depends(get_db, scope="function")):
    row = EeeTaxiAssetItem()
    try:
        save_item(db, row, data, user.email)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    db.add(row)
    db.commit()
    return _page(db)


@router.put("/items/{item_id}")
def change_item(item_id: str, data: ItemIn, user: User = Depends(require_admin), db: Session = Depends(get_db, scope="function")):
    row = db.get(EeeTaxiAssetItem, item_id)
    if row is None:
        raise HTTPException(404, "That item is no longer in the master.")
    try:
        save_item(db, row, data, user.email)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return _page(db)


@router.put("/opening")
def opening(data: OpeningIn, user: User = Depends(require_admin), db: Session = Depends(get_db, scope="function")):
    try:
        set_opening(db, data, user.email)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return _page(db)


@router.post("/bills", status_code=201)
def new_bill(data: str = Form(...), bill_copy: UploadFile | None = File(None), pay_proof: UploadFile | None = File(None),
             user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """A purchase bill: stock in. Its photo or PDF is required. Paid, it goes out of the cash in hand and into the
    Expense Book; the proof of the payment is kept when one is sent, and is not required."""
    form = _read(BillIn, data)
    bill = need_upload(bill_copy, "Attach the bill: a photo or PDF of it.", what="The bill", fallback="bill")
    proof = read_upload(pay_proof, "The proof of the payment", "payment") if form.paid else None
    try:
        doc = add_bill(db, form, user.email)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    bill.store(doc, "asset-bills")
    expense = links.linked(db, links.KIT, doc.id)
    if proof is not None and expense is not None:
        proof.store(Payment(expense), "expenses")
    db.commit()
    return _page(db)


@router.post("/docs/{doc_id}/paid")
def bill_paid(doc_id: str, data: str = Form(...), pay_proof: UploadFile | None = File(None), user: User = Depends(_eee_user),
              db: Session = Depends(get_db, scope="function")):
    """A bill marked paid, or its day and proof corrected: out of the cash in hand on that day."""
    doc, form = _doc(db, doc_id), _read(PaidIn, data)
    proof = read_upload(pay_proof, "The proof of the payment", "payment")
    try:
        expense = pay_bill(db, doc, form.paid_on, user.email)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    stale = proof.store(Payment(expense), "expenses") if proof is not None else []
    db.commit()
    file_store.delete(stale)
    return _page(db)


@router.post("/docs/{doc_id}/unpaid")
def bill_unpaid(doc_id: str, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """Marked paid by mistake: the cash in hand has it back and the Expense Book loses the line."""
    try:
        stale = unpay_bill(db, _doc(db, doc_id))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    file_store.delete(stale)
    return _page(db)


@router.post("/issues", status_code=201)
def new_issue(data: str = Form(...), user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """Kit given to a driver: stock out at the average cost, never more than the stock."""
    form = _read(IssueIn, data)
    try:
        doc = add_issue(db, form, _drivers(db), user.email)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    # The driver's own login is told (app/services/eee_taxi_notifications.py).
    pieces = sum(line.quantity for line in form.lines)
    notify(db, doc.driver_id, "asset", f"Uniform and kit issued: {pieces} piece{'s' if pieces != 1 else ''}",
           f"On {doc.doc_date:%d %b %Y}" + (f". {doc.remarks}" if doc.remarks else ""), doc.id)
    db.commit()
    return _page(db)


@router.delete("/docs/{doc_id}")
def remove(doc_id: str, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    doc = _doc(db, doc_id)
    stale = [doc.proof_key] if doc.proof_key else []
    try:
        stale += remove_doc(db, doc)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    file_store.delete(stale)
    return _page(db)


@router.get("/docs/{doc_id}/bill")
def bill_copy(doc_id: str, inline: bool = False, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    doc = _doc(db, doc_id)
    if doc.kind != BILL or not (doc.proof_key or doc.proof_name):
        raise HTTPException(404, "This bill's copy is not kept here.")
    disposition = "inline" if inline else "attachment"
    return Response(proof_bytes(doc), media_type=doc.proof_type or "application/octet-stream", headers={
        "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(doc.proof_name or 'bill', safe='')}",
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.get("/docs/{doc_id}/payment")
def bill_payment(doc_id: str, inline: bool = False, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """The proof of a bill's payment, when one was attached."""
    expense = links.linked(db, links.KIT, _doc(db, doc_id).id)
    if expense is None or not expense.pay_proof_name:
        raise HTTPException(404, "No proof of payment is kept with this bill.")
    proof = Payment(expense)
    disposition = "inline" if inline else "attachment"
    return Response(proof_bytes(proof), media_type=proof.proof_type or "application/octet-stream", headers={
        "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(proof.proof_name or 'payment', safe='')}",
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})
