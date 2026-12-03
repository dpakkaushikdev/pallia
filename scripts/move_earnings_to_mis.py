"""Moves the Uber and Rapido earnings kept on the old Uber & Rapido page into the MIS, one row a driver a day.

    python -m scripts.move_earnings_to_mis            (dry run: says what would be added)
    python -m scripts.move_earnings_to_mis --write    (adds the rows to the MIS)

Each earning becomes an MIS row with Uber or Rapido as the client: Trip Fare is the day's earnings, Driver Hours
the hours online, and the two columns added for them, Cash Collected and No of Trips, are filled where known.
The old table is left as it is. It can be run again: a row already in the MIS is updated, never added twice.
Writes go to whatever database ``.env`` points at. Prints counts only, never names.
"""
from __future__ import annotations

import sys
from collections import defaultdict

from app.database import SessionLocal
from app.models import EeeTaxiPlatformEarning as Earning
from app.services.eee_taxi_challans import Masters
from app.services.eee_taxi_earnings import PLATFORM_NAMES, Found
from app.services.eee_taxi_mis_platforms import save_days


def as_found(row: Earning) -> Found:
    return Found(platform=row.platform, day=row.day, name=row.driver_name or "", phone=row.driver_phone or "",
                 earnings=float(row.earnings or 0), hours=float(row.hours or 0), trips=row.trips,
                 driver_id=row.driver_id or "", details=dict(row.details or {}))


def main(argv: list[str]) -> int:
    write = "--write" in argv
    with SessionLocal() as db:
        masters = Masters.build(db)
        batches: dict[tuple[str, str], list[Found]] = defaultdict(list)
        totals: dict[str, list[float]] = defaultdict(lambda: [0, 0.0])
        for row in db.query(Earning).filter(Earning.platform.in_(PLATFORM_NAMES)).order_by(Earning.day):
            batches[(row.updated_by or row.created_by or "moved", row.source or "manual")].append(as_found(row))
            totals[row.platform][0] += 1
            totals[row.platform][1] += float(row.earnings or 0)
        done = {"added": 0, "updated": 0, "same": 0}
        unplaced: set[str] = set()
        for (editor, source), found in batches.items():
            report = save_days(db, found, masters, editor, source)
            unplaced.update(report["not_in_master"])
            for key in done:
                done[key] += report[key]
        for platform, (rows, amount) in sorted(totals.items()):
            print(f"{PLATFORM_NAMES[platform]:7s} {rows:6d} driver-days, earnings {round(amount):12,d}")
        print(f"MIS rows: new {done['added']}, changed {done['updated']}, already there and the same {done['same']}")
        print(f"Drivers the driver master could not place: {len(unplaced)}")
        if write:
            db.commit()
            print("Written.")
        else:
            db.rollback()
            print("Dry run, nothing written. Add --write to save.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
