"""MongoDB rate list: one fixed fare per billing zone, edited on the Masters page.

MongoDB's roster report names a Billing Zone for every guest; the trip is
billed at the fare of its costliest zone. Stored in ``eee_taxi_rate_card``
row 3 (PWC uses row 1, EY row 2).
"""
from __future__ import annotations

import re
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy.orm import Session

from app.services.rate_cards import CardType, read_card

MONGODB = "MongoDB"
MONGODB_RATE_ID = 3
MAX_ZONES = 40


def zone_key(zone: str) -> str:
    """'Gr. Gurgaon' and 'gr gurgaon' are the same zone."""
    return re.sub(r"[^a-z0-9]", "", (zone or "").lower())


class MongoZoneRate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    zone: str = Field(min_length=1, max_length=60)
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
        return self

    def fare_for(self, zone: str) -> Decimal | None:
        key = zone_key(zone)
        return next((row.fare for row in self.zones if zone_key(row.zone) == key), None)

    def costliest(self, zones: list[str]) -> tuple[str, Decimal | None, list[str]]:
        """The zone a cab is billed at when its guests are billed in several: the costliest, with its fare. No fare
        when one of them is not on the list (they come back third), since that one might be the costliest."""
        named = list(dict.fromkeys(zone for zone in zones if zone))
        priced = [(self.fare_for(zone), zone) for zone in named]
        unknown = [zone for fare, zone in priced if fare is None]
        if unknown or not priced:
            return (named[0] if named else ""), None, unknown
        fare, zone = max(priced, key=lambda pair: pair[0])
        return zone, fare, []


CARD = CardType(key="mongo", rate_id=MONGODB_RATE_ID, client=MONGODB, model=MongoRateList, default=MongoRateList)


def get_mongodb_rates(db: Session) -> MongoRateList:
    return read_card(db, CARD)
