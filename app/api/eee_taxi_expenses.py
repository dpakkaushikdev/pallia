"""The Expense Book (EEE-Taxi -> Accounts; ``app.services.eee_taxi_expenses``). Entering one is Add on the page;
approving, rejecting and marking one paid are the accounts manager's, deleting one not approved the super admin's (``eee_taxi_approvals``)."""
import json
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.api.uploads import need_upload, read_upload
from app.database import get_db
from app.models import EeeTaxiAssetDoc, EeeTaxiBranchExpense, EeeTaxiDriverEntry, User
from app.services import eee_rights, file_store
from app.services import eee_taxi_approvals as approvals
from app.services import eee_taxi_expenses as expenses
from app.services.auth import require_permission, require_super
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


def _refused(db: Session, exc: Exception) -> HTTPException:
    db.rollback()
    return HTTPException(403 if isinstance(exc, PermissionError) else 400, str(exc))


def _parse(data: str, model=expenses.ExpenseIn):
    try:
        return model.model_validate(json.loads(data))
    except (ValueError, ValidationError) as exc:
        raise HTTPException(422, "The expense could not be read: " + str(exc).splitlines()[0]) from exc


def _bill(expense: EeeTaxiBranchExpense, bill: UploadFile | None) -> list[str]:
    """Keeps the bill (a photo or PDF) on the expense, which needs one; returns the storage keys it replaced."""
    kept = read_upload(bill, "The bill", "bill")
    if kept is None:
        if not expense.proof_name:
            raise ValueError("Attach the bill: a photo or a PDF.")
        return []
    stale = kept.store(expense, "expenses")
    expense.appsheet_bill = False
    return stale


@router.get("")
def read(month: str = "", user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    if month and not (len(month) == 7 and month[4] == "-" and month[:4].isdigit() and month[5:].isdigit() and 1 <= int(month[5:]) <= 12):
        raise HTTPException(400, "Give the month as YYYY-MM.")
    return expenses.page(db, month or None, eee_rights.allowed(rights_for(db, user), expenses.SEES_CASH, eee_rights.SEE),
                         mine="maint" if approvals.holds_maintenance_cash(db, user) else "")


@router.post("", status_code=201)
def add(data: str = Form(...), bill: UploadFile | None = File(None), user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    body = _parse(data)
    try:
        expense = expenses.add(db, body, user.email)
        _bill(expense, bill)
        told = expenses.announce(db, expense)
    except (ValueError, PermissionError) as exc:
        raise _refused(db, exc) from exc
    db.commit()
    return {**expenses.response(expense), "told": told}


@router.put("/{expense_id}")
def update(expense_id: str, data: str = Form(...), bill: UploadFile | None = File(None),
                 user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    expense = _expense(db, expense_id, to_change=True)
    body = _parse(data)
    try:
        expenses.update(db, expense, body, user)
        stale = _bill(expense, bill)
    except (ValueError, PermissionError) as exc:
        raise _refused(db, exc) from exc
    db.commit()
    file_store.delete(stale)
    return expenses.response(expense)


@router.delete("/{expense_id}", status_code=204)
def remove(expense_id: str, _: User = Depends(require_super), db: Session = Depends(get_db, scope="function")):
    try:
        stale = expenses.remove(db, _expense(db, expense_id, to_change=True))
    except ValueError as exc:
        raise _refused(db, exc) from exc
    db.commit()
    file_store.delete(stale)
    return Response(status_code=204)


@router.post("/{expense_id}/approve")
def approve(expense_id: str, body: expenses.ApproveIn | None = None, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    expense = _expense(db, expense_id, to_change=True)
    try:
        expenses.approve(db, expense, user, **(body.model_dump(include={"heading", "expense_type"}) if body else {}))
    except (ValueError, PermissionError) as exc:
        raise _refused(db, exc) from exc
    db.commit()
    return expenses.response(expense)


@router.post("/{expense_id}/reject")
def reject(expense_id: str, body: expenses.DecisionIn, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    expense = _expense(db, expense_id, to_change=True)
    try:
        expenses.reject(db, expense, user, body.note)
    except (ValueError, PermissionError) as exc:
        raise _refused(db, exc) from exc
    db.commit()
    return expenses.response(expense)


@router.post("/{expense_id}/paid")
def paid(expense_id: str, data: str = Form(...), proof: UploadFile | None = File(None), user: User = Depends(_eee_user),
         db: Session = Depends(get_db, scope="function")):
    """Paid from the account: the day, a reference, and the proof of the payment (kept when it is only corrected)."""
    expense = _expense(db, expense_id, to_change=True)
    body = _parse(data, expenses.PaidIn)
    try:
        expenses.mark_paid(db, expense, body, user)
    except (ValueError, PermissionError) as exc:
        raise _refused(db, exc) from exc
    if expense.pay_proof_name and proof is None:
        stale = []
    else:
        stale = need_upload(proof, "Attach the proof of the payment: a photo or a PDF.", what="The proof", fallback="payment").store(expenses.Payment(expense), "expenses")
    db.commit()
    file_store.delete(stale)
    return expenses.response(expense)


@router.get("/{expense_id}/bill")
def bill(expense_id: str, inline: bool = False, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    expense = _expense(db, expense_id)
    if expense.source in expenses.ORIGINS:
        # Posted by another page: its bill is the evidence of the advance, or the Uniform & Kit bill's own copy.
        origin = db.get(EeeTaxiDriverEntry if expense.source == "advance" else EeeTaxiAssetDoc, expense.source_id or "")
        if origin is None or not origin.proof_name:
            raise HTTPException(404, f"Nothing is attached to it on {expenses.ORIGINS[expense.source]}.")
        return _file(origin, inline)
    if not expense.proof_name:
        raise HTTPException(404, "This expense has no bill here." + (" It is in AppSheet." if expense.appsheet_bill else ""))
    return _file(expense, inline)


@router.get("/{expense_id}/payment")
def payment(expense_id: str, inline: bool = False, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    expense = _expense(db, expense_id)
    if not expense.pay_proof_name:
        raise HTTPException(404, "There is no proof of payment on this expense.")
    return _file(expenses.Payment(expense), inline)


def _file(row, inline: bool) -> Response:
    disposition = "inline" if inline else "attachment"
    return Response(proof_bytes(row), media_type=row.proof_type or "application/octet-stream", headers={
        "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(row.proof_name, safe='')}",
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})
