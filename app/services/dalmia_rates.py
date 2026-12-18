"""Dalmia rate card: the fare of a Dalmia trip, edited on the Masters page (the user, 10 Dec 2026, from Dalmia Bharat's sheet).

* Spot rental (Trip Type Rental): 4 hrs / 40 km or 8 hrs / 80 km by vehicle, with an extra km and an extra hour rate.
  The switch from 4/40 to 8/80 is PWC's rule (``eee_taxi_mis_fares._dalmia``). A rental whose **pick-up or drop time**
  falls in 11 pm to 5 am takes the night charge (``night_charge``, 200, edited on the master; the user, 18 Dec 2026).
* Airport transfer (Trip Type P2P, one end at the Airport): a fixed fare by Dalmia location and vehicle.
* Outstation (extra km, night allowance) is kept for later: an outstation fare is typed by hand.
* Non EV has no rates: its fare is typed by hand.

The vehicle types and locations are the sheet's and fixed; their figures are edited. Stored in ``eee_taxi_rate_card``
row 5 (PWC 1, EY 2, MongoDB 3, Capgemini 4).
"""
from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy.orm import Session

from loguru import logger
from pydantic import ValidationError

from app.models import EeeTaxiRateCard
from app.services.eee_taxi_rates import get_edit_password_hash

DALMIA = "Dalmia"
DALMIA_RATE_ID = 5
VEHICLES = ("BYD", "MGZS", "Tigor", "Citroen", "Non EV")
LOCATIONS = ("Gurgaon", "Noida", "Greater Noida", "Ghaziabad", "Faridabad",
             "North Delhi", "East Delhi", "South Delhi", "West Delhi", "Central Delhi")
# The MIS zone of the non-airport end that names a Dalmia location by itself (Delhi has five: chosen by hand).
ZONE_LOCATIONS = {"Gurgaon": "Gurgaon", "Noida": "Noida", "Greater Noida": "Greater Noida",
                  "Ghaziabad": "Ghaziabad", "Faridabad": "Faridabad",
                  # The five parts of Delhi are offered as zones on a Dalmia trip (the user, 17 Dec 2026: the zone list is
                  # to reference the rate card), so each names its location by itself.
                  "North Delhi": "North Delhi", "East Delhi": "East Delhi", "South Delhi": "South Delhi",
                  "West Delhi": "West Delhi", "Central Delhi": "Central Delhi"}
# The Pickup Zone and Drop Zone list on a Dalmia trip: the Airport and the rate card's own locations.
ZONE_LIST = ("Airport", *LOCATIONS)

# The night window of the rental night charge. The hours are the user's (18 Dec 2026) and fixed in code, as
# Decathlon's are; only the amount is on the master.
NIGHT_FROM, NIGHT_TO = 23 * 60, 5 * 60


def at_night(minutes: int | None) -> bool:
    """A clock time (minutes after midnight) inside 11 pm to 5 am. 11 pm sharp counts, 5 am sharp does not."""
    return minutes is not None and (minutes >= NIGHT_FROM or minutes < NIGHT_TO)


Fare = Optional[Annotated[Decimal, Field(gt=0, le=100000, decimal_places=2)]]
Rate = Optional[Annotated[Decimal, Field(ge=0, le=10000, decimal_places=2)]]
PackageFare = Optional[Annotated[Decimal, Field(gt=0, le=100000, decimal_places=0)]]   # whole rupees


def _spelled(value: str, names: tuple[str, ...], what: str) -> str:
    """``value`` as the card spells it ('mgzs' -> 'MGZS'); '' stays ''; anything else is refused."""
    key = re.sub(r"[^a-z0-9]", "", (value or "").lower())
    if not key:
        return ""
    for name in names:
        if re.sub(r"[^a-z0-9]", "", name.lower()) == key:
            return name
    raise ValueError(f"'{value}' is not a Dalmia {what} ({', '.join(names)}).")


def vehicle_name(value: str) -> str:
    return _spelled(value, VEHICLES, "vehicle type")


def location_name(value: str) -> str:
    return _spelled(value, LOCATIONS, "location")


def airport_location(pickup_zone: str, drop_zone: str) -> str:
    """The Dalmia location of an airport transfer when the zone of its other end names one; '' otherwise."""
    zones = [pickup_zone, drop_zone]
    if zones.count("Airport") != 1:
        return ""
    return ZONE_LOCATIONS.get(next(zone for zone in zones if zone != "Airport"), "")


def vehicle_type(make: str) -> str:
    """The card's vehicle type of a make in the vehicle master ('TIGOR-EV' -> 'Tigor'); '' when it is none of them."""
    key = re.sub(r"[^A-Z0-9]", "", (make or "").upper())
    # Only these models: another make of the brand (MG Hector, MG Comet) is not on the card and is typed by hand.
    if "TIGOR" in key:
        return "Tigor"
    if "CITROEN" in key or "CITREON" in key or "EC3" in key:      # the master has "CITREON -EC3"
        return "Citroen"
    if "BYD" in key:
        return "BYD"
    if "MGZS" in key or "ZSEV" in key:
        return "MGZS"
    return ""


class DalmiaVehicle(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    rental_small: PackageFare = None       # 4 hrs / 40 km
    rental_large: PackageFare = None       # 8 hrs / 80 km
    extra_km_rate: Rate = None
    extra_hour_rate: Rate = None
    outstation_km_rate: Rate = None        # kept for later, not used yet
    outstation_night: Rate = None          # night allowance on outstation use, kept for later

    @field_validator("name")
    @classmethod
    def known(cls, value: str) -> str:
        name = vehicle_name(value)
        if not name:
            raise ValueError("Each row needs its vehicle type.")
        return name

    @model_validator(mode="after")
    def whole_rental(self):
        rental = (self.rental_small, self.rental_large, self.extra_km_rate, self.extra_hour_rate)
        if any(x is not None for x in rental) and any(x is None for x in rental):
            raise ValueError(f"{self.name}: a spot rental needs both package fares and both extra rates, or none of them.")
        if self.rental_small is not None and self.rental_large <= self.rental_small:
            raise ValueError(f"{self.name}: the larger package's fare must be above the smaller one's.")
        return self

    @property
    def has_rental(self) -> bool:
        return self.rental_small is not None


class DalmiaLocation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    location: str
    fares: dict[str, Fare] = Field(default_factory=dict)    # airport transfer fare by vehicle type; missing = typed by hand

    @field_validator("location")
    @classmethod
    def known(cls, value: str) -> str:
        name = location_name(value)
        if not name:
            raise ValueError("Each airport row needs its location.")
        return name

    @field_validator("fares")
    @classmethod
    def known_vehicles(cls, fares: dict) -> dict:
        return {vehicle_name(name): fare for name, fare in fares.items() if fare is not None}


def _vehicle(name, small=None, large=None, km=None, hour=None, out_km=None, out_night=None) -> DalmiaVehicle:
    return DalmiaVehicle(name=name, rental_small=small, rental_large=large, extra_km_rate=km, extra_hour_rate=hour,
                         outstation_km_rate=out_km, outstation_night=out_night)


def _default_vehicles() -> list[DalmiaVehicle]:
    return [_vehicle("BYD", 1400, 2700, 20, 260, 20, 260), _vehicle("MGZS", 1290, 2150, Decimal("17.9"), 180, Decimal("17.9"), 250),
            _vehicle("Tigor", 900, 1600, 15, 150, 15, 200), _vehicle("Citroen", 900, 1700, Decimal("14.5"), 150, Decimal("14.5"), 200),
            _vehicle("Non EV")]


def _default_airport() -> list[DalmiaLocation]:
    sheet = {   # Tigor, Citroen, MGZS-EV, BYD E6
        "Gurgaon": (700, 900, 950, 950), "Noida": (1000, 1150, 1450, 1500), "Greater Noida": (1300, 1400, 1600, 1600),
        "Ghaziabad": (1300, 1400, 1600, 1600), "Faridabad": (900, 900, 1200, 1200), "North Delhi": (900, 900, 1100, 1100),
        "East Delhi": (900, 900, 1000, 1000), "South Delhi": (500, 600, 900, 900), "West Delhi": (900, 900, 1000, 1000),
        "Central Delhi": (500, 600, 900, 900),
    }
    return [DalmiaLocation(location=place, fares=dict(zip(("Tigor", "Citroen", "MGZS", "BYD"), map(Decimal, fares))))
            for place, fares in sheet.items()]


class DalmiaRates(BaseModel):
    model_config = ConfigDict(extra="forbid")
    small_hours: int = Field(default=4, gt=0, le=24)
    small_kms: int = Field(default=40, gt=0, le=2000)
    large_hours: int = Field(default=8, gt=0, le=24)
    large_kms: int = Field(default=80, gt=0, le=2000)
    # On a rental whose pick-up or drop time falls in 11 pm to 5 am (the user, 18 Dec 2026). A card saved before
    # that date has no such key and takes this default; 0 turns the charge off.
    night_charge: Rate = Decimal(200)
    vehicles: list[DalmiaVehicle] = Field(default_factory=_default_vehicles, max_length=len(VEHICLES))
    airport: list[DalmiaLocation] = Field(default_factory=_default_airport, max_length=len(LOCATIONS))

    @model_validator(mode="after")
    def every_one_once(self):
        if sorted(v.name for v in self.vehicles) != sorted(VEHICLES):
            raise ValueError(f"The card has one row for each vehicle type: {', '.join(VEHICLES)}.")
        if sorted(p.location for p in self.airport) != sorted(LOCATIONS):
            raise ValueError(f"The card has one airport row for each location: {', '.join(LOCATIONS)}.")
        if self.small_hours >= self.large_hours or self.small_kms >= self.large_kms:
            raise ValueError("The larger rental package must have more hours and more kms than the smaller one.")
        self.vehicles = sorted(self.vehicles, key=lambda v: VEHICLES.index(v.name))
        self.airport = sorted(self.airport, key=lambda p: LOCATIONS.index(p.location))
        return self

    def vehicle(self, name: str) -> DalmiaVehicle | None:
        return next((v for v in self.vehicles if v.name == name), None)

    def airport_fare(self, location: str, vehicle: str) -> Decimal | None:
        row = next((p for p in self.airport if p.location == location), None)
        return row.fares.get(vehicle) if row else None


def get_dalmia_rates(db: Session) -> DalmiaRates:
    row = db.get(EeeTaxiRateCard, DALMIA_RATE_ID)
    if not (row and row.rates):
        return DalmiaRates()
    try:
        return DalmiaRates.model_validate(row.rates)
    except ValidationError as exc:   # a card saved under older rules must not stop the trip form for every client
        logger.error("Saved Dalmia rate card is not valid, using the sheet's figures: {}", exc)
        return DalmiaRates()


def dalmia_rate_response(db: Session) -> dict:
    row = db.get(EeeTaxiRateCard, DALMIA_RATE_ID)
    return {
        "rates": get_dalmia_rates(db).model_dump(mode="json"),
        "vehicles": list(VEHICLES), "locations": list(LOCATIONS),
        "updated_by": row.updated_by if row else None,
        "updated_at": row.updated_at.isoformat() + "Z" if row and row.updated_at else None,
        "has_edit_password": bool(get_edit_password_hash(db)),
    }


def save_dalmia_rates(db: Session, rates: DalmiaRates, editor: str) -> None:
    row = db.get(EeeTaxiRateCard, DALMIA_RATE_ID)
    if row is None:
        row = EeeTaxiRateCard(id=DALMIA_RATE_ID)
        db.add(row)
    row.rates = rates.model_dump(mode="json")
    row.updated_by = editor
    row.updated_at = datetime.utcnow()
    db.commit()
