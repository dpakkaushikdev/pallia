"""What each master is used for (the user, 18 Dec 2026: "each master should have a dashboard"): the month's MIS trips
priced by each rate card, the client entities of each profile, the cost centres against the cabs of the vehicle
master. Figures only: nothing here changes a master. The vehicle and driver masters count their own rows on the page.

**A master's figures ride with the master's own read** (Q-15, 25 Dec 2026): its page asks for the master with
``?figures=1`` and ``beside`` lays that one master's part over the reply, so that opening a master is one request. Until
then the page read every master and then all the figures, thirteen requests an open. ``summary`` is every part at once
(``GET /api/eee-taxi/masters/summary``); a page left open in someone's browser still asks for it."""
from __future__ import annotations

from datetime import date

from loguru import logger
from sqlalchemy import Numeric, case, cast, func
from sqlalchemy.orm import Session

from app.models import EeeTaxiMisTrip as Trip
from app.models import EeeTaxiRateCard, User
from app.services import eee_user_groups
from app.services.eee_rights import MASTER_PAGES, SEE, allowed
from app.services.eee_taxi_client_master import client_master_response
from app.services.eee_taxi_clients import is_local
from app.services.ey_clients import ey_is_local
from app.services.eee_taxi_cost_centres import get_cost_centre_state
from app.services.eee_taxi_mis_query import _closed, field, ist_today
from app.services.eee_taxi_vehicles import get_vehicle_rows
from app.services.rate_cards import cards as rate_cards

PROFILES = ("pwc", "ey")
_EMPTY = {"trips": 0, "closed": 0, "fare": 0, "kms": 0, "avg": 0, "avg_kms": 0, "types": {}}


def _sum(key: str):
    return func.coalesce(func.sum(cast(func.nullif(field(key), ""), Numeric(16, 2))), 0)


def _when(row) -> dict:
    return {"updated_by": row.updated_by if row else None,
            "updated_at": row.updated_at.isoformat() + "Z" if row is not None and row.updated_at else None}


def trips_by_client(db: Session, first: date, last: date, only: str | None = None) -> dict[str, dict]:
    """The period's MIS trips by client: how many, how many closed, their Trip Fare and kms, and the trip types
    (P2P, Rental, Km to Km, ...) they split into. Uber and Rapido days are clients here too; the page picks.
    ``only``: one client's alone, which is all that one rate card's page shows."""
    # The trip type is built ONCE and that one expression both read and grouped by. Built twice it carries two sets of
    # parameters, which Postgres takes for two columns ("must appear in the GROUP BY clause") and SQLite does not: these
    # figures had never shown on live from the day they were written, 18 Dec 2026, until 26 Dec 2026.
    kind = field("trip_type")
    asked = (db.query(Trip.company_name, kind, func.count(Trip.id), func.sum(case((_closed(), 1), else_=0)),
                      _sum("trip_fare"), _sum("total_kms"))
             .filter(Trip.trip_date >= first, Trip.trip_date <= last))
    if only is not None:
        asked = asked.filter(Trip.company_name == only)
    rows = asked.group_by(Trip.company_name, kind).all()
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


def _month(today: date | None) -> tuple[date, date, dict]:
    today = today or ist_today()
    first = today.replace(day=1)
    return first, today, {"month": first.isoformat()[:7], "from": first.isoformat(), "to": today.isoformat()}


def _card(db: Session, card, clients: dict[str, dict]) -> dict:
    return {"client": card.client, **_when(db.get(EeeTaxiRateCard, card.rate_id)), **clients.get(card.client, _EMPTY)}


def _entities(db: Session) -> dict:
    entities = {}
    for profile in PROFILES:
        got = client_master_response(db, profile)
        # EY is billed from Haryana and PWC from Delhi: "local" is the state that invoice is raised in.
        same_state = ey_is_local if profile == "ey" else is_local
        local = sum(1 for row in got["rows"] if same_state(row["gstin"]))
        entities[profile] = {"entities": len(got["rows"]), "local": local, "other": len(got["rows"]) - local,
                             "updated_by": got["updated_by"], "updated_at": got["updated_at"]}
    return entities


def _cost_centres(db: Session) -> dict:
    state = get_cost_centre_state(db)
    cabs = {row.vehicle_no for row in get_vehicle_rows(db)}
    named = {row.vehicle_no for row in state.rows}
    return {"count": len(state.rows), "cabs": len(cabs), "with": len(cabs & named), "without": sorted(cabs - named),
            "not_in_master": len(named - cabs), "updated_by": state.updated_by,
            "updated_at": state.updated_at.isoformat() + "Z" if state.updated_at else None}


def summary(db: Session, today: date | None = None) -> dict:
    first, today, month = _month(today)
    clients = trips_by_client(db, first, today)
    return {**month, "clients": clients, "cards": {key: _card(db, card, clients) for key, card in rate_cards().items()},
            "entities": _entities(db), "cost_centres": _cost_centres(db)}


ENTITIES, COST_CENTRES = "entities", "cost_centres"   # the two parts that are not a rate card


def figures(db: Session, part: str, today: date | None = None) -> dict | None:
    """One master's own figures, in the summary's shape with that part alone: a rate card by its key (its client's trips
    of the month so far, in one query of that client's trips), ``ENTITIES`` or ``COST_CENTRES``."""
    if part == ENTITIES:
        return {"entities": _entities(db)}
    if part == COST_CENTRES:
        return {"cost_centres": _cost_centres(db)}
    card = rate_cards().get(part)
    if card is None:
        return None
    first, today, month = _month(today)
    return {**month, "cards": {part: _card(db, card, trips_by_client(db, first, today, card.client))}}


def beside(db: Session, user: User, part: str, reply: dict) -> dict:
    """A master's own reply with its figures beside it, for a page that asked for both in one request.

    The master is a list the forms need and open to every account; its figures are a client's trips and revenue, and only
    for whoever sees a master (``MASTER_PAGES``, the rule of ``/masters/summary``). **The reply is built before this is
    called and never waits on the figures**: one that cannot be read is logged and left out, as the page has always drawn
    a master without them."""
    try:
        if allowed(eee_user_groups.rights_for(db, user), MASTER_PAGES, SEE):
            return {**reply, "figures": figures(db, part)}
    except Exception as error:      # noqa: BLE001 - a broken figure must not cost the master's own read
        logger.warning(f"masters: the figures of {part} could not be read ({error})")
        db.rollback()
    return reply
