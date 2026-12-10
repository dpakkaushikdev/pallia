"""Load AppSheet's "Cash Collection" sheet into Operations -> Cash Collection.

    python -m scripts.load_cash_collection "C:\\path\\Appsheet.xlsx"            # check only: nothing is saved
    python -m scripts.load_cash_collection "C:\\path\\Appsheet.xlsx" --write    # save
    ... --map <AppSheet Driver ID>=<Truein ID>   # place by hand a driver AppSheet's own ID and mobile do not (repeatable)
    ... --from 2026-12-06 --to 2026-12-10         # only the rows of these dates (both included)

A driver is found by AppSheet's Truein ID; where that is mistyped, by the same mobile under the same name.

A row is known by its AppSheet ID, so the script can be run again: it adds the new rows, brings the ones it
added before up to date, leaves alone a row a person has since changed in the web app, and never removes
anything. The photos are not in the workbook, only their file names, which are kept on the row.
"""
from __future__ import annotations

import sys
from collections import Counter
from datetime import date, datetime, time

from openpyxl import load_workbook

from app.database import SessionLocal, engine, init_db
from app.services.eee_taxi_cash_collection import CLIENTS, MAX_AMOUNT, import_rows
from app.services.eee_taxi_drivers import get_driver_rows
from app.services.eee_taxi_mis import id_key
from scripts.load_debit_credit import DRIVERS, _driver, _table, _text, phone_index

LOADER = "AppSheet load"
SHEET = "Cash Collection"
# Drivers the user placed by hand (9 Dec 2026): AppSheet's Driver ID -> our Truein ID. AppSheet has them under
# another mobile or name, so neither its Truein ID nor the mobile finds them. ``--map`` adds to these.
KNOWN_DRIVERS = {
    "750504a4": "EEED/VK/0608",   # MUNESH SINGH, EEED/VK/0000 in AppSheet, another mobile
    "eee061": "EEED/VK/0492",     # PANKAJ KUMAR, no Truein ID in AppSheet; PANKAJ PANKAJ in the master
}
# The sheet's columns of each client: cash, online, order ID, photo.
COLUMNS = {
    "uber": ("Uber Cash", "Uber Online", "Order ID Uber", "Evidence Uber"),
    "mmt": ("MMT Cash", "MMT Online", "Order ID MMT", "Evidense MMT"),
    "rapido": ("Rapido Cash", "Rapido Online", "Order ID Rapido", "Evidence Rapido"),
    "rental": ("Daily Rental Cash", "Daily Rental Online", "Daily Rental Order ID", "Daily Rental Evidence"),
}


def _amount(value: object, source_id: str, column: str, problems: list[str]) -> int:
    if value in (None, ""):
        return 0
    try:
        number = float(str(value).replace(",", "").strip())
    except ValueError:
        problems.append(f"{source_id}: {column} {_text(value, 40)!r} is not an amount; read as 0")
        return 0
    if not 0 <= number <= MAX_AMOUNT:
        problems.append(f"{source_id}: {column} {number:,.0f} is not a real amount; read as 0")
        return 0
    return round(number)


def _put_right(row: dict, source_id: str, problems: list[str]) -> dict:
    """Two rows of 15 Sep 2026 were saved with their values moved left over the blank columns."""
    photo = str(row.get("Daily Rental Online") or "")
    if isinstance(row.get("Daily Rental Cash"), str) and "Evidence Uber" in photo:
        # Select Name, Uber cash, Uber online, Uber order ID, Uber photo landed four to six columns to the left.
        problems.append(f"{source_id}: columns were shifted; read as Uber cash {row.get('Select Name')}, online {row.get('Vehicle No.')}")
        return {**row, "Select Name": row.get("Dispatcher Name"), "Vehicle No.": None, "Uber Cash": row.get("Select Name"),
                "Uber Online": row.get("Vehicle No."), "Order ID Uber": row.get("Daily Rental Cash"), "Evidence Uber": photo,
                "Daily Rental Cash": None, "Daily Rental Online": None}
    if "@" in str(row.get("Client Name") or ""):
        # The figure left under "Order ID Uber" cannot be placed: kept in the remarks, with no amount.
        figure = _text(row.get("Order ID Uber"), 20)
        problems.append(f"{source_id}: columns were shifted; the figure {figure} cannot be placed, kept in the remarks with no amount")
        return {**row, "Client Name": None, "Select Name": row.get("Dispatcher Name"), "Order ID Uber": None,
                "Expense Evidence": row.get("Order ID Rapido"), "Order ID Rapido": None,
                "Remarks": f"AppSheet row saved shifted; figure {figure} not placed"}
    return row


def read_rows(path: str, drivers, mapped: dict[str, str] | None = None) -> tuple[list[dict], list[str]]:
    """The sheet's rows as the collections table keeps them, and what could not be read.
    ``mapped``: drivers placed by hand, AppSheet's Driver ID -> our Truein ID (``--map``)."""
    book = load_workbook(path, read_only=True, data_only=True)
    sheet_drivers = {_text(row.get("Driver ID"), 40): row for row in _table(book, DRIVERS)}
    by_code = {driver.driver_id: driver for driver in drivers if driver.driver_id}
    by_id = {id_key(driver.truein_id): driver for driver in drivers if id_key(driver.truein_id)}
    by_phone = phone_index(drivers)
    found, problems = [], []
    for row in _table(book, SHEET):
        source_id = _text(row.get("ID"), 40)
        day, clock = row.get("Date"), row.get("Time")
        if not source_id or not isinstance(day, (datetime, date)):
            problems.append(f"{source_id or '(no ID)'}: left out, its date cannot be read")
            continue
        day = day.date() if isinstance(day, datetime) else day
        row = _put_right(row, source_id, problems)
        client = _text(row.get("Client Name"), 20)
        if client and client not in CLIENTS:
            problems.append(f"{source_id}: client {client!r} is not one of the clients; kept with no client")
            client = ""
        truein_id, name = _driver(_text(row.get("Driver"), 40), sheet_drivers, by_code, by_id, by_phone, mapped)
        values = {
            "source_id": source_id, "collected_at": datetime.combine(day, clock if isinstance(clock, time) else time.min),
            "branch": _text(row.get("Branch"), 40), "driver_id": truein_id, "driver_code": _text(row.get("Driver"), 40) or None,
            "driver_name": name, "client": client, "vehicle_no": _text(row.get("Vehicle No."), 20).replace(" ", "").upper(),
            "parking_toll": _amount(row.get("Parking/Toll"), source_id, "Parking/Toll", problems)
            + _amount(row.get("Toll"), source_id, "Toll", problems),
            "misc_expense": _amount(row.get("miscellaneous Expense"), source_id, "miscellaneous Expense", problems),
            "remarks": _text(row.get("Remarks"), 500), "entered_by_name": _text(row.get("Select Name") or row.get("Dispatcher Name"), 120),
        }
        photos = [_text(row.get("Expense Evidence"), 200)]
        for key, (cash, online, order, photo) in COLUMNS.items():
            values[f"{key}_cash"] = _amount(row.get(cash), source_id, cash, problems)
            values[f"{key}_online"] = _amount(row.get(online), source_id, online, problems)
            values[f"{key}_order"] = _text(row.get(order), 60)
            photos.append(_text(row.get(photo), 200))
        values["source_files"] = "; ".join(photo for photo in photos if photo)[:1000] or None
        found.append(values)
    return found, problems


def main(argv: list[str]) -> int:
    mapped, paths, args = dict(KNOWN_DRIVERS), [], iter(argv)
    first = last = None
    for arg in args:
        if arg in ("--from", "--to"):
            try:
                day = date.fromisoformat(next(args, ""))
            except ValueError:
                sys.stdout.write(f"{arg} takes a date like 2026-12-06\n")
                return 2
            first, last = (day, last) if arg == "--from" else (first, day)
        elif arg == "--map":
            code, _, truein_id = next(args, "").partition("=")
            if not (code and truein_id):
                sys.stdout.write("--map takes <AppSheet Driver ID>=<Truein ID>\n")
                return 2
            mapped[code] = truein_id
        elif not arg.startswith("--"):
            paths.append(arg)
    if len(paths) != 1:
        sys.stdout.write(__doc__ or "")
        return 2
    write = "--write" in argv
    init_db()
    with SessionLocal() as db:
        drivers = get_driver_rows(db)
        unknown = [truein_id for truein_id in mapped.values() if id_key(truein_id) not in {id_key(d.truein_id) for d in drivers}]
        if unknown:
            sys.stdout.write(f"--map: {', '.join(unknown)} is not in our driver master.\n")
            return 2
        found, problems = read_rows(paths[0], drivers, mapped)
        found = [row for row in found if (first is None or row["collected_at"].date() >= first)
                 and (last is None or row["collected_at"].date() <= last)]
        if not found:
            sys.stdout.write("No rows in those dates.\n")
            return 0
        in_master = {id_key(driver.truein_id) for driver in drivers}
        placed = sum(1 for row in found if row["driver_id"] and id_key(row["driver_id"]) in in_master)
        report = import_rows(db, found, LOADER)
        if write:
            db.commit()
        else:
            db.rollback()
    total = lambda field: sum(row[field] for row in found)   # noqa: E731
    lines = [
        f"Database: {engine.url.host or engine.url.database} ({engine.dialect.name})",
        f"Rows read: {len(found)} ({min(row['collected_at'] for row in found):%d %b %Y} to {max(row['collected_at'] for row in found):%d %b %Y})",
        *(f"{client}: cash Rs {total(f'{key}_cash'):,}, online Rs {total(f'{key}_online'):,}" for client, key in CLIENTS.items()),
        f"Parking/Toll Rs {total('parking_toll'):,}; miscellaneous Rs {total('misc_expense'):,}",
        "Client: " + ", ".join(f"{name or 'not named'} {count}" for name, count in Counter(row["client"] for row in found).most_common()),
        f"Driver in our driver master: {placed}; not in it (kept by name): {len(found) - placed}",
        f"{'Saved' if write else 'Would save'}: {report['added']} added, {report['updated']} updated, {report['same']} already the same, "
        f"{report['left_alone']} left alone (changed in the web app)",
        *(f"Note: {problem}" for problem in problems),
        "" if write else "Nothing was saved. Add --write to save.",
    ]
    sys.stdout.write("\n".join(line for line in lines if line) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
