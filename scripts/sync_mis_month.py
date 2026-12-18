"""Bring a month of the MIS in line with its tab of the "Corp Trips Mis" Google Sheet.

    python -m scripts.sync_mis_month <tab.csv> 2026-11            (dry run: says what would change)
    python -m scripts.sync_mis_month <tab.csv> 2026-11 --write    (backs the month up, then writes)

``<tab.csv>`` is the month's tab saved as CSV (File > Download > CSV). Unlike ``import_mis_sheet``, which loads
a month once, this can be run again whenever the sheet has moved on:

- a sheet row that is not in the MIS is added (source "sheet");
- a row that is there already (same client, day and pick-up time, and the same route or guest) takes every
  cell the sheet has filled and the MIS has empty or different;
- nothing in the MIS is blanked and nothing is deleted: trips the sheet no longer has are counted and left.

The sheet is typed by hand, so its driver and cab are read through the masters first (17 Dec 2026): a mistyped
Driver ID (EEED/VK/UDH604) becomes the master's (EEED/VK/UDH/0604), and a driver the master knows gets the
master's name and mobile, as the web app does when a trip is saved. On a trip already in the MIS the sheet's
driver or cab replaces the MIS's only when the masters know it, or the MIS's is empty; and the MIS's Dispatcher
Name stays, as the app sets it from the signed-in user (``--dispatcher-from-sheet`` takes the sheet's).

Before writing, the month as it was is saved under ``data/backups``. Writes go to whatever database ``.env``
points at. Prints counts only, never names.
"""
from __future__ import annotations

import collections
import json
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from sqlalchemy import insert

from app.database import SessionLocal
from app.models import EeeTaxiMisClient, EeeTaxiMisTrip
from app.services.eee_taxi_drivers import get_driver_rows
from app.services.eee_taxi_mis import MasterIndex, MisTrip, store_trip
from app.services.eee_taxi_mis_zones import set_added_companies
from app.utils.clock import utcnow
from scripts.fix_mis_driver_ids import Master
from scripts.import_mis_sheet import CHUNK, EDITOR, _month_range, _record, read_tab

BACKUPS = Path(__file__).resolve().parent.parent / "data" / "backups"
DRIVER_KEYS = ("driver_id", "driver_name", "driver_contact")
CAB_KEY = "cab_no"
DISPATCHER_KEY = "dispatcher_name"


@dataclass
class SheetTrip:
    """A sheet row read through the masters: whether its driver and its cab are known there."""
    trip: MisTrip
    driver_known: bool
    cab_known: bool
    id_corrected: bool


def resolve_crew(trip: MisTrip, master: Master, index: MasterIndex) -> SheetTrip:
    """The sheet's driver and cab as the masters know them. A Driver ID the master has, or a mistyped one the
    driver's name or phone settles (``Master.judge``), is the master's; the name and mobile then come from the
    master (``MasterIndex.fill``). A driver or cab the masters do not know stays as typed."""
    verdict, use = master.judge(trip.driver_id, trip.driver_name, trip.driver_contact)
    corrected = bool(use) and use != trip.driver_id
    if use:
        trip = trip.model_copy(update={"driver_id": use})
    filled = index.fill(trip)
    return SheetTrip(filled, driver_known=index.find_driver(filled) is not None,
                     cab_known=filled.cab_no in index.plates, id_corrected=corrected)


def _text(value: object) -> str:
    return str(value if value is not None else "").strip()


def _fare(value: object) -> float:
    try:
        return float(_text(value).replace(",", "") or 0)
    except ValueError:
        return 0.0


def _match(trip: MisTrip, rows: list[EeeTaxiMisTrip], taken: set[str]) -> EeeTaxiMisTrip | None:
    """The same booking already in the MIS. Two sheet rows with the same client and time are two cabs, so a
    trip matched once (``taken``) is not matched again; of two look-alikes the one that already agrees with
    the sheet row on more cells is taken, so a second run pairs them as the first did."""
    alike = []
    for row in rows:
        data = row.data or {}
        same_ride = ((trip.route_no and data.get("route_no") == trip.route_no)
                     or _text(data.get("guest_name")).lower() == trip.guest_name.lower())
        if row.id not in taken and data.get("pickup_time", "") == trip.pickup_time and same_ride:
            alike.append(row)
    if len(alike) < 2:
        return alike[0] if alike else None
    typed = {key: _text(value) for key, value in trip.model_dump().items() if _text(value)}
    return max(alike, key=lambda row: sum(1 for key, value in typed.items() if _text((row.data or {}).get(key)) == value))


def _keeps(sheet: SheetTrip, key: str, current: str, dispatcher_from_sheet: bool) -> bool:
    """Whether the MIS keeps its own cell against the sheet's: its dispatcher (the app sets it from the
    signed-in user), and a driver or cab it has that the masters do not know the sheet's version of."""
    if key == DISPATCHER_KEY:
        return bool(current) and not dispatcher_from_sheet
    if key in DRIVER_KEYS:
        return bool(current) and not sheet.driver_known
    if key == CAB_KEY:
        return bool(current) and not sheet.cab_known
    return False


def _plan(sheet_trips: list[SheetTrip], rows: list[EeeTaxiMisTrip], dispatcher_from_sheet: bool = False,
          ) -> tuple[list[MisTrip], list[tuple[EeeTaxiMisTrip, dict]], set[str], collections.Counter]:
    """(sheet trips to add, MIS trips with the cells to take from the sheet, ids of every MIS trip matched,
    cells the MIS kept against the sheet by column)."""
    by_day = collections.defaultdict(list)
    for row in rows:
        by_day[(row.company_name, row.trip_date)].append(row)
    taken: set[str] = set()
    new, changes, kept = [], [], collections.Counter()
    for sheet in sheet_trips:
        trip = sheet.trip
        found = _match(trip, by_day[(trip.company_name, date.fromisoformat(trip.date))], taken)
        if found is None:
            new.append(trip)
            continue
        taken.add(found.id)
        fresh = {}
        for key, value in trip.model_dump().items():
            current = _text((found.data or {}).get(key))
            if not _text(value) or current == _text(value):
                continue
            if _keeps(sheet, key, current, dispatcher_from_sheet):
                kept[key] += 1
                continue
            fresh[key] = value
        if fresh:
            changes.append((found, fresh))
    return new, changes, taken, kept


def _report(label: str, sheet_trips: list[SheetTrip], rows: list[EeeTaxiMisTrip], new: list[MisTrip],
            changes: list[tuple[EeeTaxiMisTrip, dict]], taken: set[str], kept: collections.Counter) -> None:
    say = sys.stdout.write
    trips = [sheet.trip for sheet in sheet_trips]
    added_fare = sum(_fare(fresh["trip_fare"]) - _fare((row.data or {}).get("trip_fare")) for row, fresh in changes if "trip_fare" in fresh)
    loose = [row for row in rows if row.id not in taken]
    now_fare = sum(_fare((row.data or {}).get("trip_fare")) for row in rows)
    say(f"sheet tab through the masters: {sum(s.id_corrected for s in sheet_trips)} Driver IDs corrected, "
        f"{sum(not s.driver_known for s in sheet_trips)} drivers and {sum(not s.cab_known for s in sheet_trips)} cabs "
        f"not in the masters (kept as typed)\n")
    say(f"MIS: {len(rows)} trips dated {label}\n")
    say(f"already in the MIS and the same: {len(taken) - len(changes)}\n")
    say(f"already in the MIS, sheet has more or different: {len(changes)} "
        f"(open now: {sum(1 for row, _ in changes if MisTrip(**row.data).status == 'Open')}; fare they add: {round(added_fare)})\n")
    say(f"   cells: {dict(collections.Counter(key for _, fresh in changes for key in fresh).most_common(12))}\n")
    say(f"   cells the MIS keeps against the sheet: {dict(kept) or 'none'}\n")
    say(f"not in the MIS, to add: {len(new)} (fare {round(sum(_fare(t.trip_fare) for t in new))}); "
        f"by day {dict(sorted(collections.Counter(int(t.date[-2:]) for t in new).items()))}\n")
    say(f"in the MIS but not in the sheet tab, left alone: {len(loose)} "
        f"(fare {round(sum(_fare((row.data or {}).get('trip_fare')) for row in loose))})\n")
    say(f"trip fare for {label}: sheet tab {round(sum(_fare(t.trip_fare) for t in trips))} | MIS now {round(now_fare)} | "
        f"MIS after {round(now_fare + added_fare + sum(_fare(t.trip_fare) for t in new))} | trips after {len(rows) + len(new)}\n")


def _backup(label: str, rows: list[EeeTaxiMisTrip]) -> Path:
    BACKUPS.mkdir(parents=True, exist_ok=True)
    path = BACKUPS / f"mis_trips_{label}_before_sync_{utcnow():%Y-%m-%d_%H%M}.json"
    path.write_text(json.dumps([{"id": row.id, "company_name": row.company_name, "route_no": row.route_no,
                                 "trip_date": row.trip_date.isoformat(), "source": row.source,
                                 "in_pipeline": row.in_pipeline, "data": row.data} for row in rows], ensure_ascii=False),
                    encoding="utf-8")
    return path


def main(argv: list[str]) -> None:
    write = "--write" in argv
    dispatcher_from_sheet = "--dispatcher-from-sheet" in argv
    tab, label = [arg for arg in argv if not arg.startswith("--")]
    month = tuple(int(part) for part in label.split("-"))
    start, end = _month_range(month)
    with SessionLocal() as db:
        set_added_companies([name for (name,) in db.query(EeeTaxiMisClient.name)])
        master, index = Master(get_driver_rows(db)), MasterIndex.build(db)
        read, refused = read_tab(Path(tab), month)
        trips = [trip for trip in read if start <= date.fromisoformat(trip.date) < end]
        sys.stdout.write(f"sheet tab: {len(read)} trips read, {len(read) - len(trips)} dated outside {label} (left alone), "
                         f"{len(refused)} refused\n")
        sheet_trips = [resolve_crew(trip, master, index) for trip in trips]
        rows = db.query(EeeTaxiMisTrip).filter(EeeTaxiMisTrip.trip_date >= start, EeeTaxiMisTrip.trip_date < end).all()
        new, changes, taken, kept = _plan(sheet_trips, rows, dispatcher_from_sheet)
        _report(label, sheet_trips, rows, new, changes, taken, kept)
        if not write:
            sys.stdout.write("Dry run, nothing written.\n")
            return
        sys.stdout.write(f"backup of the month as it was: {_backup(label, rows)}\n")
        updated = skipped = 0
        for row, fresh in changes:
            try:
                merged = MisTrip(**{**(row.data or {}), **fresh})
            except ValueError:
                skipped += 1
                continue
            store_trip(row, merged, EDITOR)
            updated += 1
        now = utcnow()
        records = [_record(trip, now) for trip in new]
        for at in range(0, len(records), CHUNK):
            db.execute(insert(EeeTaxiMisTrip), records[at:at + CHUNK])
        db.commit()
        sys.stdout.write(f"Written: {updated} trips updated, {len(records)} added, "
                         f"{skipped} left alone because the merged trip was not valid.\n")


if __name__ == "__main__":
    main(sys.argv[1:])
