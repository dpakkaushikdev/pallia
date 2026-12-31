"""Maintenance: issues and job cards (EEE-Taxi -> Maintenance -> Job cards; ``app.services.eee_taxi_maintenance``).
Anyone of the office files an issue (open to every EEE-Taxi user; a driver files his from ``/me/issues``);
deciding it, moving a card, its lines and its bill are Edit on the page; opening a card and adding a photo are
Add; removing is Delete (app/services/eee_rights.py)."""
import json
from datetime import date, timedelta
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.orm import Session

from app.api.uploads import need_upload, read_upload
from app.database import get_db
from app.models import User
from app.services import eee_taxi_maintenance as maint
from app.services import file_store
from app.services.auth import require_permission
from app.services.eee_taxi_drivers import get_driver_rows
from app.services.eee_taxi_files import THUMB_HEADERS, THUMB_TYPE, proof_bytes, proof_keys, proof_thumb
from app.services.eee_taxi_hiring import photo_ids
from app.services.eee_taxi_mis import id_key
from app.services.eee_taxi_vehicles import get_vehicle_rows
from app.services.file_store import FileStoreError

router = APIRouter(prefix="/api/eee-taxi/maint", tags=["eee-taxi"])
_eee_user = require_permission("eee_taxi")
MAX_PHOTOS = 6
NO_STORE = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}


class NoteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str = Field(default="", max_length=300)


class StatusIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str = Field(max_length=10)
    verdict: str = Field(default="", max_length=10)
    note: str = Field(default="", max_length=300)
    at: str = Field(default="", max_length=20)   # when the work ended, India's time, at closing


class LinesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lines: list[maint.LineIn] = Field(max_length=maint.MAX_LINES + 1)


class WorkshopsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[dict] = Field(max_length=200)


class CategoriesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    names: list[str] = Field(default_factory=list, max_length=41)   # a page left open from before: both types'
    lists: dict[str, list[str]] | None = None


def plates(db: Session) -> set[str]:
    return {row.vehicle_no for row in get_vehicle_rows(db)}


def drivers(db: Session) -> dict:
    return {id_key(row.truein_id): row for row in get_driver_rows(db) if row.truein_id}


def _request(db: Session, request_id: str) -> maint.Request:
    row = db.get(maint.Request, request_id)
    if row is None:
        raise HTTPException(404, "No such issue.")
    return row


def _job(db: Session, job_id: str) -> maint.JobCard:
    row = db.get(maint.JobCard, job_id)
    if row is None:
        raise HTTPException(404, "No such job card.")
    return row


def _parse(model, data: str):
    try:
        return model.model_validate(json.loads(data))
    except (ValueError, ValidationError) as exc:
        raise HTTPException(422, "The form could not be read: " + str(exc).splitlines()[0]) from exc


def keep_photos(db: Session, kind: str, ref_id: str, job_card_id: str | None, photos: list[UploadFile]) -> list[maint.File]:
    """Keeps up to MAX_PHOTOS pictures on an issue or a card, each shrunk with a small picture beside it."""
    if len(photos) > MAX_PHOTOS:
        raise HTTPException(400, f"Up to {MAX_PHOTOS} photos at a time.")
    kept = []
    for photo in photos:
        if not photo or not photo.filename:
            continue
        kept_photo = need_upload(photo, "The photo is empty.", what="A photo of the cab", fallback="photo", picture=True)
        row = maint.File(ref_kind=kind, ref_id=ref_id, job_card_id=job_card_id)
        db.add(row)
        db.flush()
        try:
            kept_photo.store(row, "maint", thumb=True)
        except FileStoreError as exc:
            raise HTTPException(502, f"The photo could not be kept: {exc}") from exc
        kept.append(row)
    return kept


def _period(date_from: str | None, date_to: str | None) -> tuple[date | None, date | None]:
    """The days asked for; the month so far when none are, and every day when they are sent empty."""
    if date_from == date_to == "":
        return None, None
    today = maint.ist_day()
    try:
        start = date.fromisoformat(date_from) if date_from else today.replace(day=1)
        end = date.fromisoformat(date_to) if date_to else today
    except ValueError as exc:
        raise HTTPException(400, "Give the dates as YYYY-MM-DD.") from exc
    if end < start:
        raise HTTPException(400, "The To date is before the From date.")
    if end - start > timedelta(days=400):
        raise HTTPException(400, "At most 400 days at a time.")
    return start, end


@router.get("")
def read(date_from: str | None = None, date_to: str | None = None, driver: str = "", cab: str = "",
         _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """The issues and the job cards of the dates; one driver's or one cab's alone when its card opened the page (eee_taxi_about)."""
    start, end = _period(date_from, date_to)
    if maint.seed_workshops(db):
        db.commit()
    from app.services import eee_taxi_khata as khata
    return {**maint.page(db, start, end, driver, cab), "wallet_balance": khata.balance(db, khata.MAINT)}


@router.get("/lookups")
def lookups(_: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """What the forms offer: the cabs of the vehicle master, the active drivers, the workshops and the categories."""
    if maint.seed_workshops(db):
        db.commit()
    faces = photo_ids(db)
    return {"cabs": [{"vehicle_no": row.vehicle_no, "make": row.make} for row in sorted(get_vehicle_rows(db), key=lambda row: row.vehicle_no)],
            "drivers": [{"name": row.name, "truein_id": row.truein_id, "mobile": row.mobile, "status": row.status, "photo": faces.get(id_key(row.truein_id))}
                        for row in get_driver_rows(db) if row.truein_id and row.status != "Deactive"],
            "workshops": [maint.workshop_response(row) for row in maint.workshops(db) if row.active],
            "mechanics": [maint.workshop_response(row) for row in maint.mechanics(db) if row.active],
            "categories": maint.categories(db), "category_lists": maint.category_lists(db), "statuses": [[key, maint.STATUS_LABELS[key]] for key in maint.JOB_STATUSES],
            "types": list(maint.TYPES), "line_kinds": list(maint.LINE_KINDS)}


# ---- issues ----

@router.post("/requests", status_code=201)
def file_request(data: str = Form(...), photos: list[UploadFile] = File(default=[]), user: User = Depends(_eee_user),
                       db: Session = Depends(get_db, scope="function")):
    body = _parse(maint.RequestIn, data)
    try:
        row = maint.file_request(db, body, plates(db), drivers(db), user)
        kept = keep_photos(db, "request", row.id, None, photos)
        told = maint.announce(db, row)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return {**maint.request_response(row, kept), "told": told}


@router.post("/requests/{request_id}/approve")
def approve(request_id: str, body: NoteIn | None = None, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    row = _request(db, request_id)
    try:
        card = maint.approve(db, row, user, body.note if body else "")
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return {"request": maint.request_response(row), "job": maint.job_response(card)}


@router.post("/requests/{request_id}/decline")
def decline(request_id: str, body: NoteIn, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    row = _request(db, request_id)
    try:
        maint.decline(db, row, user, body.note)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return maint.request_response(row)


@router.delete("/requests/{request_id}", status_code=204)
def remove_request(request_id: str, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    row = _request(db, request_id)
    if row.status == maint.APPROVED:
        raise HTTPException(400, "That issue became a job card: delete the card instead.")
    stale = []
    for photo in db.query(maint.File).filter(maint.File.ref_kind == "request", maint.File.ref_id == row.id).all():
        stale.extend(proof_keys(photo))
        db.delete(photo)
    db.delete(row)
    db.commit()
    file_store.delete(stale)
    return Response(status_code=204)


# ---- job cards ----

def _one(db: Session, card: maint.JobCard) -> dict:
    from app.services.eee_taxi_spares import spares_of_cards
    lines = db.query(maint.Line).filter(maint.Line.job_card_id == card.id).order_by(maint.Line.order).all()
    files = db.query(maint.File).filter(maint.File.job_card_id == card.id).order_by(maint.File.created_at).all()
    return maint.job_response(card, lines, files, spares_of_cards(db, [card.id]).get(card.id))


@router.post("/jobs", status_code=201)
def open_job(body: maint.JobIn, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    try:
        card = maint.open_job(db, body, plates(db), drivers(db), user)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return _one(db, card)


@router.put("/jobs/{job_id}")
def update_job(job_id: str, body: maint.JobIn, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    card = _job(db, job_id)
    try:
        maint.update_job(db, card, body, plates(db), drivers(db), user)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return _one(db, card)


@router.post("/jobs/{job_id}/status")
def set_status(job_id: str, body: StatusIn, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    card = _job(db, job_id)
    try:
        maint.set_status(db, card, body.status, user, body.verdict, body.note, body.at)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return _one(db, card)


@router.put("/jobs/{job_id}/lines")
def put_lines(job_id: str, body: LinesIn, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    card = _job(db, job_id)
    try:
        maint.put_lines(db, card, body.lines, user)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return _one(db, card)


@router.put("/jobs/{job_id}/bill")
def set_bill(job_id: str, data: str = Form(...), bill_copy: UploadFile | None = File(None), pay_proof: UploadFile | None = File(None),
             user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """The vendor's bill on the card with its copy, and who pays it (30 Dec 2026): the maintenance manager from his wallet,
    with the proof of the payment, or Account pay, which the accounts manager is told of."""
    card = _job(db, job_id)
    body = _parse(maint.BillIn, data)
    kept = read_upload(bill_copy, "The bill copy", "bill")
    proof = read_upload(pay_proof, "The proof of the payment", "payment") if body.pay_mode == maint.SELF else None
    try:
        _, stale = maint.set_bill(db, card, body, user, has_copy=kept is not None, has_proof=proof is not None)
        if kept is not None:
            stale += kept.store(card, "jobs")
        if proof is not None:
            stale += proof.store(maint.Payment(card), "jobs")
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    file_store.delete(stale)
    return _one(db, card)


def _sees_bills(db: Session, user: User) -> None:
    """The bills are the maintenance team's (See on Job cards) and the accounts manager's, who pays them."""
    from app.services import eee_rights, eee_taxi_approvals
    from app.services.eee_user_groups import rights_for
    if not (eee_rights.allowed(rights_for(db, user), ("maint.jobs",), eee_rights.SEE) or eee_taxi_approvals.may_approve(db, user)):
        raise HTTPException(403, eee_rights.refusal(("maint.jobs",), eee_rights.SEE))


@router.get("/bills")
def bills(date_from: str | None = None, date_to: str | None = None, user: User = Depends(_eee_user),
          db: Session = Depends(get_db, scope="function")):
    """The bills of Outside cards: every one still to pay, and the rest of the dates."""
    _sees_bills(db, user)
    start, end = _period(date_from, date_to)
    return {"bills": maint.bills(db, start, end), "pay_modes": maint.PAY_MODES}


@router.post("/jobs/{job_id}/bill/pay")
def pay_bill(job_id: str, paid_on: date = Form(...), pay_ref: str = Form("", max_length=80), proof: UploadFile | None = File(None),
             user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """The accounts manager pays a bill sent to Account pay, with the day, the reference and the proof."""
    card = _job(db, job_id)
    try:
        maint.pay_bill(db, card, maint.BillPaidIn(paid_on=paid_on, pay_ref=pay_ref), user)
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(403, str(exc)) from exc
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    stale = need_upload(proof, "Attach the proof of the payment: a photo or a PDF.", what="The proof", fallback="payment").store(maint.Payment(card), "jobs")
    db.commit()
    file_store.delete(stale)
    return maint.bill_response(card)


def _file_of(row, what: str, inline: bool) -> Response:
    if not (row.proof_key or row.proof_name):
        raise HTTPException(404, f"This card has no {what}.")
    try:
        data = proof_bytes(row)
    except FileStoreError as exc:
        raise HTTPException(502, str(exc)) from exc
    return Response(data, media_type=row.proof_type or "application/octet-stream", headers={
        "Content-Disposition": f"{'inline' if inline else 'attachment'}; filename*=UTF-8''{quote(row.proof_name or what, safe='')}", **NO_STORE})


@router.get("/jobs/{job_id}/bill")
def bill_copy(job_id: str, inline: bool = False, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    _sees_bills(db, user)
    return _file_of(_job(db, job_id), "bill copy", inline)


@router.get("/jobs/{job_id}/bill/payment")
def bill_payment(job_id: str, inline: bool = False, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    _sees_bills(db, user)
    return _file_of(maint.Payment(_job(db, job_id)), "proof of payment", inline)


@router.get("/wallet")
def wallet(_: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """The maintenance wallet: what it holds, its latest lines and the money asked for it."""
    from app.services import eee_taxi_cash_requests as cash_requests
    from app.services import eee_taxi_khata as khata
    rows = (db.query(khata.Entry).filter(khata.Entry.wallet == khata.MAINT).order_by(khata.Entry.entry_date.desc(), khata.Entry.created_at.desc())
            .limit(30).all())
    return {"balance": khata.balance(db, khata.MAINT), "lines": [khata.entry_response(row) for row in rows],
            "requests": cash_requests.listed(db, None, khata.MAINT)[:30]}


class AskIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    amount: int = Field(ge=1, le=10_000_000)
    reason: str = Field(min_length=3, max_length=200)


@router.post("/wallet/ask", status_code=201)
def wallet_ask(body: AskIn, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """The maintenance manager asks the accounts to load his wallet ("He asks, accounts load")."""
    from app.services import eee_taxi_cash_requests as cash_requests
    try:
        asked, told = cash_requests.ask(db, cash_requests.AskIn(amount=body.amount, reason=body.reason, wallet="maint"), user)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return {**cash_requests.response(asked), "told": told}


@router.post("/jobs/{job_id}/photos", status_code=201)
def add_job_photos(job_id: str, photos: list[UploadFile] = File(...), _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    card = _job(db, job_id)
    keep_photos(db, "job", card.id, card.id, photos)
    db.commit()
    return _one(db, card)


@router.delete("/jobs/{job_id}", status_code=204)
def remove_job(job_id: str, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """The card goes with its lines, its photos and its bill copy; the issue it came from reads pending again."""
    card = _job(db, job_id)
    # Parts drawn from the stores would stay out of the stock with no card to stand against: they go back first.
    from app.services.eee_taxi_spares import spares_of_cards
    if spares_of_cards(db, [card.id]):
        raise HTTPException(400, f"Parts from the stores were issued to {card.number}. Delete those issues on Spares first, "
                                 "so that the parts go back to the stock, then delete the card.")
    stale = list(proof_keys(card)) + ([card.pay_proof_key] if card.pay_proof_key else [])   # read before the payment is taken off
    try:
        maint.remove_payment_line(db, card, user)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    for photo in db.query(maint.File).filter(maint.File.job_card_id == card.id).all():
        if photo.ref_kind == "request":
            photo.job_card_id = None     # the issue keeps its own photos
            continue
        stale.extend(proof_keys(photo))
        db.delete(photo)
    for line in db.query(maint.Line).filter(maint.Line.job_card_id == card.id).all():
        db.delete(line)
    if card.request_id:
        request = db.get(maint.Request, card.request_id)
        if request is not None:
            request.status, request.job_card_id, request.decided_by, request.decided_at, request.decision_note = maint.PENDING, None, None, None, ""
    db.delete(card)
    db.commit()
    file_store.delete(stale)
    return Response(status_code=204)


# ---- photos ----

def _file(db: Session, file_id: str) -> maint.File:
    row = db.get(maint.File, file_id)
    if row is None:
        raise HTTPException(404, "That photo is no longer kept.")
    return row


@router.get("/photos/{file_id}/thumb")
def photo_thumb(file_id: str, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    row = _file(db, file_id)
    try:
        small = proof_thumb(row)
    except FileStoreError as exc:
        raise HTTPException(503, "The photo could not be read just now. Try again.") from exc
    if small is None:
        raise HTTPException(404, "That file is not a photo.")
    return Response(small, media_type=THUMB_TYPE, headers=THUMB_HEADERS)


@router.get("/photos/{file_id}")
def photo_file(file_id: str, inline: bool = False, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    row = _file(db, file_id)
    disposition = "inline" if inline else "attachment"
    try:
        data = proof_bytes(row)
    except FileStoreError as exc:
        raise HTTPException(502, str(exc)) from exc
    return Response(data, media_type=row.proof_type or "application/octet-stream", headers={
        "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(row.proof_name or 'photo', safe='')}", **NO_STORE})


@router.delete("/photos/{file_id}", status_code=204)
def remove_photo(file_id: str, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    row = _file(db, file_id)
    stale = proof_keys(row)
    db.delete(row)
    db.commit()
    file_store.delete(stale)
    return Response(status_code=204)


# ---- the two masters ----

@router.put("/workshops")
def put_workshops(body: WorkshopsIn, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    try:
        rows = maint.save_workshops(db, body.items, user.email)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return {"workshops": [maint.workshop_response(row) for row in rows]}


@router.put("/mechanics")
def put_mechanics(body: WorkshopsIn, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """The in-house mechanics, the whole list as the page keeps it (as the workshops)."""
    try:
        rows = maint.save_mechanics(db, body.items, user.email)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return {"mechanics": [maint.workshop_response(row) for row in rows]}


@router.put("/categories")
def put_categories(body: CategoriesIn, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    try:
        names = maint.save_categories(db, body.lists if body.lists is not None else body.names, user.email)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return {"categories": maint.categories(db), "category_lists": names}
