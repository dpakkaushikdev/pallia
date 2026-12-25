"""What the trip form remembers, so that a booking is picked and not typed again (Q-13, 25 Dec 2026).

Counted on the 679 trips the dispatchers had typed since 8 December: 6 in 10 pick-up and drop places were ones that client
had used before and 58% of the guests were known, while a whole route came back from one booking to the next only once in
seventy. So it is each client's places and guests that are remembered; the zone comes with the place.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import timedelta

from sqlalchemy.orm import Session

from app.models import EeeTaxiMisTrip as Trip
from app.services.eee_taxi_mis_query import ist_today
from app.services.eee_taxi_mis_zones import OTHERS, PLATFORMS, zone_on_card

WINDOW_DAYS = 120       # a client's places and guests are read from its latest trips
TRIPS = 1000
PLACES, GUESTS, OWN_PLACES = 400, 500, 4
SURE = 0.8              # a place filed under several zones offers one only when it is nearly always that one
LATELY_DAYS, LATELY_TRIPS, CLIENTS = 45, 40, 5
# Repeat last trip: the DS number, the driver and the cab are left to fill in, as they are another one nearly every time.
REPEATED = ("date", "company_name", "company_other", "guard_route", "guest_name", "hired", "pickup_address", "pickup_zone",
            "pickup_time", "drop_location", "drop_zone", "dalmia_location")


def _key(text: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def _zone(company: str, typed: str | None) -> str:
    """The zone of an old trip as the client's rate card names it now: one its card does not have is not offered again. A
    package typed in the box by mistake ("8/80") is no zone."""
    zone = zone_on_card(company, typed or "")
    return zone if any(ch.isalpha() for ch in zone) else ""


def client_memory(db: Session, company: str) -> dict:
    """A client's places, the most used first, as [address, zone, times], and its guests, the latest first, as
    [name, [their own places, by position in the list]]."""
    if not company or company in PLATFORMS or company == OTHERS:
        return {"places": [], "guests": []}
    asked = [Trip.data[key].as_string() for key in ("guest_name", "pickup_address", "pickup_zone", "drop_location", "drop_zone")]
    rows = (db.query(*asked).filter(Trip.company_name == company, Trip.trip_date >= ist_today() - timedelta(days=WINDOW_DAYS))
            .order_by(Trip.trip_date.desc(), Trip.created_at.desc()).limit(TRIPS).all())
    places: dict[str, dict] = {}
    guests: dict[str, dict] = {}
    for name, pickup, pickup_zone, drop, drop_zone in rows:
        ends = []
        for address, zone in ((pickup, pickup_zone), (drop, drop_zone)):
            key = _key(address)
            if not key:
                continue
            place = places.setdefault(key, {"text": " ".join(address.split()), "times": 0, "zones": Counter()})
            place["times"] += 1
            if filed := _zone(company, zone):
                place["zones"][filed] += 1
            ends.append(key)
        if _key(name):
            guest = guests.setdefault(_key(name), {"name": " ".join(name.split()), "ends": []})
            guest["ends"] += [key for key in ends if key not in guest["ends"]]
    kept = sorted(places, key=lambda key: -places[key]["times"])[:PLACES]
    at = {key: number for number, key in enumerate(kept)}
    return {"places": [[places[key]["text"], _sure(places[key]["zones"]), places[key]["times"]] for key in kept],
            "guests": [[guest["name"], [at[key] for key in guest["ends"] if key in at][:OWN_PLACES]]
                       for guest in list(guests.values())[:GUESTS]]}


def _sure(zones: Counter) -> str:
    if not zones:
        return ""
    zone, times = zones.most_common(1)[0]
    return zone if times >= SURE * sum(zones.values()) else ""


def booked_lately(db: Session, email: str) -> dict:
    """The clients this person booked for lately, the latest first, and what Repeat last trip starts from."""
    rows = (db.query(Trip.id, Trip.company_name)
            .filter(Trip.trip_date >= ist_today() - timedelta(days=LATELY_DAYS), Trip.created_by == email,
                    Trip.source == "manual", Trip.company_name.notin_(PLATFORMS))
            .order_by(Trip.created_at.desc()).limit(LATELY_TRIPS).all())
    if not rows:
        return {"clients": [], "last": None}
    data = db.query(Trip.data).filter(Trip.id == rows[0].id).scalar() or {}
    return {"clients": list(dict.fromkeys(row.company_name for row in rows))[:CLIENTS],
            "last": {key: data.get(key) or "" for key in REPEATED}}
