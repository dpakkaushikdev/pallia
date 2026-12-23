"""Branch expenses, cleared by the accounts side (EEE-Taxi -> Accounts -> Branch expenses;
``app.services.eee_taxi_expenses``). Entering one is Add on the page; approving or rejecting is Edit on the Khata
book (app/services/eee_rights.py); the expense types list is an admin's."""
import json
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.orm import Session

from app.api.eee_taxi_documents import validate_file
from app.database import get_db
from app.models import EeeTaxiBranchExpense, User
from app.services import eee_taxi_expenses as expenses
from app.services import file_store
from app.services.auth import require_admin, require_permission
from app.services.eee_taxi_files import proof_bytes, shrink_image, store_proof

router = APIRouter(prefix="/api/eee-taxi/expenses", tags=["eee-taxi"])
_eee_user = require_permission("eee_taxi")
MAX_BILL_BYTES = 4 * 1024 * 1024


class TypesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    names: list[str] = Field(max_length=expenses.MAX_TYPES + 1)


def _expense(db: Session, expense_id: str) -> EeeTaxiBranchExpense:
    expense = db.get(EeeTaxiBranchExpense, expense_id)
    if expense is None:
        raise HTTPException(404, "No such expense.")
    return expense


def _parse(data: str) -> expenses.ExpenseIn:
    try:
        return expenses.ExpenseIn.model_validate(json.loads(data))
    except (ValueError, ValidationError) as exc:
        raise HTTPException(422, "The expense could not be read: " + str(exc).splitlines()[0]) from exc


async def _bill(expense: EeeTaxiBranchExpense, bill: UploadFile | None) -> list[str]:
    """Keeps the bill (a photo or PDF) on the expense; returns the storage keys it replaced."""
    if bill is None:
        return []
    data = await bill.read()
    if not data:
        return []
    if len(data) > MAX_BILL_BYTES:
        raise HTTPException(413, "The bill is over 4 MB.")
    content_type, suffix = validate_file(data)
    if content_type.startswith("image/"):
        data, content_type, suffix = shrink_image(data, content_type, suffix)
    stale = store_proof(expense, "expenses", data, content_type, suffix)
    expense.proof_name, expense.proof_type = (bill.filename or f"bill{suffix}")[:240], content_type
    expense.appsheet_bill = False
    return stale


@router.get("")
def read(month: str = "", branch: str = "", status: str = "", _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    if month and not (len(month) == 7 and month[4] == "-" and month[:4].isdigit() and month[5:].isdigit()):
        raise HTTPException(400, "Give the month as YYYY-MM.")
    if status and status not in expenses.STATUSES:
        raise HTTPException(400, "The status is pending, approved or rejected.")
    return expenses.page(db, month or None, branch, status)


@router.get("/types")
def read_types(_: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    return {"names": expenses.types(db)}


@router.put("/types")
def set_types(body: TypesIn, user: User = Depends(require_admin), db: Session = Depends(get_db, scope="function")):
    try:
        names = expenses.set_types(db, body.names, user.email)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return {"names": names}


@router.post("", status_code=201)
async def add(data: str = Form(...), bill: UploadFile | None = File(None), user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    body = _parse(data)
    try:
        expense = expenses.add(db, body, user.email)
        await _bill(expense, bill)
        told = expenses.announce(db, expense)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return {**expenses.response(expense), "told": told}


@router.put("/{expense_id}")
async def update(expense_id: str, data: str = Form(...), bill: UploadFile | None = File(None),
                 user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    expense = _expense(db, expense_id)
    body = _parse(data)
    try:
        expenses.update(db, expense, body, user.email)
        stale = await _bill(expense, bill)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    file_store.delete(stale)
    return expenses.response(expense)


@router.delete("/{expense_id}", status_code=204)
def remove(expense_id: str, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    expense = _expense(db, expense_id)
    try:
        stale = expenses.remove(db, expense)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    file_store.delete(stale)
    return Response(status_code=204)


@router.post("/{expense_id}/approve")
def approve(expense_id: str, body: expenses.DecisionIn | None = None, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    expense = _expense(db, expense_id)
    try:
        expenses.approve(db, expense, user)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return expenses.response(expense)


@router.post("/{expense_id}/reject")
def reject(expense_id: str, body: expenses.DecisionIn, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    expense = _expense(db, expense_id)
    try:
        expenses.reject(db, expense, user, body.note)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return expenses.response(expense)


@router.get("/{expense_id}/bill")
def bill(expense_id: str, inline: bool = False, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    expense = _expense(db, expense_id)
    if not expense.proof_name:
        raise HTTPException(404, "This expense has no bill here." + (" It is in AppSheet." if expense.appsheet_bill else ""))
    disposition = "inline" if inline else "attachment"
    return Response(proof_bytes(expense), media_type=expense.proof_type or "application/octet-stream", headers={
        "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(expense.proof_name, safe='')}",
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})
