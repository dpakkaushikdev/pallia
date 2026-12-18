"""Load AppSheet's "Branch Expense" sheet into the web app (EEE-Taxi -> Accounts -> Branch expenses).

    python -m scripts.load_branch_expenses "C:\\path\\Appsheet.xlsx"                      # check: this month, nothing saved
    python -m scripts.load_branch_expenses "C:\\path\\Appsheet.xlsx" --from 2026-11-01     # from a day
    python -m scripts.load_branch_expenses "C:\\path\\Appsheet.xlsx" --write               # save

The rows were cleared in AppSheet, so they come in **approved as history**, with no khata line (the khata's
opening balance already holds the cash as of its day). A row is known by its ID: run again it updates a row not
changed here and never removes. The bill attachments stay in AppSheet. On this PC, ``--write`` writes to the live
database: ask first.
"""
from __future__ import annotations

import sys
from datetime import date, datetime

from openpyxl import load_workbook

from app.database import SessionLocal, engine, init_db
from app.services.eee_taxi_expenses import BILL_TYPES, import_rows
from app.services.eee_taxi_mis_query import ist_today
from scripts.load_debit_credit import _table, _text

SHEET = "Branch Expense"


def _day(value: object) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return datetime.fromisoformat(str(value)[:10]).date()
    except (TypeError, ValueError):
        return None


def read_rows(path: str, since: date) -> tuple[list[dict], list[str]]:
    book = load_workbook(path, read_only=True, data_only=True)
    found, problems = [], []
    for row in _table(book, SHEET):
        source_id = _text(row.get("ID"), 40)
        day = _day(row.get("Date"))
        if not source_id or day is None or day < since:
            continue
        try:
            amount = round(float(row.get("Amount")))
        except (TypeError, ValueError):
            problems.append(f"{source_id}: left out, its amount cannot be read")
            continue
        if amount <= 0:
            problems.append(f"{source_id}: left out, amount {amount}")
            continue
        bill_type = _text(row.get("Bill Type"), 10).upper()
        found.append({
            "source_id": source_id, "expense_date": day, "branch": _text(row.get("Branch"), 40),
            "expense_type": _text(row.get("Expense Type"), 60) or "Others", "maintenance_type": _text(row.get("Maintenance Type"), 60),
            "amount": amount, "bill_date": _day(row.get("Bill Date")), "bill_type": bill_type if bill_type in BILL_TYPES else "",
            "remarks": _text(row.get("Remark"), 300), "entered_by": _text(row.get("Input User"), 255) or "appsheet",
        })
    return found, problems


def main(argv: list[str]) -> int:
    paths, since, args = [], ist_today().replace(day=1), iter(argv)
    for arg in args:
        if arg == "--from":
            try:
                since = date.fromisoformat(next(args, ""))
            except ValueError:
                sys.stdout.write("--from takes a date like 2026-11-01\n")
                return 2
        elif not arg.startswith("--"):
            paths.append(arg)
    if len(paths) != 1:
        sys.stdout.write(__doc__ or "")
        return 2
    write = "--write" in argv
    init_db()
    with SessionLocal() as db:
        found, problems = read_rows(paths[0], since)
        if not found:
            sys.stdout.write(f"No rows from {since:%d %b %Y}.\n" + "\n".join(problems) + "\n")
            return 0
        report = import_rows(db, found)
        if write:
            db.commit()
        else:
            db.rollback()
    lines = [
        f"Database: {engine.url.host or engine.url.database} ({engine.dialect.name})",
        f"Rows from {since:%d %b %Y}: {len(found)} ({min(r['expense_date'] for r in found):%d %b} to {max(r['expense_date'] for r in found):%d %b %Y}), Rs {sum(r['amount'] for r in found):,}",
        f"{'Saved' if write else 'Would save'}: {report['added']} added, {report['updated']} updated, {report['same']} already the same, "
        f"{report['left_alone']} left alone (changed in the web app)",
        *(f"Note: {problem}" for problem in problems),
        "" if write else "Nothing was saved. Add --write to save.",
    ]
    sys.stdout.write("\n".join(line for line in lines if line) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
