"""Load AppSheet's driver asset bills and issues into Operations -> Uniform & Kit, as history.

    python -m scripts.load_driver_assets "C:\\path\\Appsheet.xlsx"            # check only: nothing is saved
    python -m scripts.load_driver_assets "C:\\path\\Appsheet.xlsx" --write    # save

Sheets "Add Driver Asset Parent/Child" (bills) and "Issue Driver Asset Parent/Child" (issues). They come in as
history: each driver's past kit is shown, but the stock starts from the opening count and they do not change it
(the user, 9 Dec 2026). A row is known by its AppSheet ID, so the script can be run again; nothing is removed.
The bill copies stay in AppSheet (only their file names are in the workbook).
"""
from __future__ import annotations

import sys
from collections import defaultdict
from datetime import date, datetime

from openpyxl import load_workbook

from app.database import SessionLocal, engine, init_db
from app.models import EeeTaxiAssetDoc, EeeTaxiAssetItem
from app.services.eee_taxi_assets import BILL, ISSUE, OPENING, import_history, seed_items
from app.services.eee_taxi_drivers import get_driver_rows
from app.services.eee_taxi_mis import id_key
from scripts.load_debit_credit import DRIVERS, _driver, _table, _text

LOADER = "AppSheet load"
FIRST_REAL_BILL = date(2025, 3, 4)   # the bills before it are AppSheet's test rows ("ghfuh", vendor "bjhjh", ...)


def _lines(rows: list[dict], items: dict[str, str], amount_of, problems: list[str]) -> dict[str, list[tuple]]:
    found: dict[str, list[tuple]] = defaultdict(list)
    for row in rows:
        parent, code, quantity = _text(row.get("Parent ID"), 40), _text(row.get("Item Code"), 20), row.get("Quantity")
        if not isinstance(quantity, (int, float)) or quantity <= 0 or code not in items:
            problems.append(f"line {_text(row.get('ID'), 40)}: left out, no item or quantity")
            continue
        found[parent].append((items[code], round(quantity), round(amount_of(row, quantity), 2)))
    return found


def read_rows(path: str, db) -> tuple[list[dict], list[str]]:
    book = load_workbook(path, read_only=True, data_only=True)
    items = {item.source_code: item.id for item in db.query(EeeTaxiAssetItem) if item.source_code}
    drivers = get_driver_rows(db)
    sheet_drivers = {_text(row.get("Driver ID"), 40): row for row in _table(book, DRIVERS)}
    by_code = {driver.driver_id: driver for driver in drivers if driver.driver_id}
    by_id = {id_key(driver.truein_id): driver for driver in drivers if id_key(driver.truein_id)}
    problems: list[str] = []
    # A bill line's Amount is the line's total; an issue line's Cost is a unit's cost.
    bill_lines = _lines(_table(book, "Add Driver Asset Child"), items, lambda row, q: float(row.get("Amount") or 0), problems)
    issue_lines = _lines(_table(book, "Issue Driver Asset Child"), items, lambda row, q: float(row.get("Cost") or 0) * q, problems)
    found: list[dict] = []
    for row in _table(book, "Add Driver Asset Parent"):
        source_id, when = _text(row.get("ID"), 40), row.get("TIMESTAMP")
        if not isinstance(when, datetime) or when.date() < FIRST_REAL_BILL:
            problems.append(f"bill {source_id} ({_text(row.get('Bill No.'), 20)}, {_text(row.get('Vendor Name'), 30)}): left out, a test row")
            continue
        if not bill_lines.get(source_id):
            problems.append(f"bill {source_id} ({_text(row.get('Vendor Name'), 30)}): left out, it has no item lines")
            continue
        found.append({"source_id": source_id, "kind": BILL, "doc_date": when.date(), "bill_no": _text(row.get("Bill No."), 60),
                      "vendor": _text(row.get("Vendor Name"), 120), "source_files": _text(row.get("Bill Copy"), 255) or None,
                      "lines": bill_lines[source_id]})
    for row in _table(book, "Issue Driver Asset Parent"):
        source_id, when = _text(row.get("ID"), 40), row.get("Timestamp")
        if not isinstance(when, datetime) or not issue_lines.get(source_id):
            problems.append(f"issue {source_id}: left out, no date or no item lines")
            continue
        ref = _text(row.get("Driver"), 40)
        truein_id, name = _driver(ref, sheet_drivers, by_code, by_id)
        found.append({"source_id": source_id, "kind": ISSUE, "doc_date": when.date(), "driver_id": truein_id, "driver_code": ref or None,
                      "driver_name": name, "vehicle_no": _text(row.get("Vehicle"), 20).replace(" ", "").upper(),
                      "remarks": _text(row.get("Remarks"), 500), "lines": issue_lines[source_id]})
    return found, problems


def main(argv: list[str]) -> int:
    paths = [arg for arg in argv if not arg.startswith("--")]
    if len(paths) != 1:
        sys.stdout.write(__doc__ or "")
        return 2
    write = "--write" in argv
    init_db()
    with SessionLocal() as db:
        seed_items(db)
        found, problems = read_rows(paths[0], db)
        in_master = {id_key(driver.truein_id) for driver in get_driver_rows(db)}
        # An issue AppSheet recorded after the opening count moved stock the count had fixed: it comes in as a
        # real issue, costed here (the user, 16 Dec 2026); everything up to the count is history.
        opening = db.query(EeeTaxiAssetDoc).filter(EeeTaxiAssetDoc.kind == OPENING, EeeTaxiAssetDoc.history.is_(False)).first()
        opening_date = opening.doc_date if opening else None
        report = import_history(db, found, LOADER, real_after=opening_date)
        if write:
            db.commit()
        else:
            db.rollback()
    bills, issues = [row for row in found if row["kind"] == BILL], [row for row in found if row["kind"] == ISSUE]
    placed = sum(1 for row in issues if row["driver_id"] and id_key(row["driver_id"]) in in_master)
    worth = lambda rows: sum(amount for row in rows for _, _, amount in row["lines"])
    lines = [
        f"Database: {engine.url.host or engine.url.database} ({engine.dialect.name})",
        f"Bills: {len(bills)} (Rs {worth(bills):,.0f}); issues: {len(issues)} (Rs {worth(issues):,.0f})",
        f"Issues to a driver in our driver master: {placed}; not in it (kept by name): {len(issues) - placed}",
        f"{'Saved' if write else 'Would save'}: {report['added']} added, {report['updated']} updated, {report['same']} already the same"
        + (f"; of the added, {report['real']} real issue{'s' if report['real'] != 1 else ''} after the opening count of {opening_date:%d %b %Y} (they move the stock)" if opening_date else "; no opening count yet, so all as history"),
        f"Left out: {len(problems)}",
        *(f"Note: {problem}" for problem in problems),
        "" if write else "Nothing was saved. Add --write to save.",
    ]
    sys.stdout.write("\n".join(line for line in lines if line) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
