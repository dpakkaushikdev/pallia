"""Puts the cash of the Uber and Rapido rows of the MIS into Cash to be Collected (the user, 8 Dec 2026).

    python -m scripts.move_platform_cash            (dry run: counts what would change)
    python -m scripts.move_platform_cash --write    (changes the rows)

Uber: the old Cash Collected becomes Cash to be Collected. Rapido: the day's earnings (Trip Fare) are all cash,
so they are the Cash to be Collected. Nothing else on a row changes, nor who changed it last. It can be run
again: a row already moved is left alone. Writes go to whatever database ``.env`` points at. Prints counts only.
"""
from __future__ import annotations

import sys

from app.database import SessionLocal
from app.models import EeeTaxiMisTrip as Trip
from app.services.eee_taxi_mis import OLD_CASH_KEY, RAPIDO_NAME
from app.services.eee_taxi_mis_platforms import MIS_CASH
from app.services.eee_taxi_mis_zones import PLATFORMS


def moved_cash(company: str, data: dict) -> dict | None:
    """The row's data with its cash in Cash to be Collected; None when nothing is to change."""
    new = {key: value for key, value in data.items() if key != OLD_CASH_KEY}
    if company == RAPIDO_NAME:
        new[MIS_CASH] = data.get("trip_fare", "")
    else:
        new[MIS_CASH] = data.get(MIS_CASH) or data.get(OLD_CASH_KEY, "")
    return None if new == data else new


def main(argv: list[str]) -> int:
    write = "--write" in argv
    counts: dict[str, list[int]] = {name: [0, 0] for name in PLATFORMS}
    with SessionLocal() as db:
        for row in db.query(Trip).filter(Trip.company_name.in_(PLATFORMS)):
            counts[row.company_name][0] += 1
            new = moved_cash(row.company_name, dict(row.data or {}))
            if new is None:
                continue
            counts[row.company_name][1] += 1
            if write:
                row.data = new   # updated_at and updated_by are kept: no person changed the row
        if write:
            db.commit()
    for name, (rows, changed) in counts.items():
        print(f"{name}: {rows} rows, {changed} {'changed' if write else 'to change'}")
    if not write:
        print("Dry run: nothing was changed. Run with --write to change the rows.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
