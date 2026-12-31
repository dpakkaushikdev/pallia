"""The khata book, EEE-Taxi's cash in hand (EEE-Taxi -> Accounts -> Khata book; ``app.services.eee_taxi_khata``). Its
opening balance and its lines by hand are the super admin's (the user, 28 Dec 2026); money comes in by being asked for
(``eee_taxi_cash_requests``) and goes out by an approved expense."""
from datetime import date
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.uploads import need_upload
from app.database import get_db
from app.models import EeeTaxiCashRequest, EeeTaxiKhataEntry, User
from app.services import eee_taxi_cash_requests as requests
from app.services import eee_taxi_khata as khata
from app.services import file_store
from app.services.auth import require_permission, require_super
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
def read(month: str = "", branch: str = "", wallet: str = "", _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    if month and not (len(month) == 7 and month[4] == "-" and month[:4].isdigit() and month[5:].isdigit() and 1 <= int(month[5:]) <= 12):
        raise HTTPException(400, "Give the month as YYYY-MM.")
    return _page(db, month or None, branch, wallet)


def _page(db: Session, month: str | None = None, branch: str = "", wallet: str = "") -> dict:
    """One wallet's lines; the money asked for is every wallet's, as the accounts manager pays them from this one list."""
    return {**khata.page(db, _drivers(db), month, branch, wallet), "requests": requests.listed(db, month)}


@router.put("/opening")
def set_opening(body: khata.OpeningIn, user: User = Depends(require_super), db: Session = Depends(get_db, scope="function")):
    """The cash in hand on the day the khata starts."""
    try:
        khata.set_opening(db, body, user.email)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return _page(db, wallet=body.wallet)


# -- Money asked for, and sent from the account ---------------------------------------------------------------------
def _request(db: Session, request_id: str) -> EeeTaxiCashRequest:
    """Held to the end of the request, so two presses at once cannot send it twice."""
    asked = db.get(EeeTaxiCashRequest, request_id, with_for_update=True)
    if asked is None:
        raise HTTPException(404, "No such request: it was deleted since this page was opened.")
    return asked


def _refused(db: Session, exc: Exception) -> HTTPException:
    db.rollback()
    return HTTPException(403 if isinstance(exc, PermissionError) else 400, str(exc))


@router.post("/requests", status_code=201)
def ask_money(body: requests.AskIn, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    try:
        asked, told = requests.ask(db, body, user)
    except ValueError as exc:
        raise _refused(db, exc) from exc
    db.commit()
    return {**requests.response(asked), "told": told}


@router.post("/requests/{request_id}/pay")
def pay_money(request_id: str, paid_on: date = Form(...), paid_ref: str = Form("", max_length=80), proof: UploadFile | None = File(None),
              user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """Approved and paid in one: the money is in the khata from here, with the proof of the payment on its line."""
    asked = _request(db, request_id)
    try:
        entry = requests.pay(db, asked, requests.PaidIn(paid_on=paid_on, paid_ref=paid_ref), user)
    except (ValueError, PermissionError) as exc:
        raise _refused(db, exc) from exc
    need_upload(proof, "Attach the proof of the payment: a photo or a PDF.", what="The proof", fallback="payment").store(entry, "khata")
    db.commit()
    return requests.response(asked)


@router.post("/requests/{request_id}/reject")
def reject_money(request_id: str, note: str = Form(""), user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    asked = _request(db, request_id)
    try:
        requests.reject(db, asked, user, note)
    except (ValueError, PermissionError) as exc:
        raise _refused(db, exc) from exc
    db.commit()
    return requests.response(asked)


@router.delete("/requests/{request_id}", status_code=204)
def remove_request(request_id: str, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    asked = _request(db, request_id)
    try:
        stale = requests.remove(db, asked, user)
    except PermissionError as exc:
        raise _refused(db, exc) from exc
    db.commit()
    file_store.delete(stale)
    return Response(status_code=204)


@router.post("")
def add(body: khata.KhataIn, user: User = Depends(require_super), db: Session = Depends(get_db, scope="function")):
    try:
        entry = khata.add(db, body, _drivers(db), user.email)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return khata.entry_response(entry)


@router.put("/{entry_id}")
def update(entry_id: str, body: khata.KhataIn, user: User = Depends(require_super), db: Session = Depends(get_db, scope="function")):
    entry = _entry(db, entry_id)
    try:
        khata.update(db, entry, body, _drivers(db), user.email)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return khata.entry_response(entry)


@router.delete("/{entry_id}")
def remove(entry_id: str, _: User = Depends(require_super), db: Session = Depends(get_db, scope="function")):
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
def proof_upload(entry_id: str, proof: UploadFile = File(...), user: User = Depends(require_super), db: Session = Depends(get_db, scope="function")):
    """A bill or receipt for the line, a photo or PDF."""
    entry = _entry(db, entry_id)
    if entry.ref_type:
        raise HTTPException(400, "This line was posted by the app: its bill is where it came from.")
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
