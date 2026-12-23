"""HR page: the attendance-based salary sheet and the month's attendance register, read from Truein."""
import calendar
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta

from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from loguru import logger
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.api.eee_taxi_documents import validate_file
from app.models import EeeTaxiSalaryMonth, User
from app.services import truein
from app.services.auth import require_admin, require_permission
from app.services.eee_taxi_salary_grants import adjust, adjustments_by_driver, grant, grants_by_driver, remove_adjustment, withdraw
from app.services.eee_taxi_attendance import attendance_register
from app.services.eee_taxi_challans import challans_by_driver, debits_by_driver
from app.services import eee_taxi_cash_pending as cash_pending
from app.services.eee_taxi_notifications import month_text, notify
from app.services.eee_taxi_driver_entries import entries_by_driver
from app.services.eee_taxi_files import proof_bytes, shrink_image, store_proof
from app.services import eee_taxi_salary_months as salary_months
from app.services.eee_taxi_driver_sync import sync_drivers, sync_if_stale
from app.services.eee_taxi_drivers import get_driver_rows
from app.services.eee_taxi_mis_query import IST_OFFSET, fare_by_driver, ist_today
from app.services.eee_taxi_punches import missed_punch_outs
from app.services.eee_taxi_salary import XLSX_MEDIA_TYPE, salary_sheet, salary_workbook
from app.utils.clock import utcnow

router = APIRouter(prefix="/api/eee-taxi/hr", tags=["eee-taxi"])
# Salaries are not for everyone who bills EEE-Taxi trips: the HR page has its own tick on the Users page.
_hr_user = require_permission("eee_hr")


def _day(text: str, label: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise HTTPException(400, f"The {label} date is not a date.") from None


def _missed(start: date, end: date, today: date) -> dict[str, list[dict]] | None:
    """Missed punch-outs for the dates; None when the punch log cannot be read (the salary sheet still comes)."""
    # The day after is read as well: a night shift's Out falls there.
    read_to = min(end + timedelta(days=1), today)
    try:
        punches = truein.fetch_punch_log(datetime.combine(start, time.min), datetime.combine(read_to, time(23, 59, 59)))
    except truein.TrueinError as exc:
        logger.warning("Truein punch log not read for {} to {}: {}", start, end, exc)
        return None
    return missed_punch_outs(punches, start, end, utcnow() + IST_OFFSET)


def _revenue(db: Session, start: date, end: date) -> dict[str, dict] | None:
    """Each driver's Trip Fare in the MIS for the dates; None when it cannot be read (the sheet still comes)."""
    try:
        return fare_by_driver(db, start, end)
    except SQLAlchemyError as exc:
        db.rollback()
        logger.warning("MIS trip fares not read for {} to {}: {}", start, end, exc)
        return None


def _challans(db: Session, start: date, end: date) -> dict[str, list[dict]] | None:
    """Each driver's challans debited in the month of the dates, for the quality incentive; None when the
    register cannot be read."""
    try:
        return challans_by_driver(db, start.isoformat()[:7])
    except SQLAlchemyError as exc:
        db.rollback()
        logger.warning("Challan register not read for {} to {}: {}", start, end, exc)
        return None


MAX_PROOF_BYTES = 5 * 1024 * 1024


def _debits(db: Session, month: str) -> dict[str, list[dict]]:
    try:
        return debits_by_driver(db, month)
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(503, "The challan register could not be read, so the challans to debit are not known. Try again.") from exc


def _entries(db: Session, month: str) -> dict[str, list[dict]]:
    """The month's debit credit entries (Operations), for the sheet's Debit and Credit columns."""
    try:
        cash_pending.sync(db, month)   # the cash pending worked out from the MIS, from December 2026 on
        return entries_by_driver(db, month)
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(503, "The driver debits and credits could not be read, so the pay is not known. Try again.") from exc


def _locked(db: Session, start_text: str) -> dict | None:
    """The submitted salary of the month the dates are in: it no longer follows Truein."""
    record = salary_months.submitted(db, _day(start_text, "From").isoformat()[:7])
    return {**record.sheet, "submission": salary_months.info(record)} if record else None


def _sheet(db: Session, start_text: str, end_text: str) -> dict:
    locked = _locked(db, start_text)
    if locked:
        return locked
    start, end, today = _day(start_text, "From"), _day(end_text, "To"), ist_today()
    if start > today:
        raise HTTPException(400, "The From date is in the future: there is no attendance yet.")
    if end < start:
        raise HTTPException(400, "The From date is after the To date.")
    if (start.year, start.month) != (end.year, end.month):
        raise HTTPException(400, "Pick dates inside one month: salary is worked out month by month.")
    end = min(end, today)
    if not truein.has_timesheet_keys():
        raise HTTPException(503, "The Truein attendance keys are not set on the server, so attendance cannot be read.")
    sync_if_stale(db)
    drivers = get_driver_rows(db)
    if truein.is_configured() and drivers and not any(driver.shift for driver in drivers):
        # The master was last copied before shifts and gender were kept: copy it again now.
        sync_drivers(db)
        drivers = get_driver_rows(db)
    try:
        summary, shifts = truein.fetch_timesheet_summary(start, end), truein.fetch_shifts()
    except truein.TrueinError as exc:
        raise HTTPException(502, f"Attendance could not be read from Truein. {exc}") from exc
    sheet = salary_sheet(summary, drivers, shifts, start, end, today, _missed(start, end, today), _revenue(db, start, end),
                         _challans(db, start, end), _debits(db, start.isoformat()[:7]), _entries(db, start.isoformat()[:7]),
                         grants_by_driver(db, start.isoformat()[:7]), adjustments_by_driver(db, start.isoformat()[:7]))
    # A whole month that is over can be submitted: its salary is then kept as it is now.
    return {**sheet, "submission": None, "can_submit": sheet["full_month"] and end < today}


@router.get("/salary")
def salary(start: str = Query(alias="from"), end: str = Query(alias="to"),
           _: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    return _sheet(db, start, end)


@router.get("/salary/export")
def salary_export(start: str = Query(alias="from"), end: str = Query(alias="to"),
                  _: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    sheet = _sheet(db, start, end)
    filename = f"Salary_{sheet['from']}_to_{sheet['to']}.xlsx"
    return Response(salary_workbook(sheet), media_type=XLSX_MEDIA_TYPE,
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.post("/salary/submit")
def submit_salary(month: str = Form(...), proof: UploadFile = File(...), user: User = Depends(_hr_user),
                  db: Session = Depends(get_db, scope="function")):
    """Submit a month's salary, with the proof of payment. Its sheet is kept as it is now, the month's challans
    are marked debited from the drivers and its debit credit entries Debited or Credited."""
    try:
        first = date.fromisoformat(month + "-01")
    except ValueError:
        raise HTTPException(400, "The month is not a month.") from None
    last = first.replace(day=calendar.monthrange(first.year, first.month)[1])
    if last >= ist_today():
        raise HTTPException(400, "A month can be submitted only once it is over.")
    if salary_months.submitted(db, month):
        raise HTTPException(409, "This month's salary is already submitted.")
    data = proof.file.read(MAX_PROOF_BYTES + 1)
    if not data:
        raise HTTPException(400, "Attach the proof of payment: a PDF or a photo.")
    if len(data) > MAX_PROOF_BYTES:
        raise HTTPException(413, "The proof of payment must be 5 MB or smaller.")
    content_type, suffix = validate_file(data)
    if content_type != "application/pdf":
        data, content_type, suffix = shrink_image(data, content_type, suffix)
    sheet = _sheet(db, first.isoformat(), last.isoformat())
    if sheet.get("submission") or not sheet.get("full_month"):
        raise HTTPException(409, "This month's salary cannot be submitted now. Get the data again.")
    name = "".join(ch for ch in (proof.filename or "").replace("\\", "/").split("/")[-1] if ord(ch) >= 32).strip()
    stem = name.rsplit(".", 1)[0] if "." in name else name
    record = EeeTaxiSalaryMonth(id=uuid.uuid4().hex, month=month, submitted_by=user.email, submitted_at=utcnow(),
                                proof_name=(stem or f"salary-payment-{month}")[:200] + suffix, proof_type=content_type)
    store_proof(record, "salary", data, content_type, suffix)
    debited, settled, to_recover = salary_months.submit(db, record, sheet)
    # Each paid driver's own login is told his slip is ready (app/services/eee_taxi_notifications.py).
    for row in sheet["rows"]:
        if row.get("net_pay") is not None and row.get("truein_id"):
            notify(db, row["truein_id"], "salary", f"Your salary slip for {month_text(month)} is ready",
                   f"Net pay Rs {int(row['net_pay'] or 0):,}", record.id)
    db.commit()
    return {**record.sheet, "submission": salary_months.info(record), "challans_debited": debited, "entries_settled": settled,
            "entries_recoverable": to_recover}


class GrantIn(BaseModel):
    month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    truein_id: str = Field(min_length=1, max_length=40)
    remark: str = Field(default="", max_length=500)


def _open_month(db: Session, month: str) -> None:
    """A grant is for a whole month that is over and not submitted."""
    first = date.fromisoformat(month + "-01")
    if first.replace(day=calendar.monthrange(first.year, first.month)[1]) >= ist_today():
        raise HTTPException(400, "The attendance incentive is decided on the whole month: grant it once the month is over.")
    if salary_months.submitted(db, month):
        raise HTTPException(409, "This month's salary is submitted: an admin reopens it before a grant can change.")


@router.post("/salary/grants")
def grant_incentive(body: GrantIn, user: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    """HR grants a driver the month's attendance incentive he fell short of, with a remark (HR's judgment)."""
    _open_month(db, body.month)
    try:
        grant(db, body.month, body.truein_id, body.remark, user.email)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return {"ok": True}


@router.post("/salary/grants/withdraw")
def withdraw_grant(body: GrantIn, _: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    _open_month(db, body.month)
    if not withdraw(db, body.month, body.truein_id):
        raise HTTPException(404, "There is no grant for this driver in this month.")
    db.commit()
    return {"ok": True}


class AdjustmentIn(BaseModel):
    month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    truein_id: str = Field(min_length=1, max_length=40)
    amount: int = 0
    remark: str = Field(default="", max_length=500)


@router.post("/salary/adjustments")
def adjust_salary(body: AdjustmentIn, user: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    """HR adjusts a driver's final salary for the month: plus or minus rupees on the Net pay, with a remark."""
    _open_month(db, body.month)
    try:
        adjust(db, body.month, body.truein_id, body.amount, body.remark, user.email)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return {"ok": True}


@router.post("/salary/adjustments/remove")
def remove_salary_adjustment(body: AdjustmentIn, _: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    _open_month(db, body.month)
    if not remove_adjustment(db, body.month, body.truein_id):
        raise HTTPException(404, "There is no adjustment for this driver in this month.")
    db.commit()
    return {"ok": True}


class ReopenIn(BaseModel):
    month: str = Field(min_length=7, max_length=7)
    reason: str = Field(min_length=3, max_length=255)


@router.post("/salary/reopen")
def reopen_salary(body: ReopenIn, admin: User = Depends(require_admin), db: Session = Depends(get_db, scope="function")):
    """Admin only: reopen a submitted month. Its challans and debit credit entries go back to not debited and HR
    submits it again."""
    record = salary_months.submitted(db, body.month)
    if record is None:
        raise HTTPException(404, "This month's salary is not submitted.")
    given_back, entries_back = salary_months.reopen(db, record, " ".join(body.reason.split()), admin.email)
    db.commit()
    return {"month": body.month, "challans_given_back": given_back, "entries_given_back": entries_back}


@router.get("/salary/submissions/{submission_id}/proof")
def salary_proof(submission_id: str, inline: bool = False, _: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    record = db.get(EeeTaxiSalaryMonth, submission_id)
    if record is None or not record.proof_name:
        raise HTTPException(404, "No proof of payment.")
    disposition = "inline" if inline else "attachment"
    return Response(proof_bytes(record), media_type=record.proof_type or "application/octet-stream", headers={
        "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(record.proof_name, safe='')}",
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


def _punches_around(start: date, read_to: date, today: date) -> list[dict] | None:
    """The punch log from the day before to the day after (night shifts cross midnight); None when it cannot be read."""
    try:
        return truein.fetch_punch_log(datetime.combine(start - timedelta(days=1), time.min),
                                      datetime.combine(min(read_to + timedelta(days=1), today), time(23, 59, 59)))
    except truein.TrueinError as exc:
        logger.warning("Truein punch log not read for the register from {}: {}", start, exc)
        return None


def _dashboard_url() -> str:
    url = settings.truein_dashboard_url.strip()
    return url if re.match(r"https?://", url) else "https://dashboard.truein.com/account/login"


@router.get("/attendance")
def attendance(month: str = Query(), _: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    found = re.fullmatch(r"(\d{4})-(\d{2})", month.strip())
    if not found or not 1 <= int(found.group(2)) <= 12 or int(found.group(1)) < 2000:
        raise HTTPException(400, "Pick a month.")
    start, today = date(int(found.group(1)), int(found.group(2)), 1), ist_today()
    if start > today:
        raise HTTPException(400, "That month has not begun: there is no attendance yet.")
    if not truein.has_timesheet_keys():
        raise HTTPException(503, "The Truein attendance keys are not set on the server, so attendance cannot be read.")
    read_to = min(start.replace(day=calendar.monthrange(start.year, start.month)[1]), today)
    sync_if_stale(db)
    drivers = get_driver_rows(db)
    # The punch log is read alongside the days: together they take a few seconds, one after the other twice that.
    with ThreadPoolExecutor(1) as pool:
        log = pool.submit(_punches_around, start, read_to, today)
        try:
            daily = truein.fetch_daily_summaries(start, read_to)
        except truein.TrueinError as exc:
            raise HTTPException(502, f"Attendance could not be read from Truein. {exc}") from exc
        punches = log.result()
    register = attendance_register(daily, punches, drivers, start, today, utcnow() + IST_OFFSET)
    return {**register, "truein_url": _dashboard_url()}
