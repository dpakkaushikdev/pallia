"""What each master is used for (the user, 18 Dec 2026: "each master should have a dashboard"): the month's MIS trips
priced by each rate card, the client entities of each profile, the cost centres against the cabs of the vehicle
master; one read for the Masters page (``GET /api/eee-taxi/masters/summary``, ``app/static/eee_masters.js``).
Figures only: nothing here changes a master. The vehicle and driver masters count their own rows on the page."""
from __future__ import annotations

from datetime import date

from sqlalchemy import Numeric, case, cast, func
from sqlalchemy.orm import Session

from app.models import EeeTaxiMisTrip as Trip
from app.models import EeeTaxiRateCard
from app.services.capgemini_rates import CAPGEMINI, CAPGEMINI_RATE_ID
from app.services.dalmia_rates import DALMIA, DALMIA_RATE_ID
from app.services.decathlon_rates import DECATHLON, DECATHLON_RATE_ID
from app.services.eee_taxi_client_master import client_master_response
from app.services.eee_taxi_clients import is_local
from app.services.eee_taxi_cost_centres import get_cost_centre_state
from app.services.eee_taxi_mis_fares import EY, PWC
from app.services.eee_taxi_mis_query import _closed, field, ist_today
from app.services.eee_taxi_vehicles import get_vehicle_rows
from app.services.ey_rates import EY_RATE_ID
from app.services.mongodb_rates import MONGODB_RATE_ID

MONGODB = "MongoDB"
# Each rate master on the page: its row of eee_taxi_rate_card (for who changed it last) and its MIS client name.
CARDS = {"pwc": (1, PWC), "ey": (EY_RATE_ID, EY), "mongo": (MONGODB_RATE_ID, MONGODB), "capgemini": (CAPGEMINI_RATE_ID, CAPGEMINI),
         "dalmia": (DALMIA_RATE_ID, DALMIA), "decathlon": (DECATHLON_RATE_ID, DECATHLON)}
PROFILES = ("pwc", "ey")
_EMPTY = {"trips": 0, "closed": 0, "fare": 0, "kms": 0, "avg": 0, "avg_kms": 0, "types": {}}


def _sum(key: str):
    return func.coalesce(func.sum(cast(func.nullif(field(key), ""), Numeric(16, 2))), 0)


def _when(row) -> dict:
    return {"updated_by": row.updated_by if row else None,
            "updated_at": row.updated_at.isoformat() + "Z" if row is not None and row.updated_at else None}


def trips_by_client(db: Session, first: date, last: date) -> dict[str, dict]:
    """The period's MIS trips by client: how many, how many closed, their Trip Fare and kms, and the trip types
    (P2P, Rental, Km to Km, ...) they split into. Uber and Rapido days are clients here too; the page picks."""
    rows = (db.query(Trip.company_name, field("trip_type"), func.count(Trip.id), func.sum(case((_closed(), 1), else_=0)),
                     _sum("trip_fare"), _sum("total_kms"))
            .filter(Trip.trip_date >= first, Trip.trip_date <= last)
            .group_by(Trip.company_name, field("trip_type")).all())
    out: dict[str, dict] = {}
    for company, trip_type, trips, closed, fare, kms in rows:
        client = out.setdefault(company or "", {"trips": 0, "closed": 0, "fare": 0.0, "kms": 0.0, "types": {}})
        client["trips"] += trips
        client["closed"] += int(closed or 0)
        client["fare"] += float(fare or 0)
        client["kms"] += float(kms or 0)
        if trip_type:
            client["types"][str(trip_type)] = client["types"].get(str(trip_type), 0) + trips
    for client in out.values():
        client["fare"] = round(client["fare"])
        client["avg"] = round(client["fare"] / client["trips"]) if client["trips"] else 0
        client["avg_kms"] = round(client["kms"] / client["trips"], 1) if client["trips"] else 0
        client["kms"] = round(client["kms"])
    return out


def summary(db: Session, today: date | None = None) -> dict:
    today = today or ist_today()
    first = today.replace(day=1)
    clients = trips_by_client(db, first, today)
    cards = {key: {"client": client, **_when(db.get(EeeTaxiRateCard, row_id)), **clients.get(client, _EMPTY)}
             for key, (row_id, client) in CARDS.items()}
    entities = {}
    for profile in PROFILES:
        got = client_master_response(db, profile)
        local = sum(1 for row in got["rows"] if is_local(row["gstin"]))
        entities[profile] = {"entities": len(got["rows"]), "local": local, "other": len(got["rows"]) - local,
                             "updated_by": got["updated_by"], "updated_at": got["updated_at"]}
    state = get_cost_centre_state(db)
    cabs = {row.vehicle_no for row in get_vehicle_rows(db)}
    named = {row.vehicle_no for row in state.rows}
    cost_centres = {"count": len(state.rows), "cabs": len(cabs), "with": len(cabs & named), "without": sorted(cabs - named),
                    "not_in_master": len(named - cabs), "updated_by": state.updated_by,
                    "updated_at": state.updated_at.isoformat() + "Z" if state.updated_at else None}
    return {"month": first.isoformat()[:7], "from": first.isoformat(), "to": today.isoformat(),
            "clients": clients, "cards": cards, "entities": entities, "cost_centres": cost_centres}
