"""What was paid of a month's salary, and what is still due (EEE-Taxi -> HR -> Salary; the user, 28 Dec 2026).

Net pay is what the sheet works out; what HR pays with it can be less (a part payment) and never below nothing. HR gives it on
submitting, in the sheet they download here with their own "Salary Paid" and "Remarks" columns filled; without that sheet
everybody is taken as paid in full, less what HR put on hold on the driver's row. For each driver:

* **paid** less than the Net pay: the rest is **due**, and is paid later from the submitted month (``pay``), in one payment or
  several, each with its date and its proof. The sheet itself stays as it was submitted.
* a Net pay **below nothing**: the driver is paid 0 and the amount becomes one Recoverable entry of Driver Debit Credit
  (``recoverables``), since the submitted salary marks the month's own debits as taken. It comes off the next salary he has.

``settle`` works all of it out and changes nothing, so what HR checks before submitting is what is then kept. The later payments
are kept by month and driver, apart from the submitted sheet, so a month reopened and submitted again does not forget them.
"""
from __future__ import annotations

import calendar
import io
import re
import uuid
from collections import defaultdict
from datetime import date, datetime, time

from sqlalchemy.orm import Session

from app.models import EeeTaxiDriverEntry, EeeTaxiSalaryMonth, EeeTaxiSalaryPayment
from app.services.eee_taxi_driver_entries import DEBIT, NOT_FIXED, TO_RECOVER, mark_recovered
from app.services.eee_taxi_mis import id_key
from app.services.eee_taxi_notifications import month_text

ID_HEADING, PAID_HEADING, NET_HEADING, REMARK_HEADING, NAME_HEADING = "truein id", "salary paid", "net pay", "remarks", "name"
NEGATIVE_LINE = "Negative salary"   # the reason on the Recoverable entry
LEFT_LINE = "Left to recover"       # and on what a later salary could not take of one
FROM_SALARY = "salary"              # its source: a reopened month takes these entries off again
MAX_SHEET_ROWS = 5_000


class NotReadable(ValueError):
    """Why HR's sheet cannot be used, in words for the page."""


# ---- HR's sheet ----

def _amount(value: object, name: str) -> int | None:
    """A cell of rupees: 25000, "25,000", "Rs 25,000"; None when it is empty."""
    if value is None or isinstance(value, bool) or str(value).strip() in ("", "-", "–"):
        return None
    try:
        return round(float(re.sub(r"(?i)rs\.?|₹|,|\s", "", str(value))))
    except (ValueError, OverflowError):
        raise NotReadable(f"\"{value}\" is not an amount: correct it for {name or 'the driver'} and choose the file again.") from None


def _heading(value: object) -> str:
    return " ".join(str(value or "").lower().split())


def read_paid_sheet(data: bytes) -> list[dict]:
    """HR's rows: truein_id, name, net (as their sheet has it), paid, remark. Any other column is left alone."""
    from openpyxl import load_workbook
    try:
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:   # noqa: BLE001 - openpyxl raises whatever the broken file made it hit
        raise NotReadable("This file cannot be read. Choose the salary sheet saved as Excel (.xlsx).") from exc
    try:
        for page in book.worksheets:
            lines = page.iter_rows(values_only=True, max_row=MAX_SHEET_ROWS)
            for _, line in zip(range(10), lines):
                headings = [_heading(cell) for cell in line]
                if ID_HEADING in headings and PAID_HEADING in headings:
                    return _paid_rows(headings, lines)
    finally:
        book.close()
    raise NotReadable('The sheet needs a "Truein ID" and a "Salary Paid" column. Download the Excel here, fill Salary Paid and choose it.')


def _paid_rows(headings: list[str], lines) -> list[dict]:
    at = {name: headings.index(name) for name in (ID_HEADING, PAID_HEADING, NET_HEADING, REMARK_HEADING, NAME_HEADING) if name in headings}
    found = []
    for line in lines:
        cell = {name: line[place] if place < len(line) else None for name, place in at.items()}
        truein_id = str(cell[ID_HEADING] or "").strip()
        if not id_key(truein_id):
            continue
        name, remark = str(cell.get(NAME_HEADING) or "").strip(), cell.get(REMARK_HEADING)
        found.append({"truein_id": truein_id, "name": name, "net": _amount(cell.get(NET_HEADING), name), "paid": _amount(cell[PAID_HEADING], name),
                      # TRUE or FALSE there is a formula HR checks with, not a remark.
                      "remark": "" if remark is None or isinstance(remark, bool) else " ".join(str(remark).split())[:500]})
    return found


# ---- what is paid, due and to recover ----

def settle(sheet: dict, told: list[dict] | None, later: dict[str, list[dict]] | None = None) -> dict:
    """The sheet with what is paid on every row, and what HR checks before submitting it.

    ``told`` is HR's sheet (``read_paid_sheet``), None when they gave none: then everybody is paid in full but for what is on
    hold. ``later`` is what was
    paid of this month's dues already (a month submitted once before). Nothing is saved. ``problems`` stop the submission."""
    later, problems, differs = later or {}, [], []
    by_driver: dict[str, dict] = {}
    for line in told or []:
        key = id_key(line["truein_id"])
        if key in by_driver:
            problems.append(f"{line['name'] or line['truein_id']} is in the sheet twice.")
        by_driver[key] = line
    rows = []
    for row in sheet["rows"]:
        key, net = id_key(row["truein_id"]), row["net_pay"]
        line = by_driver.pop(key, None)
        paid = (line or {}).get("paid") or 0
        if net is None:
            if paid:
                problems.append(f"{row['name']} was paid {paid:,}, but has no pay in this month: {row['department'] or 'no department'} in Truein now. "
                                "Set the department they had that month on their row, under Group.")
            rows.append({**row, "salary_paid": None, "to_recover": 0, "paid_remark": ""})
            continue
        on_hold = row.get("hold") or 0
        if told is None:
            # A due paid since is of what was held: the two are not taken off twice.
            paid = max(net - max(on_hold, sum(one["amount"] for one in later.get(key, []))), 0)
        elif line is None and net > on_hold:
            # Left out of HR's file, he would be kept as paid nothing with his whole pay due: a row deleted by mistake.
            problems.append(f"{row['name']} has {net - on_hold:,} to be paid and is not in the sheet. Add their row with what was paid (0 when nothing was).")
        elif line is not None and line["net"] != net and (line["net"] or net):
            differs.append({"name": row["name"], "truein_id": row["truein_id"], "theirs": line["net"], "net": net})
        if paid < 0:
            problems.append(f"{row['name']}: Salary Paid cannot be below 0.")
        elif paid > max(net, 0):
            problems.append(f"{row['name']} was paid {paid:,}, more than the Net pay of {net:,}. Correct the sheet, or adjust the salary on their row.")
        elif paid > max(net, 0) - on_hold:
            problems.append(f"{row['name']}: {on_hold:,} is on hold here, but the sheet pays {paid:,} of {net:,}. Change the hold on their row, or the sheet.")
        rows.append({**row, "salary_paid": paid, "to_recover": max(-net, 0), "paid_remark": (line or {}).get("remark", "") or ((row.get("hold_note") or {}).get("remark", "") if on_hold else "")})
    problems += [f"{line['name'] or line['truein_id']} was paid {line['paid']:,}, but is not on this month's sheet." for line in by_driver.values() if line["paid"]]
    done = with_payments({**sheet, "rows": rows}, later)
    return {"sheet": done, "problems": problems, "differs": differs, "from_sheet": told is not None,
            "due": [_named(row, "salary_due") for row in done["rows"] if row["salary_due"]],
            "recover": [_named(row, "to_recover") for row in done["rows"] if row["to_recover"]],
            "totals": {name: done["totals"][name] for name in ("net_pay", "salary_paid", "paid_later", "salary_due", "to_recover", "paid_drivers")}}


def _named(row: dict, field: str) -> dict:
    return {"name": row["name"], "truein_id": row["truein_id"], "net_pay": row["net_pay"], "salary_paid": row["salary_paid"],
            "amount": row[field], "remark": row["paid_remark"]}


def with_payments(sheet: dict, later: dict[str, list[dict]]) -> dict:
    """A settled sheet with what has been paid since, and what is still due. A sheet with nothing told of its payment is left as it is."""
    if not any("salary_paid" in row for row in sheet.get("rows", [])):
        return sheet

    def shown(row: dict) -> dict:
        since = later.get(id_key(row["truein_id"]), []) if row["salary_paid"] is not None else []
        extra = sum(one["amount"] for one in since)
        return {**row, "payments": since, "paid_later": extra, "salary_due": max((row["net_pay"] or 0) - (row["salary_paid"] or 0) - extra, 0)}

    rows = [shown(row) for row in sheet["rows"]]
    added = {name: sum(row[name] or 0 for row in rows) for name in ("salary_paid", "paid_later", "salary_due", "to_recover")}
    return {**sheet, "rows": rows, "totals": {**sheet["totals"], **added, "paid_drivers": sum(1 for row in rows if row["salary_paid"])}}


# ---- a negative salary, to be recovered ----

def recoverables(db: Session, record: EeeTaxiSalaryMonth, sheet: dict) -> int:
    """One Recoverable entry for each driver whose Net pay is below nothing, dated the month's last day. The caller commits."""
    year, month = map(int, record.month.split("-"))
    last = datetime.combine(date(year, month, calendar.monthrange(year, month)[1]), time.min)
    owing = [row for row in sheet["rows"] if row.get("to_recover")]
    for row in owing:
        db.add(EeeTaxiDriverEntry(
            id=uuid.uuid4().hex, entry_at=last, driver_id=row["truein_id"], driver_name=row["name"][:120], amount_type=DEBIT, sub_type=NOT_FIXED,
            reason=NEGATIVE_LINE, amount=row["to_recover"], settled_in=record.id, settled_as=TO_RECOVER, source=FROM_SALARY, created_by=record.submitted_by,
            remarks=f"{month_text(record.month)} salary: {row['total']:,} earned, {row['to_recover'] + row['total']:,} to take off. Nothing was paid, and this comes off the next salary."))
    return len(owing)


def take_recoverables(db: Session, record: EeeTaxiSalaryMonth, sheet: dict) -> tuple[int, int]:
    """What earlier months left to recover and this salary took is Debited; what a pay could not cover is one entry more, for
    the salary after. The caller commits. Returns how many entries were taken, and how many are left over."""
    year, month = map(int, record.month.split("-"))
    last = datetime.combine(date(year, month, calendar.monthrange(year, month)[1]), time.min)
    taken = [row for row in sheet["rows"] if row.get("recoverable")]
    over = [row for row in taken if row["recover_left"]]
    for row in over:
        db.add(EeeTaxiDriverEntry(
            id=uuid.uuid4().hex, entry_at=last, driver_id=row["truein_id"], driver_name=row["name"][:120], amount_type=DEBIT, sub_type=NOT_FIXED,
            reason=LEFT_LINE, amount=row["recover_left"], settled_in=record.id, settled_as=TO_RECOVER, source=FROM_SALARY, created_by=record.submitted_by,
            remarks=f"{row['recoverable'] + row['recover_left']:,} was to be recovered: {row['recoverable']:,} came off the {month_text(record.month)} salary, and this is the rest."))
    return mark_recovered(db, [entry_id for row in taken for entry_id in row["recoverable_ids"]], record.month, record.submitted_by), len(over)


def undo_recoverables(db: Session, submission_id: str) -> int:
    """A reopened month takes back the entries it made. The caller commits."""
    return db.query(EeeTaxiDriverEntry).filter(EeeTaxiDriverEntry.settled_in == submission_id, EeeTaxiDriverEntry.source == FROM_SALARY).delete(synchronize_session=False)


# ---- paying what is due ----

def payments_by_driver(db: Session, month: str) -> dict[str, list[dict]]:
    found: dict[str, list[dict]] = defaultdict(list)
    for row in db.query(EeeTaxiSalaryPayment).filter_by(month=month).order_by(EeeTaxiSalaryPayment.paid_on, EeeTaxiSalaryPayment.created_at):
        found[id_key(row.truein_id)].append({"id": row.id, "amount": row.amount, "paid_on": row.paid_on.isoformat(), "remark": row.remark,
                                             "by": row.created_by, "proof": bool(row.proof_name)})
    return dict(found)


def kept_sheet(db: Session, record: EeeTaxiSalaryMonth) -> dict:
    """The sheet as it was submitted, with what has been paid since."""
    return with_payments(record.sheet, payments_by_driver(db, record.month))


def held(db: Session, month: str) -> EeeTaxiSalaryMonth | None:
    """The submitted month, held until the caller commits: two people paying one driver at once take turns."""
    return (db.query(EeeTaxiSalaryMonth).filter(EeeTaxiSalaryMonth.month == month, EeeTaxiSalaryMonth.status == "submitted")
            .with_for_update().first())


def count_dues(db: Session, record: EeeTaxiSalaryMonth) -> int:
    """Bring the month's own figure of what is still due up to date (``dues_elsewhere`` reads it)."""
    db.flush()
    record.due_total = int(kept_sheet(db, record)["totals"].get("salary_due") or 0)
    return record.due_total


def pay(db: Session, record: EeeTaxiSalaryMonth, truein_id: str, amount: int, paid_on: date, remark: str, by: str, today: date) -> EeeTaxiSalaryPayment:
    """A payment of a driver's due. The caller holds the month (``held``), keeps the proof on the row and commits."""
    key = id_key(truein_id)
    row = next((one for one in kept_sheet(db, record)["rows"] if id_key(one["truein_id"]) == key), None)
    due = (row or {}).get("salary_due") or 0
    if not due:
        raise ValueError("Nothing is due to this driver for this month.")
    if amount <= 0:
        raise ValueError("Enter the amount paid, in whole rupees.")
    if amount > due:
        raise ValueError(f"Only {due:,} is due to {row['name']}.")
    if paid_on > today:
        raise ValueError("The payment date cannot be after today.")
    if paid_on < date.fromisoformat(record.month + "-01"):
        raise ValueError(f"The payment date is before {month_text(record.month)}.")
    made = EeeTaxiSalaryPayment(id=uuid.uuid4().hex, month=record.month, truein_id=row["truein_id"], driver_name=row["name"][:120],
                                amount=amount, paid_on=paid_on, remark=" ".join(remark.split())[:500], created_by=by)
    db.add(made)
    return made


def dues_elsewhere(db: Session, month: str) -> list[dict]:
    """The other submitted months with salary still due, the newest first."""
    rows = (db.query(EeeTaxiSalaryMonth.month, EeeTaxiSalaryMonth.due_total)
            .filter(EeeTaxiSalaryMonth.status == "submitted", EeeTaxiSalaryMonth.month != month, EeeTaxiSalaryMonth.due_total > 0)
            .order_by(EeeTaxiSalaryMonth.month.desc()))
    return [{"month": other, "due": due} for other, due in rows]


def paid_note(row: dict) -> str:
    """What the driver is told with the slip."""
    net = int(row["net_pay"] or 0)
    if row.get("to_recover"):
        return f"Nothing was paid: Rs {row['to_recover']:,} is to come off the next salary"
    if row.get("salary_due"):
        return f"Net pay Rs {net:,}. Rs {row['salary_due']:,} of it is still due"
    return f"Net pay Rs {net:,}"
