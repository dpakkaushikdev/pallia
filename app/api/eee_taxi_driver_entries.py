"""EEE-Taxi -> Operations -> Driver Debit Credit: penalties, advances and credits against a driver."""
from datetime import date, datetime, timedelta
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.api.uploads import read_upload
from app.database import get_db
from app.models import EeeTaxiDriverEntry, User, UserRole
from app.services import eee_taxi_salary_months as salary_months
from app.services import eee_taxi_cash_pending as cash_pending
from app.services import eee_taxi_expense_links as links
from app.services import file_store
from app.services.auth import require_admin, require_permission
from app.services.eee_taxi_driver_entries import (CASH, EXPORT_NAMES, OWN_SECTIONS, SECTIONS, SETTLED, TO_RECOVER, EntryIn, now_ist, TypeIn,
                                                  all_types, apply, drivers_by_id, entries_workbook, lookups, row_response, save_type,
                                                  status_of, type_response, why_closed)
from app.services.eee_taxi_mis import of_driver
from app.services.eee_taxi_notifications import notify
from app.services.eee_taxi_drivers import DriverRow, get_driver_rows
from app.services.eee_taxi_files import (
    THUMB_HEADERS, THUMB_TYPE, proof_bytes, proof_keys, proof_thumb,
)
from app.services.file_store import FileStoreError

router = APIRouter(prefix="/api/eee-taxi/driver-entries", tags=["eee-taxi"])
_eee_user = require_permission("eee_taxi")
MAX_ROWS = 10_000


def _drivers(db: Session) -> dict[str, DriverRow]:
    return drivers_by_id(get_driver_rows(db))


def _row(db: Session, entry_id: str) -> EeeTaxiDriverEntry:
    row = db.get(EeeTaxiDriverEntry, entry_id)
    if row is None:
        raise HTTPException(404, "That entry is no longer in the list.")
    return row


def _entry(data: str) -> EntryIn:
    try:
        return EntryIn.model_validate_json(data)
    except ValidationError as exc:
        message = str(exc.errors()[0].get("msg", "")).removeprefix("Value error, ")
        raise HTTPException(400, message or "The entry could not be read.") from exc


def _section(section: str) -> str:
    """The page asking: "maintenance" for Maintenance -> Maintenance Debit, "uniform" for Operations -> Uniform & Kit,
    "" for Operations -> Driver Debit Credit."""
    if section not in SECTIONS:
        raise HTTPException(400, "That page is not known.")
    return section


def _save(db: Session, row: EeeTaxiDriverEntry, data: EntryIn, evidence, drivers: dict[str, DriverRow], user: User,
          section: str = "") -> tuple[list[str], object]:
    """Returns the storage keys to delete once committed, and the entry's line of the Expense Book when it has one."""
    lines = {line.code: line for line in all_types(db)}
    try:
        picked = lines.get(data.reason_code)
        if picked is not None and data.reason_code != (row.reason_code or ""):
            # An advance line newly picked: HR's is the salary advance, everybody else's the operation advance. An
            # entry corrected under the line it already has is left to its line.
            links.check_advance_line(db, user.email, picked.name)
        apply(row, data, drivers, lines, user.email, salary_months.locked_months(db), _section(section),
              override=user.role == UserRole.ADMIN)   # an admin may change a Debited, Credited or Recoverable entry
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    db.add(row)
    db.flush()   # the evidence is kept under the row's id
    stale = [] if evidence is None else evidence.store(row, "driver-entries", thumb=True)
    # An advance given by anyone but HR left the cash in hand: its line of the Expense Book follows the entry.
    expense, gone = links.sync_advance(db, row)
    return stale + gone, expense


MAX_CASH_DAYS = 93   # three months at a time


@router.get("/cash-by-day")
def cash_by_day(date_from: date, date_to: date, client: str = "", _: User = Depends(_eee_user),
                db: Session = Depends(get_db, scope="function")):
    """Each driver's day on MMT, Uber or Rapido: cash to be collected (MIS), handed in (Cash Collection), pending."""
    if date_to < date_from:
        raise HTTPException(400, "The To date is before the From date.")
    if (date_to - date_from).days >= MAX_CASH_DAYS:
        raise HTTPException(400, f"Choose at most {MAX_CASH_DAYS} days at a time.")
    if client and client not in cash_pending.PLATFORM_OF:
        raise HTTPException(400, "Client must be MMT, Uber or Rapido.")
    return {"rows": cash_pending.by_day(db, date_from, date_to, client)}


@router.get("")
def list_entries(section: str = "", date_from: date | None = None, date_to: date | None = None, driver: str = "",
                 user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """The entries of the page asking dated in the dates asked for, the newest first (the page filters, adds up and
    pages them); with no dates, every entry. The page always sends dates (the user, 23 Dec 2026: a list that loads
    whole is 800 KB an open and grows), so ``open_rows`` carries what stands outside them and is not yet settled --
    open or Recoverable -- for the figures that are a position and not a period: Outstanding by driver, Cash pending
    now, Recoverable. The Cash Pending page first brings the cash pending worked out from the MIS up to date.
    ``driver`` (a Truein ID) is one driver's entries alone: the page opened from that driver's dashboard (eee_taxi_about)."""
    if date_from and date_to and date_to < date_from:
        raise HTTPException(400, "The To date is before the From date.")
    if section == CASH:
        for month in cash_pending.open_months(now_ist().date()):
            cash_pending.sync(db, month)
    drivers = _drivers(db)
    mine = EeeTaxiDriverEntry.section == section if _section(section) else or_(
        EeeTaxiDriverEntry.section.is_(None), EeeTaxiDriverEntry.section.notin_(OWN_SECTIONS))
    if driver:
        mine = and_(mine, of_driver(EeeTaxiDriverEntry.driver_id, driver))
    newest = (EeeTaxiDriverEntry.entry_at.desc(), EeeTaxiDriverEntry.created_at.desc())
    within, outside = [], []
    if date_from:
        within.append(EeeTaxiDriverEntry.entry_at >= datetime.combine(date_from, datetime.min.time()))
        outside.append(EeeTaxiDriverEntry.entry_at < datetime.combine(date_from, datetime.min.time()))
    if date_to:
        within.append(EeeTaxiDriverEntry.entry_at < datetime.combine(date_to + timedelta(days=1), datetime.min.time()))
        outside.append(EeeTaxiDriverEntry.entry_at >= datetime.combine(date_to + timedelta(days=1), datetime.min.time()))
    rows = db.query(EeeTaxiDriverEntry).filter(mine, *within).order_by(*newest).limit(MAX_ROWS).all()
    open_rows = []
    if outside:
        standing = db.query(EeeTaxiDriverEntry).filter(mine, or_(*outside), or_(
            EeeTaxiDriverEntry.settled_in.is_(None), EeeTaxiDriverEntry.settled_as == TO_RECOVER)).order_by(*newest).limit(MAX_ROWS).all()
        open_rows = [row for row in standing if status_of(row) != SETTLED]   # a month paid before the web app reads Debited
    return {"rows": [row_response(row, drivers) for row in rows], "open_rows": [row_response(row, drivers) for row in open_rows],
            "lookups": {**lookups(db, drivers), "not_offered": [links.not_given_by(db, user.email)]}}


class ExportIn(BaseModel):
    """What the page shows, for the Excel: the ids of the rows its filters let through, in its order, and the
    words of the period and the filters for the About sheet."""
    ids: list[str] = Field(default_factory=list, max_length=MAX_ROWS)
    period: str = Field(default="", max_length=120)
    filters: str = Field(default="", max_length=2000)


@router.post("/export")
def export_entries(data: ExportIn, section: str = "", user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """The Excel of the entries the page shows (the user, 24 Dec 2026: "download the Drivers Debit Report filter
    based"): the rows whose ids are posted, in the order posted -- the page's dates, search, column filters and
    sort -- and nothing the page does not show. An id of another page's entry is left out, so the rows are only
    ever those of the page asking (its See right is checked on the way in)."""
    drivers = _drivers(db)
    mine = EeeTaxiDriverEntry.section == section if _section(section) else or_(
        EeeTaxiDriverEntry.section.is_(None), EeeTaxiDriverEntry.section.notin_(OWN_SECTIONS))
    found: dict[str, EeeTaxiDriverEntry] = {}
    wanted = list(dict.fromkeys(data.ids))
    for start in range(0, len(wanted), 500):
        for row in db.query(EeeTaxiDriverEntry).filter(mine, EeeTaxiDriverEntry.id.in_(wanted[start:start + 500])):
            found[row.id] = row
    rows = [row_response(found[entry_id], drivers) for entry_id in wanted if entry_id in found]
    name = EXPORT_NAMES.get(section, "Entries")
    about = [("Page", name), ("Period", data.period or "Every date"), ("Filters", data.filters or "None"),
             ("Entries", str(len(rows))), ("Downloaded by", user.full_name or user.email),
             ("Downloaded at", now_ist().strftime("%d/%m/%Y %H:%M") + " IST")]
    content = entries_workbook(rows, section, about)
    filename = f"{name.replace(' ', '_')}_{now_ist().strftime('%Y-%m-%d')}.xlsx"
    return Response(content, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.post("", status_code=201)
def add_entry(data: str = Form(...), evidence: UploadFile | None = File(None), section: str = "",
              user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """A new debit or credit. It needs its evidence, a photo or a PDF."""
    entry, file = _entry(data), read_upload(evidence, "The evidence", "evidence")
    if file is None:
        raise HTTPException(400, "Attach the evidence: take a photo or upload a photo or PDF.")
    drivers = _drivers(db)
    row = EeeTaxiDriverEntry(source="manual", created_by=user.email)
    _, expense = _save(db, row, entry, file, drivers, user, section)
    # The driver's own login is told (app/services/eee_taxi_notifications.py).
    debit = row.amount_type == "Debit"
    notify(db, row.driver_id, "debit" if debit else "credit", f"{row.amount_type} of Rs {row.amount:,}: {row.reason}",
           f"Entered on {row.entry_at:%d %b %Y} at {row.branch}" + (f". {row.remarks}" if row.remarks else ""), row.id)
    db.commit()
    return {**row_response(row, drivers), "cash_out": links.how(expense)}


@router.put("/{entry_id}")
def change_entry(entry_id: str, data: str = Form(...), evidence: UploadFile | None = File(None), section: str = "",
                 user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """Change an entry; evidence sent with it replaces the one kept."""
    row, drivers = _row(db, entry_id), _drivers(db)
    stale, expense = _save(db, row, _entry(data), read_upload(evidence, "The evidence", "evidence"), drivers, user, section)
    db.commit()
    file_store.delete(stale)
    return {**row_response(row, drivers), "cash_out": links.how(expense)}


@router.delete("/{entry_id}", status_code=204)
def remove_entry(entry_id: str, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """Removes an entry. A Debited, Credited or Recoverable one only by an admin (the user, 16 Dec 2026); the
    submitted salary sheet it was on is kept as it was and does not move."""
    row = _row(db, entry_id)
    if status_of(row) != "open" and user.role != UserRole.ADMIN:
        raise HTTPException(400, f"{why_closed(row)}: it cannot be deleted. An admin can.")
    stale = proof_keys(row) + links.take_back(db, links.ADVANCE, row.id)   # its line of the Expense Book goes with it
    db.delete(row)
    db.commit()
    file_store.delete(stale)


@router.get("/{entry_id}/thumb")
def entry_thumb(entry_id: str, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """The small picture of an entry's photo for the list. The address carries ``?v=`` (the row's ``thumb``),
    which changes with the photo, so the phone keeps the picture and does not ask again."""
    row = _row(db, entry_id)
    try:
        small = proof_thumb(row) if row.proof_name else None
    except FileStoreError as exc:
        raise HTTPException(503, "The photo could not be read just now. Try again.") from exc
    if small is None:
        raise HTTPException(404, "This entry has no photo kept here.")
    return Response(small, media_type=THUMB_TYPE, headers=THUMB_HEADERS)


@router.get("/{entry_id}/evidence")
def entry_evidence(entry_id: str, inline: bool = False, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    row = _row(db, entry_id)
    if not row.proof_name:
        raise HTTPException(404, "This entry has no evidence kept here.")
    disposition = "inline" if inline else "attachment"
    return Response(proof_bytes(row), media_type=row.proof_type or "application/octet-stream", headers={
        "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(row.proof_name, safe='')}",
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


# ---- the debit credit master: read by everyone, changed by an admin ----

def _save_type(db: Session, code: str | None, data: TypeIn, admin: User) -> dict:
    try:
        row = save_type(db, code, data, admin.email)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return {"saved": type_response(row), "types": [type_response(line) for line in all_types(db)]}


@router.post("/types", status_code=201)
def add_type(data: TypeIn, admin: User = Depends(require_admin), db: Session = Depends(get_db, scope="function")):
    return _save_type(db, None, data, admin)


@router.put("/types/{code}")
def change_type(code: str, data: TypeIn, admin: User = Depends(require_admin), db: Session = Depends(get_db, scope="function")):
    return _save_type(db, code, data, admin)
