"""MongoDB rate list: one fixed fare per billing zone, edited on the Masters page.

MongoDB's roster report names a Billing Zone for every guest; the trip is
billed at the fare of its costliest zone. The billing zones are also the zones
the trip form offers for a MongoDB trip; each says which places it covers, so
that an address in Ghaziabad is filed and billed as "Noida/Gr. Noida/Ghaziabad".
Stored in ``eee_taxi_rate_card`` row 3 (PWC uses row 1, EY row 2).
"""
from __future__ import annotations

import re
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy.orm import Session

from app.services.eee_taxi_mis_zones import CardZone, canonical_zone, named_zones, settle_covers
from app.services.rate_cards import CardType, read_card

MONGODB = "MongoDB"
MONGODB_RATE_ID = 3
MAX_ZONES = 40
# What a row saved before 25 Dec 2026 starts with; after that the master says. Read off the trips billed since 1 Oct 2026:
# Noida, Greater Noida and Ghaziabad at 1445 (256 of 260), Faridabad and Bahadurgarh at 1050 (68 of 69).
COVERS = {"Noida/Gr. Noida/Ghaziabad": "Noida, Greater Noida, Ghaziabad", "NCR (Ex UP)": "Faridabad, Bahadurgarh"}


def zone_key(zone: str) -> str:
    """'Gr. Gurgaon' and 'gr gurgaon' are the same zone."""
    return re.sub(r"[^a-z0-9]", "", (zone or "").lower())


class MongoZoneRate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    zone: str = Field(min_length=1, max_length=60)
    covers: str | None = Field(default=None, max_length=200)   # places billed at this zone, comma separated
    fare: Decimal = Field(gt=0, le=100000, decimal_places=2)

    @field_validator("zone")
    @classmethod
    def has_letters(cls, value: str) -> str:
        if not zone_key(value):
            raise ValueError("Zone name needs letters or digits.")
        return value


def _default_zones() -> list[MongoZoneRate]:
    return [MongoZoneRate(zone=zone, fare=Decimal(fare)) for zone, fare in (
        ("Delhi", 1145), ("Gr. Gurgaon", 750), ("Gurgaon", 725),
        ("Noida/Gr. Noida/Ghaziabad", 1445), ("NCR (Ex UP)", 1050),
    )]


class MongoRateList(BaseModel):
    model_config = ConfigDict(extra="forbid")
    zones: list[MongoZoneRate] = Field(default_factory=_default_zones, min_length=1, max_length=MAX_ZONES)

    @model_validator(mode="after")
    def no_repeats(self):
        keys = [zone_key(row.zone) for row in self.zones]
        repeated = next((row.zone for row, key in zip(self.zones, keys) if keys.count(key) > 1), None)
        if repeated:
            raise ValueError(f"Zone '{repeated}' is in the list twice.")
        settle_covers(self.zones, "zone", COVERS)
        return self

    def row_for(self, zone: str) -> MongoZoneRate | None:
        """The row of a billing zone, or the one that covers the place."""
        key = zone_key(canonical_zone(zone))
        return (next((row for row in self.zones if key and zone_key(canonical_zone(row.zone)) == key), None)
                or next((row for row in self.zones if key and key in map(zone_key, named_zones(row.covers))), None))

    def fare_for(self, zone: str) -> Decimal | None:
        row = self.row_for(zone)
        return row.fare if row else None

    def trip_zones(self) -> list[CardZone]:
        """The zones a MongoDB trip is filed under, each with its fare and the places it covers that its name does not say."""
        found = []
        for row in self.zones:
            said, covers = named_zones(row.zone.replace("/", ",")), named_zones(row.covers)
            more = ", ".join(place for place in covers if place not in said)
            found.append(CardZone(canonical_zone(row.zone), f"Rs {row.fare.normalize():,f}" + (f" · {more}" if more else ""), covers))
        return found

    def costliest(self, zones: list[str]) -> tuple[str, Decimal | None, list[str]]:
        """The zone a cab is billed at when its guests are billed in several: the costliest, as the list names it, with
        its fare. No fare when one of them is not on the list (they come back third), since that one might be the
        costliest."""
        named = list(dict.fromkeys(zone for zone in zones if zone))
        rows = [self.row_for(zone) for zone in named]
        unknown = [zone for zone, row in zip(named, rows) if row is None]
        if unknown or not rows:
            return (named[0] if named else ""), None, unknown
        billed = max(rows, key=lambda row: row.fare)
        return billed.zone, billed.fare, []


CARD = CardType(key="mongo", rate_id=MONGODB_RATE_ID, client=MONGODB, model=MongoRateList, default=MongoRateList,
                labels={"covers": "also covers"})


def get_mongodb_rates(db: Session) -> MongoRateList:
    return read_card(db, CARD)
