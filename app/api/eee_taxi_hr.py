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
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.api.uploads import MAX_BYTES, need_upload
from app.models import EeeTaxiSalaryMonth, EeeTaxiSalaryPayment, User
from app.services import truein
from app.services.auth import require_admin, require_permission
from app.services import eee_taxi_salary_payments as payments
from app.services.eee_taxi_salary_grants import adjust, grant, hold, release, remove_adjustment, set_department, withdraw
from app.services.eee_taxi_attendance import attendance_register
from app.services.eee_taxi_notifications import month_text, notify
from app.services.eee_taxi_files import proof_bytes, proof_keys
from app.services import file_store
from app.services import eee_taxi_salary_live as salary_live
from app.services import eee_taxi_salary_months as salary_months
from app.services.eee_taxi_drivers import get_driver_rows
from app.services.eee_taxi_mis_query import IST_OFFSET, ist_today
from app.services.eee_taxi_salary import XLSX_MEDIA_TYPE, salary_workbook
from app.utils.clock import utcnow

router = APIRouter(prefix="/api/eee-taxi/hr", tags=["eee-taxi"])
# Salaries are not for everyone who bills EEE-Taxi trips: the HR page has its own tick on the Users page.
_hr_user = require_permission("eee_hr")


def _day(text: str, label: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise HTTPException(400, f"The {label} date is not a date.") from None


def _sheet(db: Session, start_text: str, end_text: str) -> dict:
    """The salary sheet of the dates (``eee_taxi_salary_live``, which a driver's dashboard reads as well), or why there is none."""
    try:
        return salary_live.sheet(db, _day(start_text, "From"), _day(end_text, "To"))
    except salary_live.SheetUnread as exc:
        raise HTTPException(exc.status, str(exc)) from exc


@router.get("/salary")
def salary(start: str = Query(alias="from"), end: str = Query(alias="to"),
           _: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    sheet = _sheet(db, start, end)
    return {**sheet, "dues": payments.dues_elsewhere(db, sheet["from"][:7])}


@router.get("/salary/export")
def salary_export(start: str = Query(alias="from"), end: str = Query(alias="to"),
                  _: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    sheet = _sheet(db, start, end)
    filename = f"Salary_{sheet['from']}_to_{sheet['to']}.xlsx"
    return Response(salary_workbook(sheet), media_type=XLSX_MEDIA_TYPE,
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


def _to_submit(db: Session, month: str, paid: UploadFile | None) -> dict:
    """The month's sheet settled with what HR paid (``payments.settle``), or why it cannot be submitted."""
    try:
        first = date.fromisoformat(month + "-01")
    except ValueError:
        raise HTTPException(400, "The month is not a month.") from None
    last = first.replace(day=calendar.monthrange(first.year, first.month)[1])
    if last >= ist_today():
        raise HTTPException(400, "A month can be submitted only once it is over.")
    if salary_months.submitted(db, month):
        raise HTTPException(409, "This month's salary is already submitted.")
    data = paid.file.read(MAX_BYTES + 1) if paid is not None else b""
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "The salary sheet is too big.")
    try:
        told = payments.read_paid_sheet(data) if data else None
    except payments.NotReadable as exc:
        raise HTTPException(400, str(exc)) from exc
    sheet = _sheet(db, first.isoformat(), last.isoformat())
    if sheet.get("submission") or not sheet.get("full_month"):
        raise HTTPException(409, "This month's salary cannot be submitted now. Get the data again.")
    return payments.settle(sheet, told, payments.payments_by_driver(db, month))


@router.post("/salary/submit/check")
def check_submission(month: str = Form(...), paid: UploadFile | None = File(None), _: User = Depends(_hr_user),
                     db: Session = Depends(get_db, scope="function")):
    """What submitting would do: who is paid less than the Net pay, who is left owing, and what is wrong with HR's sheet.
    Nothing is saved."""
    settled = _to_submit(db, month, paid)
    return {key: value for key, value in settled.items() if key != "sheet"}


@router.post("/salary/submit")
def submit_salary(month: str = Form(...), proof: UploadFile = File(...), paid: UploadFile | None = File(None),
                  checked: int | None = Form(None), user: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    """Submit a month's salary, with the proof of payment and, when somebody was not paid their Net pay, HR's sheet with Salary
    Paid. Its sheet is kept as it is now, the month's challans are marked debited from the drivers and its debit credit
    entries Debited or Credited. ``checked``: the Net pay HR saw in the check, so a figure moved since is not submitted unseen."""
    settled = _to_submit(db, month, paid)
    if settled["problems"]:
        raise HTTPException(422, " ".join(settled["problems"]))
    sheet = settled["sheet"]
    if checked is not None and checked != sheet["totals"]["net_pay"]:
        raise HTTPException(409, f"The Net pay has changed since it was checked: {sheet['totals']['net_pay']:,} now, {checked:,} then. Check it again.")
    kept = need_upload(proof, "Attach the proof of payment: a PDF or a photo.", what="The proof of payment", fallback=f"salary-payment-{month}")
    record = EeeTaxiSalaryMonth(id=uuid.uuid4().hex, month=month, submitted_by=user.email, submitted_at=utcnow())
    kept.store(record, "salary")
    debited, settled_entries, to_recover = salary_months.submit(db, record, sheet)
    # Each paid driver's own login is told his slip is ready (app/services/eee_taxi_notifications.py).
    for row in sheet["rows"]:
        if row.get("truein_id") and (row.get("net_pay") or row.get("total")):
            notify(db, row["truein_id"], "salary", f"Your salary slip for {month_text(month)} is ready", payments.paid_note(row), record.id)
    db.commit()
    return {**payments.kept_sheet(db, record), "submission": salary_months.info(record), "challans_debited": debited, "entries_settled": settled_entries,
            "entries_recoverable": to_recover}


@router.post("/salary/payments")
def pay_due(month: str = Form(...), truein_id: str = Form(...), amount: int = Form(...), paid_on: date = Form(...), remark: str = Form("", max_length=500),
            proof: UploadFile = File(...), user: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    """Pay a driver what was still due of a submitted month, or part of it: the date it was paid on and its proof."""
    kept = need_upload(proof, "Attach the proof of payment: a PDF or a photo.", what="The proof of payment", fallback=f"salary-due-{month}")
    record = payments.held(db, month)
    if record is None:
        raise HTTPException(409, "This month's salary is not submitted: what is due is paid after it is.")
    try:
        made = payments.pay(db, record, truein_id, amount, paid_on, remark, user.email, ist_today())
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    kept.store(made, "salary")
    left = payments.count_dues(db, record)
    notify(db, made.truein_id, "salary", f"Rs {amount:,} of your {month_text(month)} salary is paid", f"Paid on {paid_on.day} {paid_on:%b %Y}", record.id)
    db.commit()
    return {"id": made.id, "month": month, "name": made.driver_name, "amount": amount, "due_total": left}


@router.delete("/salary/payments/{payment_id}")
def delete_payment(payment_id: str, user: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    """A payment entered by mistake: the amount is due again."""
    made = db.get(EeeTaxiSalaryPayment, payment_id)
    if made is None:
        raise HTTPException(404, "This payment is already deleted.")
    record, keys = payments.held(db, made.month), proof_keys(made)
    logger.info("Salary payment {} of {} for {} deleted by {}", made.id, made.truein_id, made.month, user.email)
    db.delete(made)
    if record is not None:
        payments.count_dues(db, record)
    db.commit()
    file_store.delete(keys)
    return {"ok": True}


@router.get("/salary/payments/{payment_id}/proof")
def payment_proof(payment_id: str, _: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    return _proof(db.get(EeeTaxiSalaryPayment, payment_id), inline=True)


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


@router.post("/salary/holds")
def hold_salary(body: AdjustmentIn, user: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    """Hold rupees of a driver's Net pay for the month: once it is submitted they stay due, and are paid any day after."""
    _open_month(db, body.month)
    try:
        hold(db, body.month, body.truein_id, body.amount, body.remark, user.email)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return {"ok": True}


@router.post("/salary/holds/release")
def release_salary(body: AdjustmentIn, _: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    _open_month(db, body.month)
    if not release(db, body.month, body.truein_id):
        raise HTTPException(404, "Nothing is on hold for this driver in this month.")
    db.commit()
    return {"ok": True}


class DepartmentIn(BaseModel):
    month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    truein_id: str = Field(min_length=1, max_length=40)
    department: str = Field(default="", max_length=60)   # empty: as Truein has it


@router.post("/salary/department")
def department_that_month(body: DepartmentIn, user: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    """The department a driver had in the month, when Truein has moved them since: the month's pay goes by it."""
    _open_month(db, body.month)
    set_department(db, body.month, body.truein_id, body.department, user.email)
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
    try:
        given_back, entries_back = salary_months.reopen(db, record, " ".join(body.reason.split()), admin.email)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    db.commit()
    return {"month": body.month, "challans_given_back": given_back, "entries_given_back": entries_back}


@router.get("/salary/submissions/{submission_id}/proof")
def salary_proof(submission_id: str, inline: bool = False, _: User = Depends(_hr_user), db: Session = Depends(get_db, scope="function")):
    return _proof(db.get(EeeTaxiSalaryMonth, submission_id), inline)


def _proof(record: EeeTaxiSalaryMonth | EeeTaxiSalaryPayment | None, inline: bool) -> Response:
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
