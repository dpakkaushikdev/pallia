"""Decathlon rate card: the fare of a Decathlon trip, edited on the Masters page (the user, 10 Dec 2026, from
Decathlon's rate list). Each figure is by vehicle class, Sedan or SUV.

Three kinds of duty (Trip Type):
* Km to Km: the fare of the km slab the trip's Total kms fall in (0-10, 11-15, ... 46-55 km); beyond the last slab,
  the last slab's fare plus the extra km rate for each km over (the team billed 62 km as 900 + 7 x 15).
* Airport Transfer: a fixed fare by the location of the end that is not the Airport (Gurgaon, Noida, Faridabad, Delhi).
* Rental: 4/40 to 12/120 packages. The package is picked by the kms (the user, 10 Dec 2026): under 60 km 4/40, 60 to
  79 km 6/60, 80 to 99 km 8/80, 100 to 119 km 10/100, 120 km and over 12/120 (extra km beyond); the dispatcher may
  pick another. It is billed with its extra km and extra hours (each hour begun counts in full).
The night charge is added once to any of the three when the trip runs into 11 pm to 5 am.
Outstation (minimum km a day, per km, night, outstation charge) is kept on the card for later: it is typed by hand.

Stored in ``eee_taxi_rate_card`` row 6 (PWC 1, EY 2, MongoDB 3, Capgemini 4, Dalmia 5).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Optional

from loguru import logger
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from sqlalchemy.orm import Session

from app.models import EeeTaxiRateCard
from app.services.eee_taxi_rates import get_edit_password_hash

DECATHLON = "Decathlon"
DECATHLON_RATE_ID = 6
SEDAN, SUV = "Sedan", "SUV"
CLASSES = (SEDAN, SUV)
KM_TO_KM, AIRPORT_TRANSFER = "Km to Km", "Airport Transfer"
LOCATIONS = ("Gurgaon", "Noida", "Faridabad", "Delhi")
# The MIS zone of the non-airport end -> the airport row it is billed on. Ghaziabad was billed as Noida (1400);
# Greater Noida and Gr Gurgaon are my reading. Bahadurgarh has no row: typed by hand.
ZONE_LOCATIONS = {"Gurgaon": "Gurgaon", "Gr Gurgaon": "Gurgaon", "Noida": "Noida", "Greater Noida": "Noida",
                  "Ghaziabad": "Noida", "Faridabad": "Faridabad", "Delhi": "Delhi"}
# Hub Out of a Decathlon duty is the store the cab starts from (the team's own spellings, cleaned); another is typed.
# These are only the list a new card starts with: the stores live in the card itself and are kept in the master
# (the user, 17 Dec 2026: "if we have a master for something make sure the drop down for that should reference
# the master only"), so the team adds a store without a code change.
STORES = ("Vasant Kunj", "Huda City Center", "Mall Of India", "Select City", "Dwarka City",
          "Decathlon Greater Noida", "Decathlon Warehouse")
MAX_STORES = 40
NIGHT_FROM, NIGHT_TO = 23 * 60, 5 * 60
# A rental's package by its Total kms: from this many km on, the package of this many km.
AUTO_BANDS = ((0, 40), (60, 60), (80, 80), (100, 100), (120, 120))   # the MIS column "Night Charge 11pm to 5am"

Fare = Optional[Annotated[Decimal, Field(gt=0, le=100000, decimal_places=2)]]
Rate = Optional[Annotated[Decimal, Field(ge=0, le=10000, decimal_places=2)]]


def _key(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def class_name(value: str) -> str:
    """'suv' -> 'SUV'; '' stays ''; anything else is refused."""
    key = _key(value)
    if not key:
        return ""
    for name in CLASSES:
        if _key(name) == key:
            return name
    raise ValueError(f"'{value}' is not a Decathlon vehicle class ({', '.join(CLASSES)}).")


# The stores of the saved card, kept here for the trip's own validator, which has no database session; the MIS
# router sets them at the start of every request, as it does the client list (eee_taxi_mis_zones).
_stores_now: list[str] = list(STORES)


def set_stores(names) -> None:
    global _stores_now
    _stores_now = [name for name in (names or []) if name] or list(STORES)


def current_stores() -> list[str]:
    return list(_stores_now)


def store_name(value: str, stores=None) -> str:
    """A store as the card spells it ('mall of india' -> 'Mall Of India'); any other place is kept as typed."""
    return next((store for store in (stores if stores is not None else _stores_now) if _key(store) == _key(value)), value)


def own_cab_class(make: str) -> str:
    """Every cab of our own fleet is a Sedan, whatever its make (the user, 10 Dec 2026: "SUVs are hired, we don't have
    any SUV; Tigor and Citroen are sedan"). Only a hired cab is chosen as Sedan or SUV."""
    return SEDAN


class ByClass(BaseModel):
    """One figure for a Sedan and one for an SUV; empty = typed by hand."""
    model_config = ConfigDict(extra="forbid")
    sedan: Fare = None
    suv: Fare = None

    def of(self, name: str) -> Decimal | None:
        return self.sedan if name == SEDAN else self.suv if name == SUV else None


class RateByClass(ByClass):
    sedan: Rate = None
    suv: Rate = None


class Package(ByClass):
    hours: int = Field(gt=0, le=24)
    kms: int = Field(gt=0, le=2000)


class KmSlab(ByClass):
    up_to_km: Decimal = Field(gt=0, le=10000, decimal_places=2)


class AirportRow(ByClass):
    location: str

    @field_validator("location")
    @classmethod
    def known(cls, value: str) -> str:
        name = next((place for place in LOCATIONS if _key(place) == _key(value)), "")
        if not name:
            raise ValueError(f"'{value}' is not a Decathlon airport location ({', '.join(LOCATIONS)}).")
        return name


def _two(sedan, suv) -> dict:
    return {"sedan": None if sedan is None else Decimal(str(sedan)), "suv": None if suv is None else Decimal(str(suv))}


def _default_packages() -> list[Package]:
    rows = ((4, 40, 900, 1450), (6, 60, 1300, 2000), (8, 80, 1750, 2600), (10, 100, 2250, 3200), (12, 120, 2750, 3900))
    return [Package(hours=h, kms=k, **_two(sedan, suv)) for h, k, sedan, suv in rows]


def _default_slabs() -> list[KmSlab]:
    rows = ((10, 300, 450), (15, 375, 550), (25, 600, 750), (35, 700, 850), (45, 850, 1000), (55, 900, 1200))
    return [KmSlab(up_to_km=Decimal(km), **_two(sedan, suv)) for km, sedan, suv in rows]


def _default_airport() -> list[AirportRow]:
    # As on Decathlon's list, Noida's SUV fare (1250) below its Sedan fare (1400) included.
    rows = (("Gurgaon", 900, 1200), ("Noida", 1400, 1250), ("Faridabad", 900, 1300), ("Delhi", 900, 1500))
    return [AirportRow(location=place, **_two(sedan, suv)) for place, sedan, suv in rows]


class DecathlonRates(BaseModel):
    model_config = ConfigDict(extra="forbid")
    packages: list[Package] = Field(default_factory=_default_packages, min_length=1, max_length=8)
    extra_km: RateByClass = Field(default_factory=lambda: RateByClass(**_two(15, 20)))
    extra_hour: RateByClass = Field(default_factory=lambda: RateByClass(**_two(165, 250)))
    night: RateByClass = Field(default_factory=lambda: RateByClass(**_two(200, 300)))
    km_slabs: list[KmSlab] = Field(default_factory=_default_slabs, min_length=1, max_length=12)
    airport: list[AirportRow] = Field(default_factory=_default_airport, max_length=len(LOCATIONS))
    # The stores a duty starts from: the trip form's Hub Out list (the user, 17 Dec 2026).
    stores: list[Annotated[str, Field(max_length=60)]] = Field(default_factory=lambda: list(STORES), max_length=MAX_STORES)
    # Kept for later: an outstation fare is typed by hand.
    outstation_min_km: int = Field(default=250, ge=0, le=2000)
    outstation_km: RateByClass = Field(default_factory=lambda: RateByClass(**_two(15, 22)))
    outstation_night: RateByClass = Field(default_factory=lambda: RateByClass(**_two(250, 300)))
    outstation_charge: RateByClass = Field(default_factory=lambda: RateByClass(**_two(250, 300)))

    @field_validator("stores")
    @classmethod
    def tidy_stores(cls, value: list[str]) -> list[str]:
        """Trimmed, in the order given, one spelling of each; an empty line is left out."""
        found: list[str] = []
        for store in value:
            name = " ".join(str(store or "").split())
            if name and not any(_key(name) == _key(kept) for kept in found):
                found.append(name)
        return found

    @model_validator(mode="after")
    def in_order(self):
        if any(a.hours >= b.hours or a.kms >= b.kms for a, b in zip(self.packages, self.packages[1:])):
            raise ValueError("Each rental package must have more hours and more kms than the one before it.")
        kms = [slab.up_to_km for slab in self.km_slabs]
        if kms != sorted(set(kms)):
            raise ValueError("Each km slab must go further than the one before it.")
        if sorted(row.location for row in self.airport) != sorted(LOCATIONS):
            raise ValueError(f"The card has one airport row for each location: {', '.join(LOCATIONS)}.")
        self.airport = sorted(self.airport, key=lambda row: LOCATIONS.index(row.location))
        return self

    def package_fares(self, name: str) -> list[tuple[int, int, Decimal]]:
        """The class's rental packages that have a fare: (hours, kms, fare)."""
        return [(p.hours, p.kms, fare) for p in self.packages if (fare := p.of(name)) is not None]

    def airport_fare(self, location: str, name: str) -> Decimal | None:
        row = next((row for row in self.airport if row.location == location), None)
        return row.of(name) if row else None


@dataclass(frozen=True)
class DecathlonFare:
    fare: Decimal
    base: Decimal            # the slab, airport or package fare: what Package holds
    note: str
    extra_km: Decimal = Decimal(0)
    extra_time: Decimal = Decimal(0)
    night: Decimal = Decimal(0)


def _money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), ROUND_HALF_UP)


def _night(rates: DecathlonRates, name: str, night: bool) -> Decimal:
    return (rates.night.of(name) or Decimal(0)) if night else Decimal(0)


def runs_at_night(start: int | None, minutes: int | None) -> bool:
    """A trip from ``start`` (minutes after midnight) lasting ``minutes`` runs into 11 pm to 5 am."""
    if start is None:
        return False
    end = start + (minutes or 0)
    for day in range(-1, end // 1440 + 1):
        night_from, night_to = day * 1440 + NIGHT_FROM, day * 1440 + 1440 + NIGHT_TO
        # A trip that ends at 11 pm sharp is not charged (as the team billed them); one that starts then is.
        if (start < night_to and end > night_from) or night_from <= start < night_to:
            return True
    return False


def km_to_km(rates: DecathlonRates, name: str, kms: Decimal, night: bool) -> DecathlonFare | str:
    slab = next((s for s in rates.km_slabs if kms <= s.up_to_km and s.of(name) is not None), None)
    extra = Decimal(0)
    if slab is None:
        last = rates.km_slabs[-1]
        rate = rates.extra_km.of(name)
        if last.of(name) is None or rate is None:
            return f"No Decathlon Km to Km fare for a {name}: type the fare."
        slab, extra = last, _money((kms - last.up_to_km) * rate)
    base = slab.of(name)
    charge = _night(rates, name, night)
    over = f" + {kms - slab.up_to_km:g} km" if extra else ""
    return DecathlonFare(base + extra + charge, base, f"Decathlon {name} Km to Km, up to {slab.up_to_km:g} km{over}",
                         extra_km=extra, night=charge)


def airport_transfer(rates: DecathlonRates, name: str, pickup_zone: str, drop_zone: str, night: bool) -> DecathlonFare | str:
    zones = [pickup_zone, drop_zone]
    if zones.count("Airport") != 1:
        return "A Decathlon airport transfer has the Airport at one end: check the zones, or type the fare."
    other = next(zone for zone in zones if zone != "Airport")
    location = ZONE_LOCATIONS.get(other)
    if not location:
        return f"Decathlon has no airport fare for {other or 'that zone'}: type the fare."
    base = rates.airport_fare(location, name)
    if base is None:
        return f"No Decathlon airport fare for a {name} from {location}: type the fare."
    charge = _night(rates, name, night)
    return DecathlonFare(base + charge, base, f"Decathlon {name} airport transfer, {location}", night=charge)


def auto_package_kms(kms: Decimal) -> int:
    """The kms of the package a rental of ``kms`` is put on."""
    return [package_kms for from_km, package_kms in AUTO_BANDS if kms >= from_km][-1]


def rental(rates: DecathlonRates, name: str, package_fare: Decimal | None, kms: Decimal, minutes: int,
           night: bool) -> DecathlonFare | str:
    """The package the dispatcher picked (by its fare, as Package holds it), else the one of the kms, with its extra
    km, hours and night."""
    km_rate, hour_rate = rates.extra_km.of(name), rates.extra_hour.of(name)
    packages = rates.package_fares(name)
    if not packages or km_rate is None or hour_rate is None:
        return f"No Decathlon rental rates for a {name}: type the fare."
    by_kms = auto_package_kms(kms)
    chosen = (next((p for p in packages if p[2] == package_fare), None)
              or next((p for p in packages if p[1] == by_kms), None))
    if chosen is None:
        return f"Choose the {name} rental package."
    hours, package_kms, fare = chosen
    extra_km = _money(max(Decimal(0), kms - package_kms) * km_rate)
    extra_hours = -(-max(0, minutes - hours * 60) // 60)      # each hour begun counts in full
    extra_time = _money(extra_hours * hour_rate)
    charge = _night(rates, name, night)
    return DecathlonFare(fare + extra_km + extra_time + charge, fare, f"Decathlon {name} rental {hours} hrs / {package_kms} km",
                         extra_km, extra_time, charge)


def get_decathlon_rates(db: Session) -> DecathlonRates:
    row = db.get(EeeTaxiRateCard, DECATHLON_RATE_ID)
    if not (row and row.rates):
        return DecathlonRates()
    try:
        return DecathlonRates.model_validate(row.rates)
    except ValidationError as exc:   # a card saved under older rules must not stop the trip form for every client
        logger.error("Saved Decathlon rate card is not valid, using the list's figures: {}", exc)
        return DecathlonRates()


def decathlon_rate_response(db: Session) -> dict:
    row = db.get(EeeTaxiRateCard, DECATHLON_RATE_ID)
    return {
        "rates": get_decathlon_rates(db).model_dump(mode="json"),
        "classes": list(CLASSES), "locations": list(LOCATIONS), "default_stores": list(STORES),
        "updated_by": row.updated_by if row else None,
        "updated_at": row.updated_at.isoformat() + "Z" if row and row.updated_at else None,
        "has_edit_password": bool(get_edit_password_hash(db)),
    }


def save_decathlon_rates(db: Session, rates: DecathlonRates, editor: str) -> None:
    row = db.get(EeeTaxiRateCard, DECATHLON_RATE_ID)
    if row is None:
        row = EeeTaxiRateCard(id=DECATHLON_RATE_ID)
        db.add(row)
    row.rates = rates.model_dump(mode="json")
    row.updated_by = editor
    row.updated_at = datetime.utcnow()
    db.commit()
