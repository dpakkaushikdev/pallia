"""The Expense Book (EEE-Taxi -> Accounts; ``app.services.eee_taxi_expenses``). Entering one is Add on the page;
approving, rejecting and marking one paid from the account are Edit on the Khata book (app/services/eee_rights.py)."""
import json
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.api.uploads import read_upload
from app.database import get_db
from app.models import EeeTaxiBranchExpense, User
from app.services import eee_rights, file_store
from app.services import eee_taxi_expenses as expenses
from app.services.auth import require_permission
from app.services.eee_taxi_files import proof_bytes
from app.services.eee_user_groups import rights_for

router = APIRouter(prefix="/api/eee-taxi/expenses", tags=["eee-taxi"])
_eee_user = require_permission("eee_taxi")


def _expense(db: Session, expense_id: str, to_change: bool = False) -> EeeTaxiBranchExpense:
    """``to_change`` holds the row to the end of the request, so two presses at once cannot approve it twice."""
    expense = db.get(EeeTaxiBranchExpense, expense_id, with_for_update=to_change or None)
    if expense is None:
        raise HTTPException(404, "No such expense.")
    return expense


def _parse(data: str) -> expenses.ExpenseIn:
    try:
        return expenses.ExpenseIn.model_validate(json.loads(data))
    except (ValueError, ValidationError) as exc:
        raise HTTPException(422, "The expense could not be read: " + str(exc).splitlines()[0]) from exc


def _bill(expense: EeeTaxiBranchExpense, bill: UploadFile | None) -> list[str]:
    """Keeps the bill (a photo or PDF) on the expense; returns the storage keys it replaced."""
    kept = read_upload(bill, "The bill", "bill")
    if kept is None:
        return []
    stale = kept.store(expense, "expenses")
    expense.appsheet_bill = False
    return stale


@router.get("")
def read(month: str = "", user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    if month and not (len(month) == 7 and month[4] == "-" and month[:4].isdigit() and month[5:].isdigit() and 1 <= int(month[5:]) <= 12):
        raise HTTPException(400, "Give the month as YYYY-MM.")
    return expenses.page(db, month or None, eee_rights.allowed(rights_for(db, user), expenses.CLEARS, eee_rights.SEE))


@router.post("", status_code=201)
def add(data: str = Form(...), bill: UploadFile | None = File(None), user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    body = _parse(data)
    try:
        expense = expenses.add(db, body, user.email)
        _bill(expense, bill)
        told = expenses.announce(db, expense)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return {**expenses.response(expense), "told": told}


@router.put("/{expense_id}")
def update(expense_id: str, data: str = Form(...), bill: UploadFile | None = File(None),
                 user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    expense = _expense(db, expense_id, to_change=True)
    body = _parse(data)
    try:
        expenses.update(db, expense, body, user.email)
        stale = _bill(expense, bill)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    file_store.delete(stale)
    return expenses.response(expense)


@router.delete("/{expense_id}", status_code=204)
def remove(expense_id: str, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    expense = _expense(db, expense_id, to_change=True)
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
    expense = _expense(db, expense_id, to_change=True)
    try:
        expenses.approve(db, expense, user)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return expenses.response(expense)


@router.post("/{expense_id}/reject")
def reject(expense_id: str, body: expenses.DecisionIn, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    expense = _expense(db, expense_id, to_change=True)
    try:
        expenses.reject(db, expense, user, body.note)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return expenses.response(expense)


@router.post("/{expense_id}/paid")
def paid(expense_id: str, body: expenses.PaidIn, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    expense = _expense(db, expense_id, to_change=True)
    try:
        expenses.mark_paid(db, expense, body, user)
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
