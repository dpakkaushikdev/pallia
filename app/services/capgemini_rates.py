"""Capgemini rate master: the fare of a Capgemini trip, edited on the Masters page.

The user's rules (8 Dec 2026): a trip with Noida or Ghaziabad as its pickup or drop
zone is 1200 whatever the kms; otherwise up to 25 km is 850 and 26 to 60 km is 900;
above 60 km the fare is typed by hand. A guard route adds 350. Stored in
``eee_taxi_rate_card`` row 4 (PWC 1, EY 2, MongoDB 3).
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy.orm import Session

from app.models import EeeTaxiRateCard
from app.services.eee_taxi_mis_zones import ZONES, canonical_zone
from app.services.eee_taxi_rates import get_edit_password_hash

CAPGEMINI = "Capgemini"
CAPGEMINI_RATE_ID = 4
MAX_SLABS = 10


class KmSlab(BaseModel):
    model_config = ConfigDict(extra="forbid")
    up_to_km: Decimal = Field(gt=0, le=10000, decimal_places=2)
    fare: Decimal = Field(gt=0, le=100000, decimal_places=2)


def _default_slabs() -> list[KmSlab]:
    return [KmSlab(up_to_km=Decimal(25), fare=Decimal(850)), KmSlab(up_to_km=Decimal(60), fare=Decimal(900))]


class CapgeminiRates(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # A trip that starts or ends in one of these zones is billed the flat fare, whatever the kms.
    flat_zones: list[str] = Field(default_factory=lambda: ["Noida", "Ghaziabad"], max_length=len(ZONES))
    flat_fare: Decimal = Field(default=Decimal(1200), gt=0, le=100000, decimal_places=2)
    # Otherwise the first slab the kms fit in; beyond the last one the fare is typed by hand.
    slabs: list[KmSlab] = Field(default_factory=_default_slabs, min_length=1, max_length=MAX_SLABS)
    guard_fare: Decimal = Field(default=Decimal(350), ge=0, le=100000, decimal_places=2)

    @field_validator("flat_zones")
    @classmethod
    def known_zones(cls, zones: list[str]) -> list[str]:
        named = [canonical_zone(zone) for zone in zones if zone.strip()]
        unknown = [zone for zone in named if zone not in ZONES]
        if unknown:
            raise ValueError(f"'{unknown[0]}' is not a zone of the MIS ({', '.join(ZONES)}).")
        return list(dict.fromkeys(named))

    @model_validator(mode="after")
    def rising_slabs(self):
        kms = [slab.up_to_km for slab in self.slabs]
        if kms != sorted(set(kms)):
            raise ValueError("Each km slab must go further than the one before it.")
        return self

    def base_fare(self, pickup_zone: str, drop_zone: str, total_kms: str) -> Decimal | None:
        """The fare before the guard, or None when it is to be typed by hand (or the kms are not in yet)."""
        if {canonical_zone(pickup_zone), canonical_zone(drop_zone)} & set(self.flat_zones):
            return self.flat_fare
        try:
            kms = Decimal(total_kms)
        except (InvalidOperation, TypeError):
            return None
        return next((slab.fare for slab in self.slabs if kms <= slab.up_to_km), None)

    def fare(self, pickup_zone: str, drop_zone: str, total_kms: str, guard_route: bool) -> Decimal | None:
        base = self.base_fare(pickup_zone, drop_zone, total_kms)
        if base is None:
            return None
        return base + (self.guard_fare if guard_route else Decimal(0))


def get_capgemini_rates(db: Session) -> CapgeminiRates:
    row = db.get(EeeTaxiRateCard, CAPGEMINI_RATE_ID)
    return CapgeminiRates.model_validate(row.rates) if row and row.rates else CapgeminiRates()


def capgemini_rate_response(db: Session) -> dict:
    row = db.get(EeeTaxiRateCard, CAPGEMINI_RATE_ID)
    return {
        "rates": get_capgemini_rates(db).model_dump(mode="json"),
        "zones": list(ZONES),
        "updated_by": row.updated_by if row else None,
        "updated_at": row.updated_at.isoformat() + "Z" if row and row.updated_at else None,
        "has_edit_password": bool(get_edit_password_hash(db)),
    }


def save_capgemini_rates(db: Session, rates: CapgeminiRates, editor: str) -> None:
    row = db.get(EeeTaxiRateCard, CAPGEMINI_RATE_ID)
    if row is None:
        row = EeeTaxiRateCard(id=CAPGEMINI_RATE_ID)
        db.add(row)
    row.rates = rates.model_dump(mode="json")
    row.updated_by = editor
    row.updated_at = datetime.utcnow()
    db.commit()
