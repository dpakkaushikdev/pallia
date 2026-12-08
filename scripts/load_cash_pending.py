"""Load the ops team's cash collection sheets into Operations -> Cash Pending, one entry a driver a platform.

    python -m scripts.load_cash_pending 2026-11 --mmt "<MMT.xlsx>" --uber "<UBER.xlsx>" --rapido "<Rapido.xlsx>"            # check
    python -m scripts.load_cash_pending 2026-11 --mmt "<MMT.xlsx>" --uber "<UBER.xlsx>" --rapido "<Rapido.xlsx>" --write    # save
    ... --map 9650646286=EEED/VK/UDH/0499    # a phone of the sheet that is this driver (it can be given more than once)

The amount is the driver's total of the sheet's DIFF column (cash collected on the platform less cash handed in) for
the collection period, taken from the salary of the month given. MMT and Uber are read from the sheet named
"summary", Rapido from its last sheet (the latest period). A driver is found by mobile number in the driver master
(an Active driver first, when two share a number), or by ``--map``.
A driver whose total is 0 or less owes nothing and gets no entry (the sheets' minus totals are listed). A driver the
master does not have, or who has left, gets his entry marked Recoverable. Run again, it updates the entries it added
and leaves alone one changed in the web app.
"""
from __future__ import annotations

import re
import sys
from collections import defaultdict
from datetime import date, datetime

from openpyxl import load_workbook

from app.database import SessionLocal, engine, init_db
from app.services import eee_taxi_salary_months as salary_months
from app.services.eee_taxi_driver_entries import (BRANCHES, CASH, CASH_LINES, DEBIT, FIRST_OPEN_MONTH, NOT_FIXED, TO_RECOVER, all_types,
                                                  import_rows)
from app.services.eee_taxi_drivers import DriverRow, get_driver_rows

LOADER, SOURCE = "Cash collection sheet", "cash-sheet"


def _mobile(value: object) -> str:
    digits = re.sub(r"\D", "", str(int(value)) if isinstance(value, float) else str(value or ""))
    return digits[-10:] if len(digits) >= 10 else ""


def read_sheet(path: str, platform: str) -> tuple[dict[str, dict], str]:
    """Each mobile's DIFF total and name, and the collection period read from the dates."""
    book = load_workbook(path, read_only=True, data_only=True)
    sheet = book.worksheets[-1] if platform == "rapido" else next(s for s in book.worksheets if s.title.strip().lower() == "summary")
    totals: dict[str, dict] = defaultdict(lambda: {"diff": 0.0, "name": "", "days": 0})
    head, days = None, []
    for row in sheet.iter_rows(values_only=True):
        cells = [str(cell).strip().lower() if isinstance(cell, str) else cell for cell in row]
        if head is None:
            if "diff" in cells and "driver name" in cells:
                head = {name: cells.index(name) for name in ("driver name", "moblie no.", "dated", "diff") if name in cells}
            continue
        if len(row) <= head["diff"]:
            continue
        mobile, diff, day = _mobile(row[head["moblie no."]]), row[head["diff"]], row[head["dated"]]
        if not mobile or not isinstance(diff, (int, float)) or not isinstance(day, (datetime, date)):
            continue   # the totals under the table, and rows with no date
        found = totals[mobile]
        found["diff"] += diff
        found["days"] += 1
        found["name"] = found["name"] or " ".join(str(row[head["driver name"]] or "").split())
        days.append(day)
    period = f"{min(days):%d %b %Y} to {max(days):%d %b %Y}" if days else ""
    return dict(totals), period


def build(found: dict[str, dict], platform: str, period: str, month: str, drivers: list[DriverRow], code: str,
          mapped: dict[str, str] | None = None) -> tuple[list[dict], list[str]]:
    by_mobile = {}
    by_id = {driver.truein_id.upper(): driver for driver in drivers if driver.truein_id}
    for mobile, truein_id in (mapped or {}).items():
        if truein_id.upper() in by_id:
            by_mobile[mobile] = by_id[truein_id.upper()]
    for driver in sorted(drivers, key=lambda driver: driver.status == "Deactive"):   # an Active driver first
        for mobile in (_mobile(driver.mobile), _mobile(driver.alternate_mobile)):
            if mobile:
                by_mobile.setdefault(mobile, driver)
    rows, notes = [], []
    for mobile, total in sorted(found.items(), key=lambda item: -item[1]["diff"]):
        amount = round(total["diff"])
        if amount <= 0:
            if amount < 0:
                notes.append(f"{platform}: {total['name']} ({mobile}) handed in {-amount:,} more than collected: no entry")
            continue
        driver = by_mobile.get(mobile)
        entry = {"source_id": f"cash|{month[2:4]}{month[5:]}|{platform}|{mobile}", "entry_at": datetime(int(month[:4]), int(month[5:]), 28),
                 "branch": BRANCHES[0], "driver_id": driver.truein_id if driver else None, "driver_name": driver.name if driver else total["name"] or mobile,
                 "amount_type": DEBIT, "sub_type": NOT_FIXED, "reason_code": code, "reason": CASH_LINES[platform], "amount": amount,
                 "section": CASH, "debit_month": month, "entered_by_name": "Ops cash sheet",
                 "remarks": f"{platform.upper() if platform == 'mmt' else platform.title()} cash not handed in, {period} ({total['days']} days); mobile {mobile}"}
        if driver is None or driver.status == "Deactive":
            entry["settled_as"], entry["debit_month"] = TO_RECOVER, None
            notes.append(f"{platform}: {entry['driver_name']} ({mobile}) {'has left' if driver else 'is not in the driver master'}: {amount:,} Recoverable")
        rows.append(entry)
    return rows, notes


def main(argv: list[str]) -> int:
    plain = [arg for arg in argv if not arg.startswith("--")]
    files = {name: argv[argv.index(f"--{name}") + 1] for name in CASH_LINES if f"--{name}" in argv}
    mapped = dict(argv[i + 1].split("=", 1) for i, arg in enumerate(argv) if arg == "--map" and i + 1 < len(argv) and "=" in argv[i + 1])
    month = next((arg for arg in plain if re.fullmatch(r"\d{4}-\d{2}", arg)), "")
    if not month or month < FIRST_OPEN_MONTH or not files:
        sys.stdout.write(__doc__ or "")
        return 2
    write = "--write" in argv
    init_db()
    with SessionLocal() as db:
        if month in salary_months.locked_months(db):
            sys.stdout.write(f"The salary of {month} has been submitted: nothing can be added to it.\n")
            return 1
        codes = {line.name: line.code for line in all_types(db) if line.section == CASH}
        drivers = get_driver_rows(db)
        lines, rows = [f"Database: {engine.url.host or engine.url.database} ({engine.dialect.name})"], []
        for platform, path in files.items():
            found, period = read_sheet(path, platform)
            built, notes = build(found, platform, period, month, drivers, codes[CASH_LINES[platform]], mapped)
            rows += built
            owed = [row for row in built if not row.get("settled_as")]
            lines += [f"{platform}: {period}; sheet DIFF total {round(sum(t['diff'] for t in found.values())):,}; "
                      f"{len(owed)} drivers owe {sum(r['amount'] for r in owed):,} on the {month} salary; "
                      f"{len(built) - len(owed)} Recoverable ({sum(r['amount'] for r in built if r.get('settled_as')):,})", *(f"  Note: {n}" for n in notes)]
        report = import_rows(db, rows, LOADER, SOURCE)
        db.commit() if write else db.rollback()
    lines.append(f"{'Saved' if write else 'Would save'}: {report}")
    if not write:
        lines.append("Nothing was saved. Add --write to save.")
    sys.stdout.write("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
