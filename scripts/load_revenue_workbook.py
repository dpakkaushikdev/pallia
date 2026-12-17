"""Loads the Uber and Rapido columns of the ops team's revenue workbook into the MIS, one row a driver a day.

    python -m scripts.load_revenue_workbook <workbook.xlsx> [--write] [--only Nov-26]

The workbook ("DRIVER REVENUE & MASTER DELHI NCR 2026.xlsx") has a sheet a month ("Nov-26"), a row a driver a day.
Only Uber and Rapido are taken: Corporate is the MIS, which the report reads itself. In the sheets the 1st to the
12th of a month have day and month turned round (1 Nov is kept as 11 Jan); the sheet's own month puts them right.
Without --write nothing is saved. A row already stored is updated, never removed, so it can be run again.
"""
from __future__ import annotations

import re
import sys
from datetime import date, datetime

from openpyxl import load_workbook

from app.services.eee_taxi_earnings import RAPIDO, UBER, UBER_DETAILS, Found, number

MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11,
          "dec": 12, "dev": 12}   # the December sheet is named "Dev-26"
DAY_FORMATS = ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d/%m/%y")


def sheet_month(title: str) -> tuple[int, int] | None:
    """(year, month) of a sheet named like 'Nov-26', 'July-26' or 'Dev-26'; None for any other sheet."""
    match = re.fullmatch(r"\s*([A-Za-z]{3})[A-Za-z]*[-' ]+(\d{2})\s*", title or "")
    if not match or match.group(1).lower() not in MONTHS:
        return None
    return 2000 + int(match.group(2)), MONTHS[match.group(1).lower()]


def fix_day(value: object, year: int, month: int) -> date | None:
    """The row's date within the sheet's month; a day and month turned round are turned back."""
    found = value if isinstance(value, datetime) else None
    if found is None:
        for form in DAY_FORMATS:
            try:
                found = datetime.strptime(str(value or "").strip()[:10], form)
                break
            except ValueError:
                continue
    if found is None or found.year != year:
        return None
    if found.month == month:
        return found.date()
    return date(year, month, found.month) if found.day == month else None


def _column(head: list[str], *words: str, without: str = "") -> int | None:
    """The first heading holding every word (and not ``without``: since December 2026 the sheet has a "Rapido Trips
    Taken" column before Uber's "Trips Taken")."""
    return next((index for index, heading in enumerate(head)
                 if all(word in heading for word in words) and not (without and without in heading)), None)


def read_sheet(rows: list[tuple], year: int, month: int, title: str = "") -> tuple[list[Found], list[str]]:
    """The Uber and Rapido days of one month sheet, and the rows that could not be read."""
    head = [" ".join(str(cell or "").split()).lower() for cell in rows[0]]
    at = {"name": _column(head, "driver name"), "phone": _column(head, "driver phone"), "code": _column(head, "driver code"),
          "uber": _column(head, "uber earning"), "online": _column(head, "hours online"), "trips": _column(head, "trips taken", without="pido"),
          "rapido": _column(head, "pido", "earn"), "rapido_hours": _column(head, "pido", "hour"), "rapido_trips": _column(head, "pido", "trips")}
    details = {key: head.index(heading.lower()) for key, heading in UBER_DETAILS if heading.lower() in head}
    if None in (at["name"], at["uber"]):
        raise ValueError(f"Sheet {title} has no Driver Name or Uber Earning column.")

    def cell(row: tuple, name: str) -> object:
        return row[at[name]] if at[name] is not None and at[name] < len(row) else None

    found, refused = [], []
    for line, row in enumerate(rows[1:], 2):
        name = str(cell(row, "name") or "").strip()
        uber, online = number(cell(row, "uber")), number(cell(row, "online"))
        rapido, rapido_hours = number(cell(row, "rapido")), number(cell(row, "rapido_hours"))
        if not name or not (uber > 0 or online > 0 or rapido > 0 or rapido_hours > 0):
            continue
        day = fix_day(row[0], year, month)
        if day is None:
            refused.append(f"{title} row {line}: date {row[0]!r}")
            continue
        who = {"day": day, "name": name, "phone": str(cell(row, "phone") or ""), "driver_id": str(cell(row, "code") or "").strip()}
        if uber > 0 or online > 0:
            found.append(Found(platform=UBER, earnings=uber, hours=online, trips=int(number(cell(row, "trips"))),
                               details={key: number(row[index]) for key, index in details.items() if index < len(row)}, **who))
        if rapido > 0 or rapido_hours > 0:
            rapido_trips = int(number(cell(row, "rapido_trips"))) if at["rapido_trips"] is not None else None
            found.append(Found(platform=RAPIDO, earnings=rapido, hours=rapido_hours, trips=rapido_trips or None, **who))
    return found, refused


def main(argv: list[str]) -> int:
    from app.database import SessionLocal
    from app.services.eee_taxi_challans import Masters
    from app.services.eee_taxi_mis_platforms import save_days

    paths = [arg for arg in argv if not arg.startswith("--")]
    only = argv[argv.index("--only") + 1] if "--only" in argv else ""
    if only in paths:
        paths.remove(only)
    if len(paths) != 1:
        print(__doc__)
        return 2
    write = "--write" in argv
    book = load_workbook(paths[0], read_only=True, data_only=True)
    with SessionLocal() as db:
        masters = Masters.build(db)
        unplaced: set[str] = set()
        for sheet in book.worksheets:
            when = sheet_month(sheet.title)
            if when is None or (only and sheet.title != only):
                continue
            found, refused = read_sheet(list(sheet.iter_rows(values_only=True)), *when, title=sheet.title)
            report = save_days(db, found, masters, "revenue-workbook", "workbook")
            unplaced.update(report["not_in_master"])
            totals = {platform: round(sum(item.earnings for item in found if item.platform == platform)) for platform in (UBER, RAPIDO)}
            print(f"{sheet.title:9s} {when[0]}-{when[1]:02d} | Uber {totals[UBER]:9,d} Rapido {totals[RAPIDO]:8,d} | rows {report['read']:4d} "
                  f"new {report['added']:4d} changed {report['updated']:4d} same {report['same']:4d} "
                  f"twice in the sheet {report['repeated_in_file']:3d} | not read {len(refused)}")
            for line in refused[:5]:
                print("     ", line)
        print(f"Drivers the driver master could not place: {len(unplaced)}")
        for name in sorted(unplaced):
            print("     ", name)
        if write:
            db.commit()
            print("Written.")
        else:
            db.rollback()
            print("Dry run, nothing written. Add --write to save.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
