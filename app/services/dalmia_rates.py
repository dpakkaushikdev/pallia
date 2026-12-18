"""Dalmia rate card: the fare of a Dalmia trip, edited on the Masters page (the user, 10 Dec 2026, from Dalmia Bharat's sheet).

**Everything on this card is data** (the user, 18 Dec 2026: "we are creating a system everything should be dynamic so
that we dont need to change code each time"). Nothing here is a fixed list in code: the vehicle types, the rental
packages, the airport locations, the night hours and every figure are rows on the master, added and removed there.
The tuples below are only what a brand new card starts from.

* Spot rental (Trip Type Rental): a list of packages (4 hrs / 40 km, 8 hrs / 80 km, ...). A trip starts on the
  smallest and moves up while it passes a package's own **upgrade minutes or upgrade kms**, then bills that package
  plus the vehicle's extra km rate and extra time **by the minute** at the hour rate / 60 (the user, 10 Dec 2026).
* Night charge: added once when the **pick-up or the drop time** falls in the night window (the user, 18 Dec 2026).
* Airport transfer (Trip Type P2P, one end at the Airport): a fixed fare by location and vehicle.
* Outstation (extra km, night allowance) is kept for later: an outstation fare is typed by hand.
* A vehicle with no package fare (Non EV) is typed by hand.

A cab of the vehicle master is priced as the vehicle type whose **Makes** keywords its make contains ("TIGOR-EV" ->
Tigor), so a new model is a row here and not a code change.

The trip form's own validators have no database session, so the MIS router hands them the saved lists at the start of
every request (``set_lists``), as it does Decathlon's stores. Stored in ``eee_taxi_rate_card`` row 5 (PWC 1, EY 2,
MongoDB 3, Capgemini 4).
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
AIRPORT = "Airport"
# What a new card starts from: the sheet of 10 Dec 2026. They are seeds, not a rule — the master decides.
DEFAULT_VEHICLES = ("BYD", "MGZS", "Tigor", "Citroen", "Non EV")
DEFAULT_LOCATIONS = ("Gurgaon", "Noida", "Greater Noida", "Ghaziabad", "Faridabad",
                     "North Delhi", "East Delhi", "South Delhi", "West Delhi", "Central Delhi")
# The vehicle master's make keywords of each type, the old hard-coded rules kept as the rows' starting data.
DEFAULT_MAKES = {"BYD": "BYD", "MGZS": "MGZS, ZS EV", "Tigor": "TIGOR", "Citroen": "CITROEN, CITREON, EC3", "Non EV": ""}
MAX_VEHICLES, MAX_LOCATIONS, MAX_PACKAGES = 20, 40, 10

Fare = Optional[Annotated[Decimal, Field(gt=0, le=100000, decimal_places=2)]]
Rate = Optional[Annotated[Decimal, Field(ge=0, le=10000, decimal_places=2)]]
PackageFare = Optional[Annotated[Decimal, Field(gt=0, le=100000, decimal_places=0)]]   # whole rupees
Name = Annotated[str, Field(min_length=1, max_length=40)]
Clock = Annotated[str, Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]


# ── The lists of the saved card, for the validators that have no database session ───────────────────────────────────
_current: dict[str, tuple[str, ...]] = {"vehicles": DEFAULT_VEHICLES, "locations": DEFAULT_LOCATIONS}


def set_lists(vehicles: tuple[str, ...] | list[str], locations: tuple[str, ...] | list[str]) -> None:
    _current["vehicles"] = tuple(vehicles) or DEFAULT_VEHICLES
    _current["locations"] = tuple(locations)


def current_vehicles() -> tuple[str, ...]:
    return _current["vehicles"]


def current_locations() -> tuple[str, ...]:
    return _current["locations"]


def zone_list() -> tuple[str, ...]:
    """The Pickup Zone and Drop Zone list of a Dalmia trip: the Airport and the card's own places."""
    return (AIRPORT, *current_locations())


def _key(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (value or "").lower())


def _spelled(value: str, names: tuple[str, ...], what: str) -> str:
    """``value`` as the card spells it ('mgzs' -> 'MGZS'); '' stays ''; anything else is refused."""
    key = _key(value)
    if not key:
        return ""
    for name in names:
        if _key(name) == key:
            return name
    listed = ", ".join(names) if names else "none on the card yet"
    raise ValueError(f"'{value}' is not a Dalmia {what} ({listed}). Add it on Masters, Dalmia rates.")


def vehicle_name(value: str) -> str:
    return _spelled(value, current_vehicles(), "vehicle type")


def location_name(value: str) -> str:
    return _spelled(value, current_locations(), "location")


def airport_location(pickup_zone: str, drop_zone: str) -> str:
    """The Dalmia location of an airport transfer when the zone of its other end is one of the card's; '' otherwise."""
    zones = [pickup_zone, drop_zone]
    if zones.count(AIRPORT) != 1:
        return ""
    other = next(zone for zone in zones if zone != AIRPORT)
    try:
        return location_name(other)
    except ValueError:
        return ""


def minutes_of(clock: str) -> int:
    hours, minutes = clock.split(":")
    return int(hours) * 60 + int(minutes)


class DalmiaVehicle(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name
    # The vehicle master's make keywords of this type, comma separated: "TIGOR-EV" is a Tigor. Empty matches nothing.
    makes: str = Field(default="", max_length=200)
    extra_km_rate: Rate = None
    extra_hour_rate: Rate = None
    outstation_km_rate: Rate = None        # kept for later, not used yet
    outstation_night: Rate = None          # night allowance on outstation use, kept for later

    @field_validator("name")
    @classmethod
    def tidy(cls, value: str) -> str:
        name = (value or "").strip()
        if not name:
            raise ValueError("Each row needs its vehicle type.")
        return name

    def matches(self, make: str) -> bool:
        key = _key(make)
        words = [_key(word) for word in self.makes.split(",") if _key(word)]
        return bool(key) and any(word in key for word in words)


class DalmiaPackage(BaseModel):
    """A spot rental package and when a trip moves up from it to the next one."""
    model_config = ConfigDict(extra="forbid")
    hours: int = Field(gt=0, le=24)
    kms: int = Field(gt=0, le=2000)
    fares: dict[str, PackageFare] = Field(default_factory=dict)      # by vehicle type; missing = typed by hand
    # A trip on this package moves up to the next one when it runs this long or this far (the PWC rule, now per row).
    upgrade_minutes: int = Field(default=6 * 60 + 31, gt=0, le=24 * 60)
    upgrade_kms: int = Field(default=61, gt=0, le=2000)

    @property
    def label(self) -> str:
        return f"{self.hours} hrs / {self.kms} km"


class DalmiaLocation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    location: Name
    fares: dict[str, Fare] = Field(default_factory=dict)    # airport transfer fare by vehicle type

    @field_validator("location")
    @classmethod
    def tidy(cls, value: str) -> str:
        name = (value or "").strip()
        if not name:
            raise ValueError("Each airport row needs its location.")
        return name


def _default_vehicles() -> list[DalmiaVehicle]:
    rows = (("BYD", 20, 260, 20, 260), ("MGZS", Decimal("17.9"), 180, Decimal("17.9"), 250),
            ("Tigor", 15, 150, 15, 200), ("Citroen", Decimal("14.5"), 150, Decimal("14.5"), 200), ("Non EV", None, None, None, None))
    return [DalmiaVehicle(name=name, makes=DEFAULT_MAKES.get(name, ""), extra_km_rate=km, extra_hour_rate=hour,
                          outstation_km_rate=out_km, outstation_night=out_night)
            for name, km, hour, out_km, out_night in rows]


def _default_packages() -> list[DalmiaPackage]:
    small = {"BYD": 1400, "MGZS": 1290, "Tigor": 900, "Citroen": 900}
    large = {"BYD": 2700, "MGZS": 2150, "Tigor": 1600, "Citroen": 1700}
    return [DalmiaPackage(hours=4, kms=40, fares={k: Decimal(v) for k, v in small.items()}),
            # The last package has nowhere to move up to; its thresholds are never read.
            DalmiaPackage(hours=8, kms=80, fares={k: Decimal(v) for k, v in large.items()})]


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
    vehicles: list[DalmiaVehicle] = Field(default_factory=_default_vehicles, min_length=1, max_length=MAX_VEHICLES)
    packages: list[DalmiaPackage] = Field(default_factory=_default_packages, min_length=1, max_length=MAX_PACKAGES)
    airport: list[DalmiaLocation] = Field(default_factory=_default_airport, max_length=MAX_LOCATIONS)
    # On a rental whose pick-up or drop time falls in the window (the user, 18 Dec 2026); 0 turns the charge off.
    night_charge: Rate = Decimal(200)
    night_from: Clock = "23:00"
    night_to: Clock = "05:00"

    @model_validator(mode="after")
    def whole_card(self):
        names = [v.name for v in self.vehicles]
        if len({_key(n) for n in names}) != len(names):
            raise ValueError("Each vehicle type can be on the card once.")
        places = [p.location for p in self.airport]
        if len({_key(p) for p in places}) != len(places):
            raise ValueError("Each airport location can be on the card once.")
        if any(a.hours >= b.hours or a.kms >= b.kms for a, b in zip(self.packages, self.packages[1:])):
            raise ValueError("Each rental package must have more hours and more kms than the one before it.")
        # A fare of a vehicle the card no longer has is dropped rather than refused, so renaming a row still saves.
        known = {v.name for v in self.vehicles}
        for row in (*self.packages, *self.airport):
            row.fares = {name: fare for name, fare in row.fares.items() if name in known and fare is not None}
        if self.night_from == self.night_to:
            raise ValueError("The night window needs a start and an end that differ.")
        return self

    def vehicle(self, name: str) -> DalmiaVehicle | None:
        return next((v for v in self.vehicles if v.name == name), None)

    def vehicle_for_make(self, make: str) -> str:
        """The card's vehicle type of a make in the vehicle master ('TIGOR-EV' -> 'Tigor'); '' when none matches."""
        return next((v.name for v in self.vehicles if v.matches(make)), "")

    def airport_fare(self, location: str, vehicle: str) -> Decimal | None:
        row = next((p for p in self.airport if p.location == location), None)
        return row.fares.get(vehicle) if row else None

    def rental_packages(self, vehicle: str) -> list[DalmiaPackage]:
        """The packages that have a fare for this vehicle, smallest first."""
        return [p for p in self.packages if p.fares.get(vehicle) is not None]

    def package_reached(self, vehicle: str, minutes: int, kms: int) -> DalmiaPackage | None:
        """The package a rental of these minutes and kms reaches: start at the smallest and move up while it passes
        the package's own upgrade minutes or upgrade kms."""
        packages = self.rental_packages(vehicle)
        if not packages:
            return None
        at = 0
        while at + 1 < len(packages) and (minutes >= packages[at].upgrade_minutes or kms >= packages[at].upgrade_kms):
            at += 1
        return packages[at]

    def at_night(self, minutes: int | None) -> bool:
        """A clock time (minutes after midnight) inside the night window; its start counts, its end does not."""
        if minutes is None:
            return False
        start, end = minutes_of(self.night_from), minutes_of(self.night_to)
        if start < end:
            return start <= minutes < end
        return minutes >= start or minutes < end          # the window crosses midnight

    @property
    def night_label(self) -> str:
        return f"{self.night_from} to {self.night_to}"


def _upgraded(raw: dict) -> dict:
    """A card saved before 18 Dec 2026 had two fixed packages, their hours and kms on the card and their fares on the
    vehicle rows. Read it into the new shape so nothing a user typed is lost."""
    if "packages" in raw or not isinstance(raw, dict):
        return raw
    data = dict(raw)
    small = {"hours": data.pop("small_hours", 4), "kms": data.pop("small_kms", 40), "fares": {}}
    large = {"hours": data.pop("large_hours", 8), "kms": data.pop("large_kms", 80), "fares": {}}
    vehicles = []
    for row in data.get("vehicles", []):
        row = dict(row)
        name = row.get("name", "")
        for package, key in ((small, "rental_small"), (large, "rental_large")):
            fare = row.pop(key, None)
            if fare is not None and name:
                package["fares"][name] = fare
        row.setdefault("makes", DEFAULT_MAKES.get(name, ""))
        vehicles.append(row)
    data["vehicles"] = vehicles
    data["packages"] = [small, large]
    return data


def get_dalmia_rates(db: Session) -> DalmiaRates:
    row = db.get(EeeTaxiRateCard, DALMIA_RATE_ID)
    if not (row and row.rates):
        return DalmiaRates()
    try:
        return DalmiaRates.model_validate(_upgraded(row.rates))
    except ValidationError as exc:   # a card saved under older rules must not stop the trip form for every client
        logger.error("Saved Dalmia rate card is not valid, using the sheet's figures: {}", exc)
        return DalmiaRates()


def dalmia_rate_response(db: Session) -> dict:
    row = db.get(EeeTaxiRateCard, DALMIA_RATE_ID)
    rates = get_dalmia_rates(db)
    return {
        "rates": rates.model_dump(mode="json"),
        "vehicles": [v.name for v in rates.vehicles], "locations": [p.location for p in rates.airport],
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
