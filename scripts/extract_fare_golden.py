"""Freeze real MIS trips and their billed fares as the golden corpus the fare engines are tested against (Q-1, 24 Dec 2026).

    python -m scripts.extract_fare_golden [--from 2026-10-01] [--to 2026-12-23] [--cap 500] [--out tests/fixtures/fare_golden.json]

Read-only: it reads the six rate cards, the vehicle master's makes and the MIS trips of the window through the app's own
engine (so with no override it reads LIVE), prices each trip with the engines as they stand today, and writes a fixture
of what the engine reads and what was billed. ``tests/test_fare_golden.py`` seeds the frozen rate cards into a throwaway
database and asserts that every trip the engine reproduced on the day it was frozen is still reproduced.

What goes in the file: the trip's id and date, the client, the trip type (inferred for a trip loaded from the sheet,
which carries none), the pricing inputs (zones, times, duration, km, package, vehicle model, Dalmia location, guard route,
the MongoDB direction) and the fare. No guest, driver, address, cab or route number: nothing personal.

The billed fare is the trip's Trip Fare. For the months the team billed from their sheet that is the figure invoiced; for
December 2026 on it is mostly the engine's own answer, kept because the engine must keep giving it. A trip the engine
does not reproduce today (a fare typed by hand, an outstation, a Non EV, a trip whose type could not be told) is kept
with ``agrees`` false so the gap is visible and counted, and the test does not assert it.
"""
from __future__ import annotations

import argparse
import json
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import EeeTaxiMisTrip, EeeTaxiRateCard
from app.services import decathlon_rates as dec
from app.services.capgemini_rates import CAPGEMINI
from app.services.dalmia_rates import AIRPORT, DALMIA
from app.services.decathlon_rates import DECATHLON
from app.services.eee_taxi_mis import MisTrip
from app.services.eee_taxi_mis_fares import ENGINES, EY, P2P, PWC, RENTAL, quote, rental_package_fares, with_cab_model
from app.services.mongodb_rates import MONGODB

CLIENTS = (PWC, EY, DALMIA, DECATHLON, CAPGEMINI, MONGODB)
RATE_ROWS = {client: engine.card.rate_id for client, engine in ENGINES.items()}
# The fields the engines read off a trip, and nothing else.
INPUTS = ("trip_type", "pickup_zone", "drop_zone", "pickup_time", "drop_time", "trip_duration", "total_kms", "package",
          "vehicle_model", "dalmia_location", "guard_route", "hired")
DEFAULT_OUT = Path("tests") / "fixtures" / "fare_golden.json"


def _number(value: str) -> Decimal | None:
    try:
        return Decimal(str(value).replace(",", "").strip())
    except (InvalidOperation, ValueError):
        return None


def infer_trip_type(db: Session, trip: MisTrip) -> str:
    """A trip loaded from the sheet carries no Trip Type; the one its fields point at. A wrong guess only costs that
    trip its place among the agreeing rows."""
    if trip.trip_type:
        return trip.trip_type
    zones = (trip.pickup_zone, trip.drop_zone)
    package = _number(trip.package)
    if trip.company_name in (PWC, EY):
        return RENTAL if package is not None and int(package) in rental_package_fares(db, trip.company_name) else P2P
    if trip.company_name == DALMIA:
        return P2P if AIRPORT in zones else RENTAL
    if trip.company_name == DECATHLON:
        if AIRPORT in zones:
            return dec.AIRPORT_TRANSFER
        return RENTAL if package is not None and int(package) in rental_package_fares(db, DECATHLON) else dec.KM_TO_KM
    return ""


def mongodb_direction(trip: MisTrip) -> str:
    """The MongoDB uploader writes "Login ..." or "Logout ..." first in the remarks; the billing zone is the pick-up's on a
    login and the drop's on a logout."""
    first = (trip.remarks or "").split(" ")[0].lower()
    return first if first in ("login", "logout") else ""


def price(db: Session, row: dict) -> tuple[Decimal | None, str]:
    """The engine's fare for a golden row: the MIS's own ``quote``, for every client. Shared by the extractor and the test."""
    fields = {key: row.get(key, "") for key in INPUTS}
    # The MongoDB uploader writes the direction first in the remarks; the corpus keeps that one word and no remarks.
    trip = MisTrip(date=row["date"], company_name=row["company"], remarks=row.get("direction", "").title(), **fields)
    got = quote(db, trip)
    return got.fare, got.note


def _text(value: Decimal) -> str:
    """'900', '2112.5': plain digits, never Decimal's '9E+2'."""
    return format(value.quantize(Decimal("0.01")).normalize(), "f")


def _agrees(engine: Decimal | None, billed: Decimal | None) -> bool:
    return engine is not None and billed is not None and engine.quantize(Decimal("0.01")) == billed.quantize(Decimal("0.01"))


def golden_row(db: Session, stored: EeeTaxiMisTrip) -> dict | None:
    trip = MisTrip(**stored.data)
    billed = _number(trip.trip_fare)
    if billed is None or billed <= 0:
        return None
    priced = with_cab_model(db, trip)   # an own cab's model from the master, frozen into the row
    inferred = not trip.trip_type
    priced = priced.model_copy(update={"trip_type": infer_trip_type(db, priced)})
    row = {"id": stored.id, "date": trip.date, "company": trip.company_name}
    row.update({key: getattr(priced, key) for key in INPUTS if getattr(priced, key)})
    if inferred and row.get("trip_type"):
        row["trip_type_inferred"] = True
    if trip.company_name == MONGODB and (direction := mongodb_direction(trip)):
        row["direction"] = direction
    row["billed"] = _text(billed)
    engine, note = price(db, row)
    row["engine"] = _text(engine) if engine is not None else None
    row["note"] = note
    row["agrees"] = _agrees(engine, billed)
    return row


def extract(db: Session, start: date, end: date, cap: int) -> dict:
    cards = {}
    for company, rate_id in RATE_ROWS.items():
        stored = db.get(EeeTaxiRateCard, rate_id)
        cards[str(rate_id)] = {"company": company, "rates": stored.rates if stored else None}
    rows: list[dict] = []
    summary: dict[str, dict] = {}
    for company in CLIENTS:
        query = (db.query(EeeTaxiMisTrip)
                 .filter(EeeTaxiMisTrip.company_name == company,
                         EeeTaxiMisTrip.trip_date >= start, EeeTaxiMisTrip.trip_date <= end)
                 .order_by(EeeTaxiMisTrip.trip_date.desc(), EeeTaxiMisTrip.id))
        if cap:
            query = query.limit(cap)
        kept = [row for stored in query for row in [golden_row(db, stored)] if row]
        rows.extend(kept)
        agree = sum(1 for r in kept if r["agrees"])
        no_fare = sum(1 for r in kept if r["engine"] is None)
        summary[company] = {"trips": len(kept), "agree": agree, "disagree": len(kept) - agree - no_fare, "no_fare": no_fare}
    return {"frozen_on": date.today().isoformat(), "window": [start.isoformat(), end.isoformat()], "cap": cap,
            "rate_cards": cards, "summary": summary, "trips": rows}


def write(fixture: dict, out: Path) -> None:
    """One trip a line, so a diff of the file reads trip by trip."""
    out.parent.mkdir(parents=True, exist_ok=True)
    head = {key: fixture[key] for key in ("frozen_on", "window", "cap", "rate_cards", "summary")}
    text = json.dumps(head, indent=1, ensure_ascii=False)
    lines = ",\n".join("  " + json.dumps(row, ensure_ascii=False, separators=(",", ":")) for row in fixture["trips"])
    out.write_text(text[:-2] + ',\n "trips": [\n' + lines + "\n ]\n}\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--from", dest="start", type=date.fromisoformat, default=date(2026, 10, 1))
    parser.add_argument("--to", dest="end", type=date.fromisoformat, default=date.today() - timedelta(days=1))
    parser.add_argument("--cap", type=int, default=500, help="newest trips a client (0 = every trip in the window)")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    with SessionLocal() as db:
        fixture = extract(db, args.start, args.end, args.cap)
    write(fixture, args.out)
    print(f"{len(fixture['trips'])} trips, {args.start} to {args.end}, written to {args.out}")
    for company, s in fixture["summary"].items():
        print(f"  {company:10} trips {s['trips']:4}  agree {s['agree']:4}  disagree {s['disagree']:4}  no fare {s['no_fare']:4}")


if __name__ == "__main__":
    main()
