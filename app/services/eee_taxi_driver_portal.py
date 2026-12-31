"""A driver's own pages (the user, 15 Dec 2026): what the app shows a driver signed in with his own login.

He sees **his own rows only**: the cash collections recorded for him, every debit and credit against him (with
the evidence), his **salary slip of a submitted month only** (never the running salary: "we are not showing the
driver his running salary, only when salary is submitted"), the uniform and kit issued to him, his cash pending,
and his notifications. Everything here is read; a driver changes nothing but his password.
"""
from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import date, datetime, time, timedelta

from loguru import logger
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models import EeeTaxiAssetDoc, EeeTaxiAssetLine, EeeTaxiCashCollection, EeeTaxiCashFile, EeeTaxiDriverEntry, EeeTaxiSalaryMonth
from app.services import eee_taxi_app_attendance as app_attendance
from app.services import eee_taxi_driver_locations as locations
from app.services import eee_taxi_notifications as notes
from app.services import truein
from app.services.eee_taxi_assets import ISSUE, _items, doc_response
from app.services.eee_taxi_cash_collection import row_response as collection_response
from app.services.eee_taxi_driver_entries import CASH, CASH_LINES, OPEN, RECOVERABLE, drivers_by_id, row_response as entry_response, status_of
from app.services.eee_taxi_driver_sync import IST_OFFSET, attendance_today
from app.services.eee_taxi_drivers import DriverRow, get_driver_rows
from app.services.eee_taxi_hiring import photo_ids
from app.services.eee_taxi_mis import id_key
from app.services.eee_taxi_mis_query import fare_by_driver, ist_today, trips_of_driver
from app.services.eee_taxi_punches import missed_punch_outs, punch_days
from app.services.eee_taxi_rental import record_of, summary as rental_summary
from app.services.eee_taxi_salary import EXCEL_COLUMNS as COLUMNS, _hours_worked, salary_sheet
from app.services.eee_taxi_salary_grants import departments_by_driver, grants_by_driver
from app.services.eee_taxi_salary_months import SUBMITTED
from app.services.eee_taxi_salary_payments import kept_sheet
from app.utils.clock import utcnow

MAX_ROWS = 500
# What is sent of the incentives: the word only. The amount is pay, and a driver sees pay on a submitted slip.
INCENTIVE_STATUS = (("attendance", "incentive_status"), ("quality", "quality_status"),
                    ("senior", "senior_status"), ("top", "top_status"))
# The slip shows the sheet's columns a driver should read, in the sheet's order; the notes for HR are left out.
SLIP_SKIP = {"to_check", "missed_punch_days", "incentive_grant_text", "adjustment_text", "top_note", "mis_trips", "share_percent",
             "challan_debit_list", "debit_list", "salary_advance_list", "maintenance_debit_list", "uniform_debit_list", "arrear_list",
             "credit_list", "debit_penalty", "debit_operation_advance", "paid_remark", "hold", "hold_text", "to_pay"}


def driver_of(db: Session, user) -> DriverRow | None:
    """The driver of the master this account is (by its driver_id, a Truein ID)."""
    key = id_key(getattr(user, "driver_id", "") or "")
    return drivers_by_id(get_driver_rows(db)).get(key) if key else None


def home(db: Session, driver: DriverRow) -> dict:
    """The driver's home: who he is, today's punch and **today's duties**, how the month is going, where his
    money stands, what he holds, where his phone last was, and his notifications. Nothing of the running
    salary: his last **submitted** slip only, and the incentives as a word, never an amount."""
    key = id_key(driver.truein_id)
    record = record_of(db, key)
    slips = salary_months(db, driver)
    owed, cash = entries(db, driver)["totals"], cash_pending(db, driver)
    kit = assets(db, driver)["pieces"]
    today = ist_today()
    mine = fare_by_driver(db, today.replace(day=1), today).get(key) or {}
    return {"driver": {"name": driver.name, "truein_id": driver.truein_id, "department": driver.department, "branch": driver.branch,
                       "status": driver.status, "mobile": driver.mobile, "photo": photo_ids(db).get(key),
                       "designation": driver.designation, "category": driver.category, "shift": driver.shift,
                       "date_of_joining": driver.date_of_joining, "dl_number": driver.dl_number, "dl_expiry": driver.dl_expiry,
                       "cab": record.vehicle_no if record else None, "deposit_held": rental_summary(record)["held"] if record else 0},
            "today": {"date": today.isoformat(), **(attendance_today(db).get(key) or {"in": "", "out": ""})},
            # His punch in this app today, run beside Truein's (eee_taxi_app_attendance).
            "app_today": app_attendance.today_of(db, driver),
            # His duties of today, newest booking last, as the MIS has them (eee_taxi_mis_query.trips_of_driver).
            "trips_today": trips_of_driver(db, key, today),
            # What he earned the company this month: Trip Fare of his corporate trips and his Uber and Rapido
            # days, the same figure the senior and the top revenue incentives are decided on.
            "month": {"revenue": mine.get("fare", 0), "trips": mine.get("trips", 0),
                      "from": today.replace(day=1).isoformat(), "to": today.isoformat()},
            "money": {"cash_pending": cash["total"], "cash_recoverable": cash["recoverable"], "open_debit": owed["open_debit"],
                      "open_credit": owed["open_credit"], "recoverable": owed["recoverable"]},
            "last_slip": slips[0] if slips else None,
            "kit_pieces": sum(count for _, count in kit),
            "location": locations.of(db, driver.truein_id),
            "unseen": notes.unseen(db, key), "notifications": notes.for_driver(db, key)}


# ---- attendance: this month and last month, read live from Truein ----

def month_attendance(driver: DriverRow, summary: list[dict], shifts: list[dict], start: date, end: date, today: date,
                     missed: list[dict], days: dict[date, dict], db: Session | None = None) -> dict:
    """One month as the salary sheet counts it (``salary_sheet`` on this one driver: the days to work, the hours
    owed, the overtime), with a cell a day from the punch log. No pay figure leaves here."""
    key = id_key(driver.truein_id)
    mine = [row for row in summary if id_key(str(row.get("emp_id") or "")) == key]
    if not mine:   # no punch this month yet: the sheet still says the days to work and the hours of his category
        mine = [{"emp_id": driver.truein_id, "name": driver.name, "present_days": 0, "absent_days": 0, "worked_hours": "0:00",
                 "category": driver.category, "department": driver.department}]
    # HR's grant of the attendance incentive and the department set for that month are the sheet's own: without them
    # this read "Not earned" for a driver the Salary page said was granted it.
    month = start.isoformat()[:7]
    sheet = salary_sheet(mine, [driver], shifts, start, end, today, {key: missed},
                         grants=grants_by_driver(db, month) if db is not None else None,
                         departments=departments_by_driver(db, month) if db is not None else None)
    row = sheet["rows"][0]
    cells = []
    for n in range(calendar.monthrange(start.year, start.month)[1]):
        day = start + timedelta(days=n)
        punch = days.get(day) or {}
        if day > today:
            state = "future"
        elif punch.get("state"):
            state = punch["state"]
        else:
            state = "today" if day == today else "none"
        cells.append({"date": day.isoformat(), "in": punch.get("in", ""), "out": punch.get("out", ""), "state": state})
    # Where each incentive stands, in the sheet's own words ("Earned", "Not earned", "Full month needed"):
    # the rule is the salary sheet's, so the driver and HR can never read two different answers.
    standing = {name: row.get(key_) or "" for name, key_ in INCENTIVE_STATUS}
    return {"incentives": standing,
            "month": start.isoformat()[:7], "month_text": notes.month_text(start.isoformat()[:7]), "from": start.isoformat(),
            "to": end.isoformat(), "full": sheet["full_month"], "present": row["present_days"] or 0, "absent": row["absent_days"] or 0,
            "days_to_work": row["target_days"], "days_so_far": row["days_in_range"], "shift_hours": row["shift_hours"],
            "weekly_offs": row["weekly_offs"], "hours_worked": float(_hours_worked(row["worked_hours"])),
            "hours_due": row["hours_due"], "ot_hours": row["ot_hours"] or 0, "missed": missed, "days": cells}


def attendance(db: Session, driver: DriverRow) -> dict:
    """This month so far and last month, from Truein: days present against the days to work, hours, overtime,
    missed punch-outs, and a cell a day. ``available`` is False, with the reason, when Truein cannot be read."""
    today = ist_today()
    this_start = today.replace(day=1)
    last_end = this_start - timedelta(days=1)
    last_start = last_end.replace(day=1)
    if not truein.has_timesheet_keys():
        return {"available": False, "reason": "Attendance is not connected to Truein on this server.", "months": []}
    key = id_key(driver.truein_id)
    try:
        shifts = truein.fetch_shifts()
        this_month = truein.fetch_timesheet_summary(this_start, today)
        last_month = truein.fetch_timesheet_summary(last_start, last_end)
        # The punch log is read from the day before last month to tonight, so a night shift's Out is seen.
        punches = truein.fetch_punch_log(datetime.combine(last_start - timedelta(days=1), time.min), datetime.combine(today, time(23, 59, 59)))
    except truein.TrueinError as exc:
        logger.warning("Truein not read for the driver's home of {}: {}", driver.truein_id, exc)
        return {"available": False, "reason": "Truein did not answer just now. Pull down to try again.", "months": []}
    now = utcnow() + IST_OFFSET
    missed = missed_punch_outs(punches, last_start, today, now).get(key, [])
    days = punch_days(punches, last_start, today, now).get(key, {})
    return {"available": True, "reason": "", "months": [
        month_attendance(driver, this_month, shifts, this_start, today, today, [m for m in missed if m["date"] >= this_start.isoformat()], days, db),
        month_attendance(driver, last_month, shifts, last_start, last_end, today, [m for m in missed if m["date"] < this_start.isoformat()], days, db)]}


def collections(db: Session, driver: DriverRow, month: str = "") -> dict:
    key = id_key(driver.truein_id)
    drivers = drivers_by_id(get_driver_rows(db))
    query = db.query(EeeTaxiCashCollection).filter(EeeTaxiCashCollection.driver_id.in_([driver.truein_id, key]))
    rows = [row for row in query.order_by(EeeTaxiCashCollection.collected_at.desc()).limit(MAX_ROWS)
            if not month or row.collected_at.strftime("%Y-%m") == month]
    files: dict[str, list] = defaultdict(list)
    for file in db.query(EeeTaxiCashFile).filter(EeeTaxiCashFile.collection_id.in_([row.id for row in rows] or [""])):
        files[file.collection_id].append(file)
    shown = [collection_response(row, files.get(row.id, []), drivers) for row in rows]
    return {"rows": shown, "months": sorted({row.collected_at.strftime("%Y-%m") for row in query}, reverse=True),
            "totals": {"cash": sum(row["cash"] for row in shown), "online": sum(row["online"] for row in shown), "rows": len(shown)}}


def entries(db: Session, driver: DriverRow) -> dict:
    """The debits and credits against the driver (penalties, advances, maintenance, uniform), newest first, with where each
    stands with the salary. Cash pending is not among them: it has a card and a page of its own (the user, 28 Dec 2026)."""
    key = id_key(driver.truein_id)
    drivers = drivers_by_id(get_driver_rows(db))
    rows = (db.query(EeeTaxiDriverEntry).filter(EeeTaxiDriverEntry.driver_id.in_([driver.truein_id, key]),
                                                or_(EeeTaxiDriverEntry.section.is_(None), EeeTaxiDriverEntry.section != CASH))
            .order_by(EeeTaxiDriverEntry.entry_at.desc(), EeeTaxiDriverEntry.created_at.desc()).limit(MAX_ROWS).all())
    shown = [entry_response(row, drivers) for row in rows]
    totals = {"open_debit": 0, "open_credit": 0, "recoverable": 0, "settled_debit": 0, "settled_credit": 0}
    for row in rows:
        state = status_of(row)
        debit = row.amount_type == "Debit"
        if state == RECOVERABLE:
            totals["recoverable"] += row.amount if debit else -row.amount
        elif state == OPEN:
            totals["open_debit" if debit else "open_credit"] += row.amount
        else:
            totals["settled_debit" if debit else "settled_credit"] += row.amount
    return {"rows": shown, "totals": totals}


def cash_pending(db: Session, driver: DriverRow) -> dict:
    """The driver's cash pending entries (MMT, Uber, Rapido): what no salary has taken yet, and what is to be recovered."""
    key = id_key(driver.truein_id)
    drivers = drivers_by_id(get_driver_rows(db))
    rows = (db.query(EeeTaxiDriverEntry).filter(EeeTaxiDriverEntry.section == CASH, EeeTaxiDriverEntry.driver_id.in_([driver.truein_id, key]))
            .order_by(EeeTaxiDriverEntry.entry_at.desc()).limit(MAX_ROWS).all())
    by_platform = {name: 0 for name in CASH_LINES.values()}
    for row in rows:
        if status_of(row) == OPEN and row.reason in by_platform:
            by_platform[row.reason] += row.amount if row.amount_type == "Debit" else -row.amount
    recoverable = sum(row.amount if row.amount_type == "Debit" else -row.amount for row in rows if status_of(row) == RECOVERABLE)
    return {"rows": [entry_response(row, drivers) for row in rows], "pending": by_platform, "total": sum(by_platform.values()), "recoverable": recoverable}


def salary_months(db: Session, driver: DriverRow) -> list[dict]:
    """The months whose salary is submitted and has a row for this driver: the only salary a driver sees."""
    key = id_key(driver.truein_id)
    found = []
    for record in db.query(EeeTaxiSalaryMonth).filter(EeeTaxiSalaryMonth.status == SUBMITTED).order_by(EeeTaxiSalaryMonth.month.desc()):
        row = next((r for r in (record.sheet or {}).get("rows", []) if id_key(r.get("truein_id", "")) == key), None)
        if row is None or row.get("net_pay") is None:
            continue
        found.append({"month": record.month, "month_text": notes.month_text(record.month), "net_pay": row.get("net_pay"),
                      "total": row.get("total"), "days_present": row.get("present_days"),
                      "submitted_at": record.submitted_at.isoformat(timespec="minutes") + "Z"})
    return found


def salary_row(db: Session, driver: DriverRow, month: str) -> dict | None:
    """This driver's line of a submitted month's sheet, or None when the month is not submitted, he is
    not on it, or he had no pay from us. The on-screen slip and the PDF read the same one."""
    key = id_key(driver.truein_id)
    record = db.query(EeeTaxiSalaryMonth).filter(EeeTaxiSalaryMonth.month == month,
                                                 EeeTaxiSalaryMonth.status == SUBMITTED).first()
    if record is None:
        return None
    row = next((r for r in kept_sheet(db, record).get("rows", []) if id_key(r.get("truein_id", "")) == key), None)
    return None if row is None or row.get("net_pay") is None else row


def salary_slip(db: Session, driver: DriverRow, month: str) -> dict | None:
    record = db.query(EeeTaxiSalaryMonth).filter(EeeTaxiSalaryMonth.month == month, EeeTaxiSalaryMonth.status == SUBMITTED).first()
    row = salary_row(db, driver, month)
    if record is None or row is None:
        return None
    lines = []
    for field, label in COLUMNS:
        if field in SLIP_SKIP or field in ("name", "truein_id", "driver_mobile", "mobile"):
            continue
        value = row.get(field)
        if value in (None, "", 0, "0", [], {}):
            continue
        lines.append({"label": label, "value": value if isinstance(value, (int, float, str)) else str(value)})
    return {"month": month, "month_text": notes.month_text(month), "submitted_at": record.submitted_at.isoformat(timespec="minutes") + "Z",
            "net_pay": row.get("net_pay"), "lines": lines}


def assets(db: Session, driver: DriverRow) -> dict:
    """The uniform and kit issued to the driver, AppSheet's history included, newest first."""
    key = id_key(driver.truein_id)
    docs = (db.query(EeeTaxiAssetDoc).filter(EeeTaxiAssetDoc.kind == ISSUE, EeeTaxiAssetDoc.driver_id.in_([driver.truein_id, key]))
            .order_by(EeeTaxiAssetDoc.doc_date.desc(), EeeTaxiAssetDoc.created_at.desc()).limit(MAX_ROWS).all())
    lines: dict[str, list[EeeTaxiAssetLine]] = defaultdict(list)
    for line in db.query(EeeTaxiAssetLine).filter(EeeTaxiAssetLine.doc_id.in_([doc.id for doc in docs] or [""])):
        lines[line.doc_id].append(line)
    items = _items(db)
    drivers = drivers_by_id(get_driver_rows(db))
    shown = [doc_response(doc, lines[doc.id], items, drivers) for doc in docs]
    pieces: dict[str, int] = defaultdict(int)
    for doc in shown:
        for line in doc["lines"]:
            pieces[line["item"]] += line["quantity"]
    return {"rows": shown, "pieces": sorted(pieces.items(), key=lambda item: -item[1]), "amount": round(sum(doc["amount"] for doc in shown), 2)}
