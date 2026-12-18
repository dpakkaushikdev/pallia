"""Load AppSheet's "Trip Allocation" sheet, the hub gate's register, into the web app: the last two days only
(the user, 18 Dec 2026: "we dont need the old data here so just take last 2 days data only").

    python -m scripts.load_trip_allocation "C:\\path\\Appsheet.xlsx"            # check: nothing is saved
    python -m scripts.load_trip_allocation "C:\\path\\Appsheet.xlsx" --write    # save
    --days N      rows whose Out Time is within the last N days of the sheet's newest row (default 2)

A row is known by its Trip ID: run again, it adds the new rows and brings an OUT since brought IN up to date,
leaves alone a row changed in the web app, and never removes anything. The photos stay in AppSheet ("In AppSheet"
on the page). The driver is placed as the Cash Collection and Debit Credit loaders place him (AppSheet's own
Driver Master gives his Truein ID; ``KNOWN_DRIVERS``); a driver not in our master is kept by name. On this PC,
``--write`` writes to the live database: ask first.
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta

from openpyxl import load_workbook

from app.database import SessionLocal, engine, init_db
from app.services.eee_taxi_cost_centres import normalize_vehicle_no
from app.services.eee_taxi_drivers import get_driver_rows
from app.services.eee_taxi_gate import CHECK_KEYS, IN, OUT, import_rows
from app.services.eee_taxi_mis import id_key
from scripts.load_cash_collection import KNOWN_DRIVERS
from scripts.load_debit_credit import DRIVERS, _driver, _table, _text

SHEET = "Trip Allocation"
# AppSheet's column of each item of the checklist, on the way out and on the way in.
OUT_COLUMNS = ("Documents Out", "Fastag Out", "Car Wiper/Water Out", "V Cleanliness Out", "V Charger Out", "Sanitizer Out",
               "Water Bottles Out", "Tissue Box Out", "First Aid Kit Out", "Fire Extinguisher Out", "Music System Out",
               "Jack Rod Out", "Tyre Pressure Out", "Spare Tyre Out")
IN_COLUMNS = ("V Documents In", "Fastag In", "Car Wiper/Water In", "Vehicle Cleanliness In", "Vehicle Charger In", "Sanitizer In",
              "Water Bottles In", "Tissue Box In", "First Aid Kit In", "Fire Extinguisher In", "Music System In",
              "Jack Rod In", "Tyre Pressure In", "Spare Tyre In")


def _when(value: object) -> datetime | None:
    if isinstance(value, datetime):
        return value.replace(microsecond=0)
    try:
        return datetime.fromisoformat(str(value)[:19])
    except (TypeError, ValueError):
        return None


def _float(value: object) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if number != number else number     # 'NaN' is the tracker having no reading


def _int(value: object) -> int | None:
    number = _float(value)
    return None if number is None else int(round(number))


def _tick(value: object) -> bool:
    return str(value).strip().lower() not in ("false", "0", "no")


def _checks(row: dict, columns: tuple[str, ...]) -> dict[str, bool]:
    return {key: _tick(row.get(column)) for key, column in zip(CHECK_KEYS, columns)}


def read_rows(path: str, drivers, days: int, mapped: dict[str, str]) -> tuple[list[dict], list[str]]:
    book = load_workbook(path, read_only=True, data_only=True)
    sheet_drivers = {_text(row.get("Driver ID"), 40): row for row in _table(book, DRIVERS)}
    by_code = {driver.driver_id: driver for driver in drivers if driver.driver_id}
    by_id = {id_key(driver.truein_id): driver for driver in drivers if id_key(driver.truein_id)}
    table = _table(book, SHEET)
    outs = [_when(row.get("Out Time")) for row in table]
    newest = max((at for at in outs if at), default=None)
    if newest is None:
        return [], ["The sheet has no Out Time to read."]
    since = (newest - timedelta(days=days)).replace(hour=0, minute=0, second=0)
    found, problems = [], []
    for row, out_at in zip(table, outs):
        source_id = _text(row.get("Trip ID"), 40)
        if not source_id or out_at is None or out_at < since:
            continue
        plate = normalize_vehicle_no(_text(row.get("Vehicle"), 20))
        if not plate:
            problems.append(f"{source_id}: left out, no vehicle")
            continue
        truein_id, name = _driver(_text(row.get("Driver"), 40), sheet_drivers, by_code, by_id, mapped=mapped)
        if truein_id and id_key(truein_id) not in by_id:
            truein_id = None                      # AppSheet's Truein ID of a driver no longer in our master
        if not name or name.startswith("AppSheet driver"):
            name = _text(row.get("Driver ID"), 120) or name   # the sheet's own column holds the name
        status = OUT if _text(row.get("Trip Status"), 10).upper() == "OUT" else IN
        in_at = _when(row.get("In Time")) if status == IN else None
        if status == IN and in_at is None:
            in_at = out_at
            problems.append(f"{source_id}: brought IN with no In Time; its Out Time is used")
        user = _text(row.get("User Name"), 255)
        found.append({
            "source_id": source_id, "vehicle_no": plate,
            "driver_key": id_key(truein_id) if truein_id else "", "driver_id": truein_id or "", "driver_name": name,
            "status": status, "out_at": out_at, "out_by": user, "in_at": in_at, "in_by": user if status == IN else None,
            "kms_out": _float(row.get("Kms Out")), "kms_out_manual": _float(row.get("Kms Out Manual")),
            "soc_out": _int(row.get("SOC Out")), "soc_out_manual": _int(row.get("SOC Out Manual")),
            "kms_in": _float(row.get("Kms In")) if status == IN else None,
            "kms_in_manual": _float(row.get("Kms In Manual")) if status == IN else None,
            "soc_in": _int(row.get("SOC In")) if status == IN else None,
            "soc_in_manual": _int(row.get("SOC In Manual")) if status == IN else None,
            "checks_out": _checks(row, OUT_COLUMNS), "checks_in": _checks(row, IN_COLUMNS) if status == IN else {},
            "remarks_out": _text(row.get("Remarks Out"), 300), "remarks_in": _text(row.get("Remarks In"), 300) if status == IN else "",
        })
    return found, problems


def main(argv: list[str]) -> int:
    paths, days, mapped, args = [], 2, dict(KNOWN_DRIVERS), iter(argv)
    for arg in args:
        if arg == "--days":
            try:
                days = max(1, int(next(args, "")))
            except ValueError:
                sys.stdout.write("--days takes a number\n")
                return 2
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
        found, problems = read_rows(paths[0], drivers, days, mapped)
        if not found:
            sys.stdout.write("No rows in those days.\n" + "\n".join(problems) + "\n")
            return 0
        report = import_rows(db, found)
        if write:
            db.commit()
        else:
            db.rollback()
    placed = sum(1 for row in found if row["driver_key"])
    lines = [
        f"Database: {engine.url.host or engine.url.database} ({engine.dialect.name})",
        f"Rows in the last {days} days of the sheet: {len(found)} "
        f"({min(row['out_at'] for row in found):%d %b %Y %H:%M} to {max(row['out_at'] for row in found):%d %b %Y %H:%M})",
        f"Still OUT: {sum(1 for row in found if row['status'] == OUT)}; brought IN: {sum(1 for row in found if row['status'] == IN)}",
        f"Driver in our driver master: {placed}; not in it (kept by name): {len(found) - placed}",
        f"{'Saved' if write else 'Would save'}: {report['added']} added, {report['updated']} updated, {report['same']} already the same, "
        f"{report['left_alone']} left alone (changed in the web app)",
        *(f"Note: {problem}" for problem in problems),
        "" if write else "Nothing was saved. Add --write to save.",
    ]
    sys.stdout.write("\n".join(line for line in lines if line) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
