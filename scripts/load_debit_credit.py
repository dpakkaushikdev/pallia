"""Load AppSheet's "Driver Debit Credit" sheet into Operations -> Driver Debit Credit.

    python -m scripts.load_debit_credit "C:\\path\\Appsheet.xlsx"            # check only: nothing is saved
    python -m scripts.load_debit_credit "C:\\path\\Appsheet.xlsx" --write    # save

A row is known by its AppSheet ID, so the script can be run again: it adds the new rows, brings the ones it
added before up to date, leaves alone a row a person has since changed in the web app, and never removes
anything. A minus amount dated from November 2026 on is left out. The photos are not in the workbook (only their file names, which are kept on the row).
"""
from __future__ import annotations

import sys
from collections import Counter
from datetime import date, datetime, time

from openpyxl import load_workbook

from app.database import SessionLocal, engine, init_db
from app.services.eee_taxi_driver_entries import AMOUNT_TYPES, DEBIT, FIRST_OPEN_MONTH, MAINTENANCE, MAX_AMOUNT, all_types, import_rows
from app.services.eee_taxi_drivers import DriverRow, get_driver_rows
from app.services.eee_taxi_mis import id_key, name_fits, normalize_phone

LOADER = "AppSheet load"
ENTRIES, DRIVERS, MASTER = "Driver Debit Credit", "Driver Master", "Debit Credit Master"


def _table(book, name: str) -> list[dict]:
    rows = book[name].iter_rows(values_only=True)
    head = [str(cell).strip() if cell is not None else "" for cell in next(rows)]
    return [dict(zip(head, row)) for row in rows if any(cell not in (None, "") for cell in row)]


def _text(value: object, limit: int) -> str:
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return " ".join(str(value if value is not None else "").split())[:limit]


def phone_index(drivers: list[DriverRow]) -> dict[str, DriverRow]:
    """Our drivers by mobile, without the mobiles two of them share (drivers use each other's phones)."""
    found: dict[str, list[DriverRow]] = {}
    for driver in drivers:
        phone = normalize_phone(driver.mobile)
        if phone:
            found.setdefault(phone, []).append(driver)
    return {phone: same[0] for phone, same in found.items() if len(same) == 1}


def _driver(ref: str, sheet_drivers: dict[str, dict], by_code: dict[str, DriverRow], by_id: dict[str, DriverRow],
            by_phone: dict[str, DriverRow] | None = None, mapped: dict[str, str] | None = None) -> tuple[str | None, str]:
    """(Truein ID, name) of the driver an AppSheet row points to: from our driver master when it has him, else
    as AppSheet's own driver master names him (he has since left Truein).

    AppSheet's Truein ID is typed by hand and is wrong now and then (EEED/VK/606 for 0606, another driver's
    number): then the same mobile under the same name is the same driver. ``mapped`` places a driver by hand
    (AppSheet's Driver ID -> our Truein ID) where neither says who he is.
    """
    theirs = sheet_drivers.get(ref) or {}
    truein_id = _text(theirs.get("Truein ID"), 40)
    ours = by_id.get(id_key((mapped or {}).get(ref, ""))) if (mapped or {}).get(ref) else None
    ours = ours or (by_id.get(id_key(truein_id)) if truein_id else None) or by_code.get(ref)
    if ours is None and by_phone:
        same_phone = by_phone.get(normalize_phone(_text(theirs.get("Mobile"), 20)))
        if same_phone is not None and name_fits(_text(theirs.get("Name"), 120), same_phone):
            ours = same_phone
    if ours is not None:
        return ours.truein_id, ours.name
    return truein_id or None, _text(theirs.get("Name"), 120) or f"AppSheet driver {ref}"


def read_rows(path: str, drivers: list[DriverRow]) -> tuple[list[dict], list[str]]:
    """The sheet's rows as the entries table keeps them, and what could not be read."""
    book = load_workbook(path, read_only=True, data_only=True)
    sheet_drivers = {_text(row.get("Driver ID"), 40): row for row in _table(book, DRIVERS)}
    names = {_text(row.get("ID"), 10): _text(row.get("Name"), 80) for row in _table(book, MASTER)}
    by_code = {driver.driver_id: driver for driver in drivers if driver.driver_id}
    by_id = {id_key(driver.truein_id): driver for driver in drivers if id_key(driver.truein_id)}
    found, problems = [], []
    for row in _table(book, ENTRIES):
        source_id = _text(row.get("ID"), 40)
        amount, advance, evidence, remarks = row.get("Amount"), row.get("Salary Advance Date"), row.get("Evidence"), row.get("Remarks")
        if isinstance(amount, str) and isinstance(advance, (int, float)):
            # One old row was typed a column to the left: the amount under the advance date, and so on.
            amount, advance, evidence, remarks = advance, None, amount, evidence
            problems.append(f"{source_id}: columns were shifted; read as amount {amount:g}")
        day, clock = row.get("Date"), row.get("Time")
        if not source_id or not isinstance(day, (datetime, date)) or not isinstance(amount, (int, float)) or row.get("Amount Type") not in AMOUNT_TYPES:
            problems.append(f"{source_id or '(no ID)'}: left out, its date, amount or type cannot be read")
            continue
        if abs(amount) > MAX_AMOUNT:
            problems.append(f"{source_id}: left out, the amount {amount:,.0f} is not a real one (remarks: {_text(remarks, 60)})")
            continue
        day = day.date() if isinstance(day, datetime) else day
        if amount < 0 and day.isoformat()[:7] >= FIRST_OPEN_MONTH:
            # Minus entries are no longer taken (the user, 7 Dec 2026); the older ones stay as history.
            problems.append(f"{source_id}: left out, a minus amount {amount:,.0f} on {day:%d %b %Y} (a wrong entry is removed, not undone with a minus one)")
            continue
        code = _text(row.get("Name"), 10)
        ref, dispatcher = _text(row.get("Driver"), 40), _text(row.get("Dispatcher Name"), 120)
        # Since 12 Dec 2026 some rows come with the two columns swapped: the dispatcher's e-mail under Driver and
        # the driver's key under Dispatcher Name (the user, 16 Dec 2026, on cards reading "AppSheet driver
        # bookings.ncr@eeetaxi.com"). When the key under Dispatcher Name is a driver AppSheet knows, it is the driver.
        if "@" in ref and dispatcher and (dispatcher in sheet_drivers or dispatcher in by_code):
            ref, dispatcher = dispatcher, ref
            problems.append(f"{source_id}: Driver and Dispatcher Name were swapped; read the driver as {ref}")
        truein_id, name = _driver(ref, sheet_drivers, by_code, by_id)
        found.append({
            "source_id": source_id, "entry_at": datetime.combine(day, clock if isinstance(clock, time) else time.min),
            "branch": _text(row.get("Branch"), 40), "driver_id": truein_id, "driver_code": ref or None,
            "driver_name": name, "amount_type": row["Amount Type"], "sub_type": _text(row.get("Sub Type"), 10),
            "reason_code": code or None, "reason": _text(row.get("Name1"), 80) or names.get(code, "") or "Not named",
            "amount": round(amount), "advance_date": advance.date() if isinstance(advance, datetime) else None,
            "remarks": _text(remarks, 500), "entered_by_name": _text(row.get("Select Name") or dispatcher, 120),
            "source_evidence": _text(evidence, 255) or None,
        })
    return found, problems


def main(argv: list[str]) -> int:
    paths = [arg for arg in argv if not arg.startswith("--")]
    if len(paths) != 1:
        sys.stdout.write(__doc__ or "")
        return 2
    write = "--write" in argv
    init_db()
    with SessionLocal() as db:
        drivers = get_driver_rows(db)
        found, problems = read_rows(paths[0], drivers)
        in_master = {id_key(driver.truein_id) for driver in drivers}
        placed = sum(1 for row in found if row["driver_id"] and id_key(row["driver_id"]) in in_master)
        # A maintenance debit (accident, maintenance) belongs to Maintenance -> Maintenance Debit. AppSheet has no
        # debit month, so it starts as the month of the entry's date; one changed in the web app is left alone.
        maintenance = {line.code: line.name for line in all_types(db) if line.section == MAINTENANCE}
        for row in found:
            if row["amount_type"] == DEBIT and maintenance.get(row["reason_code"]) == row["reason"]:
                row["section"], row["debit_month"] = MAINTENANCE, row["entry_at"].strftime("%Y-%m")
        report = import_rows(db, found, LOADER)
        if write:
            db.commit()
        else:
            db.rollback()
    debit = sum(row["amount"] for row in found if row["amount_type"] == "Debit")
    credit = sum(row["amount"] for row in found if row["amount_type"] == "Credit")
    lines = [
        f"Database: {engine.url.host or engine.url.database} ({engine.dialect.name})",
        f"Rows read: {len(found)} ({min(row['entry_at'] for row in found):%d %b %Y} to {max(row['entry_at'] for row in found):%d %b %Y})",
        f"Debits Rs {debit:,}; credits Rs {credit:,}",
        f"Driver in our driver master: {placed}; not in it (kept by name): {len(found) - placed}",
        "By what for: " + ", ".join(f"{name} {count}" for name, count in Counter(row["reason"] for row in found).most_common(8)),
        f"{'Saved' if write else 'Would save'}: {report['added']} added, {report['updated']} updated, {report['same']} already the same, "
        f"{report['left_alone']} left alone (changed in the web app)",
        *(f"Note: {problem}" for problem in problems),
        "" if write else "Nothing was saved. Add --write to save.",
    ]
    sys.stdout.write("\n".join(line for line in lines if line) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
