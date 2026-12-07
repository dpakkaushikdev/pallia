"""Load HR's monthly advance sheet ("Driver Advance Deduction Nov'26.xlsx") into Operations -> Driver Debit Credit.

    python -m scripts.load_salary_advances "C:\\path\\sheet.xlsx" 2026-11                      # check only
    python -m scripts.load_salary_advances "C:\\path\\sheet.xlsx" 2026-11 --write              # save
    python -m scripts.load_salary_advances "C:\\path\\sheet.xlsx" 2026-11 --recoverable EEED/TP/0140 --write

The sheet has one row an advance and a column a month with what is deducted in that month. Each row with a
deduction in the month asked for becomes one "Salary Advance" debit of that amount, dated in the month, so it comes
off that month's salary. The advance itself, its instalments and its balance stay in HR's sheet: the web app keeps
no balance of an advance. ``--recoverable`` names a driver who has left (by Driver Code, and it can be given more
than once): his entry is marked Recoverable at once and stays off the salary sheet.

A row is known by its driver, month and payment date, so the script can be run again: it adds the new rows, brings
the ones it added up to date, leaves alone a row since changed in the web app and never removes anything.
"""
from __future__ import annotations

import sys
from collections import Counter
from datetime import date, datetime

from openpyxl import load_workbook

from app.database import SessionLocal, engine, init_db
from app.services import eee_taxi_salary_months as salary_months
from app.services.eee_taxi_driver_entries import (BRANCHES, DEBIT, FIRST_OPEN_MONTH, MAX_AMOUNT, NOT_FIXED, SALARY_ADVANCE,
                                                  TO_RECOVER, all_types, import_rows)
from app.services.eee_taxi_drivers import DriverRow, get_driver_rows
from app.services.eee_taxi_mis import id_key

LOADER, SOURCE = "HR advance sheet", "hr-sheet"
MONTH_NAMES = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")


def _text(value: object, limit: int = 200) -> str:
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return " ".join(str(value if value is not None else "").split())[:limit]


def _is_month(head: object, month: str) -> bool:
    """Whether a column heading is the month asked for: a date cell (1 Nov 2026) or text like "Nov-26"."""
    if isinstance(head, (datetime, date)):
        return head.strftime("%Y-%m") == month
    text = _text(head).lower()
    return text.startswith(MONTH_NAMES[int(month[5:]) - 1]) and text.endswith(month[2:4])


def _branch(driver: DriverRow | None) -> str:
    theirs = (driver.branch if driver else "").strip().lower()
    return next((branch for branch in BRANCHES if branch.lower() == theirs), BRANCHES[0])


def read_rows(path: str, month: str, drivers: list[DriverRow], advance_code: str,
              recoverable: frozenset[str] | set[str] = frozenset()) -> tuple[list[dict], list[str]]:
    """The month's deductions as the entries table keeps them, and what was left out or needs a look."""
    rows = load_workbook(path, read_only=True, data_only=True).worksheets[0].iter_rows(values_only=True)
    head = list(next(rows))
    names = [_text(cell).lower() for cell in head]
    column = next((index for index, cell in enumerate(head) if _is_month(cell, month)), None)
    if column is None or "driver code" not in names:
        raise ValueError(f"The sheet has no 'Driver Code' column or no column for {month}.")
    at = {name: names.index(name) for name in ("driver code", "name", "amount", "payment date", "reason for advance", "bal o/s", "remarks")
          if name in names}
    by_id = {id_key(driver.truein_id): driver for driver in drivers if id_key(driver.truein_id)}
    to_recover = {id_key(code) for code in recoverable}
    first = date.fromisoformat(month + "-01")
    found, notes, seen = [], [], Counter()
    for row in rows:
        cell = lambda name: row[at[name]] if name in at and at[name] < len(row) else None   # noqa: E731
        code, name = _text(cell("driver code"), 40), _text(cell("name"), 120)
        if not code:
            continue
        advance, deduction = cell("amount"), row[column] if column < len(row) else None
        advance_text = f"{advance:,.0f}" if isinstance(advance, (int, float)) else "?"
        if not isinstance(deduction, (int, float)) or deduction <= 0:
            notes.append(f"{code} {name}: nothing to deduct in {first:%b %Y} (advance {advance_text}, balance {_text(cell('bal o/s')) or '?'}; "
                         f"{_text(cell('remarks')) or 'no remarks'})")
            continue
        if deduction > MAX_AMOUNT:
            notes.append(f"{code} {name}: left out, the amount {deduction:,.0f} is not a real one")
            continue
        driver = by_id.get(id_key(code))
        paid = cell("payment date")
        paid = paid.date() if isinstance(paid, datetime) else paid if isinstance(paid, date) else None
        in_month = paid is not None and paid.strftime("%Y-%m") == month
        key = f"adv|{month[2:4]}{month[5:]}|{code}|{paid:%y%m%d}" if paid else f"adv|{month[2:4]}{month[5:]}|{code}|nodate"
        seen[key] += 1
        remarks = "; ".join(part for part in (
            _text(cell("reason for advance")), f"advance of {advance_text}" + (f" paid {paid:%d %b %Y}" if paid else ""),
            f"{first:%b %Y} deduction {deduction:,.0f}", f"balance after {_text(cell('bal o/s')) or '?'}", _text(cell("remarks")),
            "from HR's advance sheet") if part)
        entry = {
            "source_id": (key if seen[key] == 1 else f"{key}|{seen[key]}")[:40],
            "entry_at": datetime.combine(paid if in_month else first, datetime.min.time()), "branch": _branch(driver),
            "driver_id": driver.truein_id if driver else None, "driver_name": driver.name if driver else name or code,
            "amount_type": DEBIT, "sub_type": NOT_FIXED, "reason_code": advance_code, "reason": SALARY_ADVANCE,
            "amount": round(deduction), "advance_date": paid, "remarks": remarks[:500], "entered_by_name": "HR",
        }
        if driver is None:
            notes.append(f"{code} {name}: not in the driver master, kept by name (it reaches nobody's pay)")
        elif driver.status.lower() != "active" and id_key(code) not in to_recover:
            notes.append(f"{code} {driver.name}: {driver.status or 'not Active'} in the driver master. If he has left, "
                         f"add --recoverable {code} to show it under Recoverable")
        if id_key(code) in to_recover:
            entry["settled_as"] = TO_RECOVER
            notes.append(f"{code} {entry['driver_name']}: {deduction:,.0f} marked Recoverable")
        found.append(entry)
    return found, notes


def _arguments(argv: list[str]) -> tuple[list[str], set[str], bool]:
    plain, recoverable, index = [], set(), 0
    while index < len(argv):
        if argv[index] == "--recoverable" and index + 1 < len(argv):
            recoverable.add(argv[index + 1])
            index += 1
        elif not argv[index].startswith("--"):
            plain.append(argv[index])
        index += 1
    return plain, recoverable, "--write" in argv


def main(argv: list[str]) -> int:
    plain, recoverable, write = _arguments(argv)
    if len(plain) != 2 or len(plain[1]) != 7 or plain[1] < FIRST_OPEN_MONTH:
        sys.stdout.write(__doc__ or "")
        return 2
    path, month = plain
    init_db()
    with SessionLocal() as db:
        if month in salary_months.locked_months(db):
            sys.stdout.write(f"The salary of {month} has been submitted: nothing can be added to it.\n")
            return 1
        code = next((line.code for line in all_types(db) if line.name == SALARY_ADVANCE), None)
        if code is None:
            sys.stdout.write("The debit credit master has no Salary Advance line.\n")
            return 1
        found, notes = read_rows(path, month, get_driver_rows(db), code, recoverable)
        report = import_rows(db, found, LOADER, SOURCE)
        if write:
            db.commit()
        else:
            db.rollback()
    lines = [
        f"Database: {engine.url.host or engine.url.database} ({engine.dialect.name})",
        f"Salary month {month}: {len(found)} deductions, Rs {sum(row['amount'] for row in found):,}",
        *(f"  {row['entry_at']:%d %b %Y} | {row['driver_name']} | {row['amount']:,}"
          f"{' | Recoverable' if row.get('settled_as') else ''}" for row in found),
        f"{'Saved' if write else 'Would save'}: {report['added']} added, {report['updated']} updated, {report['same']} already the same, "
        f"{report['left_alone']} left alone (changed in the web app)",
        *(f"Note: {note}" for note in notes),
        "" if write else "Nothing was saved. Add --write to save.",
    ]
    sys.stdout.write("\n".join(line for line in lines if line) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
