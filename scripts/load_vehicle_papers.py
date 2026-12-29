"""The vehicle master from the office's "FITNESS & INSURANCE REPORT" workbook (the user, 29 Dec 2026).

    python -m scripts.load_vehicle_papers "<workbook.xlsx>" [--write]

Sheet "INSURANCE FITNESS": make, registration date, chassis, engine, fitness expiry, insurance expiry, insurance provider
and policy number. Sheet "VEHICLE TAX": the tax expiry, column "TAX Exp" only (the unlabelled columns beside it are
ignored, at the user's word). A cab is found by its plate; a plate the master lacks is listed and not added.

**Every date of the workbook is DD/MM/YYYY** (the user). Some were typed into an Excel set to US English, which turned
a typed 03/02/2027 (3 Feb) into the date 2 March and shows it month first; so a date cell shown month first with a day
of 12 or less is read with day and month swapped back. One shown day first, or with a day over 12, is taken as it is.

Without ``--write`` it only says what would change. ``--write`` on this PC writes to the live database.
"""
from __future__ import annotations

import argparse
import datetime
import re
import sys
from collections import Counter

# Kept as the master has them, at the user's word (29 Dec 2026): the sheet's engine number drops a digit.
KEEP = {"HR55BA1313": ("engine_no",)}
# Make is read and not written: the sheet calls the Tigors "TIGOR- XR" and "TIGOR- XR.EV", which the app has read as
# TIGOR-EV since 8 Oct 2026 (get_vehicle_rows); the user is asked first.
FIELDS = ("registration_date", "chassis_no", "engine_no", "fitness_expiry", "insurance_expiry",
          "insurance_provider", "insurance_policy", "tax_expiry")


def plate(value) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(value or "").upper())


def date_text(cell) -> str:
    """A cell of the workbook as DD/MM/YYYY (see the module's note); "" when empty."""
    value = cell.value
    if value is None or value == "":
        return ""
    if isinstance(value, datetime.datetime):
        month_first = cell.number_format.lower().lstrip("[$-409]").startswith("m")
        if month_first and value.day <= 12:
            value = value.replace(day=value.month, month=value.day)
        return value.strftime("%d/%m/%Y")
    text = str(value).strip().replace("-", "/").replace(".", "/")
    try:
        return datetime.datetime.strptime(text, "%d/%m/%Y").strftime("%d/%m/%Y")
    except ValueError:
        return str(value).strip()


def text(cell) -> str:
    return re.sub(r"\s+", " ", str(cell.value or "")).strip()


def read(path: str) -> dict[str, dict]:
    import openpyxl
    book = openpyxl.load_workbook(path)
    found: dict[str, dict] = {}
    for row in book["INSURANCE FITNESS"].iter_rows(min_row=2):
        key = plate(row[1].value)
        if not key:
            continue
        found[key] = {"make": text(row[2]), "registration_date": date_text(row[3]), "chassis_no": text(row[4]),
                      "engine_no": text(row[5]), "fitness_expiry": date_text(row[6]), "insurance_expiry": date_text(row[7]),
                      "insurance_provider": text(row[8]), "insurance_policy": text(row[9])}
    for row in book["VEHICLE TAX"].iter_rows(min_row=2):
        key = plate(row[1].value)
        if key:
            found.setdefault(key, {})["tax_expiry"] = date_text(row[6])
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("workbook")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args(argv)

    from app.database import SessionLocal
    from app.services.eee_taxi_vehicles import VehicleRow, get_vehicle_rows, save_vehicle_rows

    sheet = read(args.workbook)
    with SessionLocal() as db:
        rows = get_vehicle_rows(db)
        ours = {row.vehicle_no for row in rows}
        changed, after = Counter(), []
        for row in rows:
            new = sheet.get(row.vehicle_no)
            data = row.model_dump()
            if new:
                for field in FIELDS:
                    value = new.get(field, "")
                    if field in KEEP.get(row.vehicle_no, ()) or not value:
                        continue        # a blank cell never empties what the master holds
                    if value != data[field]:
                        changed[field] += 1
                        data[field] = value
            after.append(VehicleRow(**data))
        print(f"{len(sheet)} cabs in the workbook, {len(ours)} in the master; "
              f"in the workbook only: {sorted(set(sheet) - ours) or 'none'}; in the master only: {sorted(ours - set(sheet)) or 'none'}")
        print("Changes by field:", dict(changed) or "none")
        if args.write:
            save_vehicle_rows(db, after, "FITNESS & INSURANCE REPORT, 29 Dec 2026")
            print("Written.")
        else:
            print("Checked only: run again with --write to save.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
