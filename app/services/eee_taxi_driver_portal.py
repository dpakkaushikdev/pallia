"""A driver's own pages (the user, 15 Dec 2026): what the app shows a driver signed in with his own login.

He sees **his own rows only**: the cash collections recorded for him, every debit and credit against him (with
the evidence), his **salary slip of a submitted month only** (never the running salary: "we are not showing the
driver his running salary, only when salary is submitted"), the uniform and kit issued to him, his cash pending,
and his notifications. Everything here is read; a driver changes nothing but his password.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models import EeeTaxiAssetDoc, EeeTaxiAssetLine, EeeTaxiCashCollection, EeeTaxiCashFile, EeeTaxiDriverEntry, EeeTaxiSalaryMonth
from app.services import eee_taxi_notifications as notes
from app.services.eee_taxi_assets import ISSUE, _items, doc_response
from app.services.eee_taxi_cash_collection import row_response as collection_response
from app.services.eee_taxi_driver_entries import CASH, CASH_LINES, OPEN, RECOVERABLE, SETTLED, drivers_by_id, row_response as entry_response, status_of
from app.services.eee_taxi_drivers import DriverRow, get_driver_rows
from app.services.eee_taxi_hiring import photo_ids
from app.services.eee_taxi_mis import id_key
from app.services.eee_taxi_rental import record_of, summary as rental_summary
from app.services.eee_taxi_salary import EXCEL_COLUMNS as COLUMNS
from app.services.eee_taxi_salary_months import SUBMITTED

MAX_ROWS = 500
# The slip shows the sheet's columns a driver should read, in the sheet's order; the notes for HR are left out.
SLIP_SKIP = {"to_check", "missed_punch_days", "incentive_grant_text", "adjustment_text", "top_note", "mis_trips", "share_percent",
             "challan_debit_list", "debit_list", "salary_advance_list", "maintenance_debit_list", "uniform_debit_list", "arrear_list",
             "credit_list", "debit_penalty", "debit_operation_advance"}


def driver_of(db: Session, user) -> DriverRow | None:
    """The driver of the master this account is (by its driver_id, a Truein ID)."""
    key = id_key(getattr(user, "driver_id", "") or "")
    return drivers_by_id(get_driver_rows(db)).get(key) if key else None


def _mine(db: Session, driver: DriverRow):
    """A filter for the rows of this driver: his Truein ID in any spelling."""
    key = id_key(driver.truein_id)
    return key, lambda column: or_(column == driver.truein_id, column == key)


def home(db: Session, driver: DriverRow) -> dict:
    key = id_key(driver.truein_id)
    record = record_of(db, key)
    return {"driver": {"name": driver.name, "truein_id": driver.truein_id, "department": driver.department, "branch": driver.branch,
                       "status": driver.status, "mobile": driver.mobile, "photo": photo_ids(db).get(key),
                       "cab": record.vehicle_no if record else None, "deposit_held": rental_summary(record)["held"] if record else 0},
            "unseen": notes.unseen(db, key), "notifications": notes.for_driver(db, key)}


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
    """Every debit and credit against the driver, of every page (penalties, advances, maintenance, uniform, cash
    pending), newest first, with where each stands with the salary."""
    key = id_key(driver.truein_id)
    drivers = drivers_by_id(get_driver_rows(db))
    rows = (db.query(EeeTaxiDriverEntry).filter(EeeTaxiDriverEntry.driver_id.in_([driver.truein_id, key]))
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
    """The driver's cash pending entries (MMT, Uber, Rapido) that no salary has taken yet, and what is left."""
    key = id_key(driver.truein_id)
    drivers = drivers_by_id(get_driver_rows(db))
    rows = (db.query(EeeTaxiDriverEntry).filter(EeeTaxiDriverEntry.section == CASH, EeeTaxiDriverEntry.driver_id.in_([driver.truein_id, key]))
            .order_by(EeeTaxiDriverEntry.entry_at.desc()).limit(MAX_ROWS).all())
    by_platform = {name: 0 for name in CASH_LINES.values()}
    for row in rows:
        if status_of(row) == OPEN and row.reason in by_platform:
            by_platform[row.reason] += row.amount if row.amount_type == "Debit" else -row.amount
    return {"rows": [entry_response(row, drivers) for row in rows], "pending": by_platform, "total": sum(by_platform.values())}


def salary_months(db: Session, driver: DriverRow) -> list[dict]:
    """The months whose salary is submitted and has a row for this driver: the only salary a driver sees."""
    key = id_key(driver.truein_id)
    found = []
    for record in db.query(EeeTaxiSalaryMonth).filter(EeeTaxiSalaryMonth.status == SUBMITTED).order_by(EeeTaxiSalaryMonth.month.desc()):
        row = next((r for r in (record.sheet or {}).get("rows", []) if id_key(r.get("truein_id", "")) == key), None)
        if row is None or row.get("net_pay") is None:
            continue
        found.append({"month": record.month, "month_text": notes.month_text(record.month), "net_pay": row.get("net_pay"),
                      "total": row.get("total"), "days_present": row.get("days_present"),
                      "submitted_at": record.submitted_at.isoformat(timespec="minutes") + "Z"})
    return found


def salary_slip(db: Session, driver: DriverRow, month: str) -> dict | None:
    key = id_key(driver.truein_id)
    record = db.query(EeeTaxiSalaryMonth).filter(EeeTaxiSalaryMonth.month == month, EeeTaxiSalaryMonth.status == SUBMITTED).first()
    if record is None:
        return None
    row = next((r for r in (record.sheet or {}).get("rows", []) if id_key(r.get("truein_id", "")) == key), None)
    if row is None or row.get("net_pay") is None:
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
