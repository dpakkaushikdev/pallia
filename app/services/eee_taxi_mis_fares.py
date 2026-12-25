"""Every client's fare for an MIS trip, in one place (Q-9, 24 Dec 2026): ``ENGINES`` says how each client with a rate card
is priced, ``quote`` prices a trip and ``fill_fare`` puts the fare on one being saved. The figures are the card's
(``app.services.rate_cards``); a rule is the client's own function here or in its rate module.

PWC and EY (the user, 8 Dec 2026) are priced by the same code as their invoices: a trip's fields are handed to it as one
row would be. PWC: Rental -> ``eee_taxi_rental_calc.calculate_rental_fare``, P2P -> ``RateCard.card_fare`` (route fare by
zone). EY: both -> ``ey_fares.calculate_ey_fare`` (P2P by minutes and km, Rental by package 4/40, 6/60, 8/80).
Dalmia (10 and 18 Dec 2026): its own packages, upgrade thresholds, extra time by the minute and night window; P2P -> the
airport transfer fare of the trip's Dalmia location and vehicle type.
Decathlon (10 Dec 2026): Km to Km, Airport Transfer and Rental by Sedan or SUV, with its night charge.
Capgemini (8 Dec 2026): a flat fare for its zones, else by km slab, plus the guard's fare.
MongoDB: the costliest billing zone among the guests; its trips come priced by the uploader, which asks the same list.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from types import SimpleNamespace
from typing import Any, Callable

from sqlalchemy.orm import Session

from app.services import capgemini_rates, eee_taxi_rates, ey_rates, mongodb_rates
from app.services import dalmia_rates as dal
from app.services import decathlon_rates as dec
from app.services.capgemini_rates import CAPGEMINI, CapgeminiRates
from app.services.dalmia_rates import DALMIA, DalmiaRates
from app.services.decathlon_rates import DECATHLON, DecathlonRates
from app.services.eee_taxi_cost_centres import normalize_vehicle_no
from app.services.eee_taxi_mis import TRIP_TYPES_BY_CLIENT, MisTrip, parse_trip
from app.services.eee_taxi_mis_zones import CardZone
from app.services.eee_taxi_rates import RateCard
from app.services.eee_taxi_rental_calc import calculate_rental_fare
from app.services.eee_taxi_vehicles import vehicle_make_map
from app.services.ey_csv import duration_minutes
from app.services.ey_fares import calculate_ey_fare
from app.services.ey_rates import EyRateCard
from app.services.mongodb_rates import MONGODB, MongoRateList
from app.services.rate_cards import CardType, read_card

PWC, EY = "PWC", "EY"
P2P, RENTAL = "P2P", "Rental"
ZERO = Decimal("0")


@dataclass(frozen=True)
class MisQuote:
    fare: Decimal | None
    note: str = ""               # what the fare is, or why there is none yet
    package: str = ""            # the package charged (after an upgrade), for a rental
    extra_km: Decimal = ZERO
    extra_time: Decimal = ZERO
    night: Decimal = ZERO
    # Whether the card prices the extras too. Capgemini's does not: what was typed in those columns stays.
    has_extras: bool = True

    def as_json(self) -> dict:
        text = lambda value: f"{value:.2f}".rstrip("0").rstrip(".")
        extras = {"extra_km_charges": text(self.extra_km), "extra_time_charges": text(self.extra_time),
                  "night_charge": text(self.night)}
        return {"fare": text(self.fare) if self.fare is not None else "", "note": self.note, "package": self.package,
                **(extras if self.has_extras else {})}


def _number(value: str) -> Decimal | None:
    try:
        return Decimal(value)
    except (InvalidOperation, TypeError):
        return None


def _row(trip, kms: Decimal, package: int, booking_type: str) -> SimpleNamespace:
    """The fields the invoice code reads from a CSV row."""
    return SimpleNamespace(row_index=0, trip_duration_str=trip.trip_duration, pickup_time_str=trip.pickup_time,
                           drop_time_str=trip.drop_time, booking_type=booking_type, package=package,
                           total_kms=kms, billing_kms=kms)


# ── Each client's rental packages for the form's drop-down: the package's fare is what Package holds ─────────────────
def _pwc_packages(card: RateCard) -> list[dict]:
    return [{"fare": card.small_fare, "label": f"{card.small_hours} hrs / {card.small_kms} km"},
            {"fare": card.large_fare, "label": f"{card.large_hours} hrs / {card.large_kms} km"}]


def _ey_packages(card: EyRateCard) -> list[dict]:
    return [{"fare": p.fare, "label": f"{p.hours} hrs / {p.kms} km"} for p in card.packages]


def _dalmia_packages(card: DalmiaRates) -> list[dict]:
    """By vehicle: Tigor and Citroen share 900 for 4/40, so the form shows the trip's own vehicle's packages."""
    return [{"fare": int(package.fares[v.name]), "label": package.label, "vehicle": v.name}
            for v in card.vehicles for package in card.rental_packages(v.name)]


def _decathlon_packages(card: DecathlonRates) -> list[dict]:
    return [{"fare": int(fare), "label": f"{hours} hrs / {kms} km", "vehicle": name, "kms": kms}
            for name in dec.CLASSES for hours, kms, fare in card.package_fares(name)]


# ── How each client is priced ─────────────────────────────────────────────────────────────────────────────────────
def _rental_inputs(trip, smallest: int) -> tuple[Decimal, int] | str:
    """A rental starts from the smallest package; the invoice code's upgrade rule picks the one the hours and km
    reach (the user, 8 Dec 2026: the user chooses Rental only, 71 km is 8/80)."""
    kms = _number(trip.total_kms)
    if kms is None or not trip.trip_duration or not trip.pickup_time or not trip.drop_time:
        return "Needs Pick up Time, Drop Time, Trip End Date and Total kms."
    return kms, smallest


def _pwc(trip, rates: RateCard) -> MisQuote:
    if trip.trip_type == P2P:
        match = rates.card_fare(trip.pickup_zone, trip.drop_zone)
        if match.fare is None:
            return MisQuote(None, match.problem)
        return MisQuote(match.fare, f"PWC route fare {match.from_area} to {match.to_area}")
    inputs = _rental_inputs(trip, rates.small_fare)
    if isinstance(inputs, str):
        return MisQuote(None, inputs)
    result = calculate_rental_fare(_row(trip, *inputs, "rental"), rates)
    hours, kms = rates.package_base(result.effective_package)
    return MisQuote(result.trip_fare, f"PWC rental {hours} hrs / {kms} km", str(result.effective_package),
                    result.extra_km_charge, result.extra_time_charge, result.night_charge)


def _ey(trip, rates: EyRateCard) -> MisQuote:
    kms = _number(trip.total_kms)
    if trip.trip_type == P2P:
        if kms is None or not trip.trip_duration or not trip.pickup_time or not trip.drop_time:
            return MisQuote(None, "Needs Pick up Time, Drop Time, Trip End Date and Total kms.")
        fare = calculate_ey_fare(_row(trip, kms, 0, "p2p"), rates)
        floor = " (minimum fare)" if fare.fare == rates.p2p_minimum else ""
        return MisQuote(fare.fare, f"EY P2P by minutes and km{floor}", "", fare.km_charge, fare.time_charge, fare.night)
    inputs = _rental_inputs(trip, rates.packages[0].fare)
    if isinstance(inputs, str):
        return MisQuote(None, inputs)
    fare = calculate_ey_fare(_row(trip, *inputs, "rental"), rates)
    return MisQuote(fare.fare, f"EY rental {fare.package_label}", str(int(fare.base)),
                    fare.km_charge, fare.time_charge, fare.night)


def _dalmia(trip, rates: DalmiaRates) -> MisQuote:
    """Priced wholly from the Dalmia card: its packages, their own upgrade thresholds and its night window."""
    name = trip.vehicle_model
    if not name:
        return MisQuote(None, "Needs the Model Name of the cab (an own cab's comes from the vehicle master's make).")
    if trip.trip_type == P2P:
        if dal.AIRPORT not in (trip.pickup_zone, trip.drop_zone):
            return MisQuote(None, "Dalmia's P2P rates are airport transfers: a trip with no Airport end is typed by hand.")
        if not trip.dalmia_location:
            return MisQuote(None, "Choose the Dalmia location of the end that is not the Airport.")
        fare = rates.airport_fare(trip.dalmia_location, name)
        if fare is None:
            return MisQuote(None, f"No Dalmia airport fare for {name} from {trip.dalmia_location}: type the fare.")
        return MisQuote(fare, f"Dalmia airport transfer, {trip.dalmia_location}, {name}")
    vehicle = rates.vehicle(name)
    if vehicle is None or not rates.rental_packages(name):
        return MisQuote(None, f"No Dalmia rental rate for {name}: type the fare.")
    if vehicle.extra_km_rate is None or vehicle.extra_hour_rate is None:
        return MisQuote(None, f"{name} has no extra km or extra hour rate on the Dalmia card: type the fare.")
    kms = _number(trip.total_kms)
    if kms is None or not trip.trip_duration or not trip.pickup_time or not trip.drop_time:
        return MisQuote(None, "Needs Pick up Time, Drop Time, Trip End Date and Total kms.")
    minutes = duration_minutes(trip.trip_duration)
    kms_floor = int(kms)
    # The trip starts on the smallest package and moves up while it passes a package's own upgrade minutes or kms.
    package = rates.package_reached(name, minutes, kms_floor)
    base = Decimal(package.fares[name])
    extra_km = Decimal(max(0, kms_floor - package.kms)) * vehicle.extra_km_rate
    # Dalmia's extra time is by the minute at the hour rate / 60 (the user, 10 Dec 2026: 1 h 10 min on a Tigor is
    # 150 + 10 x 2.50 = 175), not PWC's rounding to whole hours.
    over = max(0, minutes - package.hours * 60)
    extra_time = (Decimal(over) * vehicle.extra_hour_rate / 60).quantize(Decimal("0.01"), ROUND_HALF_UP)
    # The night charge is on the pick-up or the drop time falling in the card's window, not on the run between them
    # (the user, 18 Dec 2026: "pickup or drop anyone lying in this range"). Rentals only; an airport transfer has none.
    at_night = rates.at_night(_clock(trip.pickup_time)) or rates.at_night(_clock(trip.drop_time))
    night = (rates.night_charge or ZERO) if at_night else ZERO
    note = f"Dalmia {name} rental {package.label}" + (" with night charge" if night else "")
    return MisQuote(base + extra_km + extra_time + night, note, str(int(base)), extra_km, extra_time, night)


def _decathlon(trip, rates: DecathlonRates) -> MisQuote:
    name = trip.vehicle_model
    if not name:
        return MisQuote(None, "Needs the Model Name of the cab, Sedan or SUV (an own cab's comes from the vehicle master).")
    start = _clock(trip.pickup_time)
    minutes = duration_minutes(trip.trip_duration) if trip.trip_duration else 0
    night = dec.runs_at_night(start, minutes)
    if trip.trip_type == dec.AIRPORT_TRANSFER:
        got = dec.airport_transfer(rates, name, trip.pickup_zone, trip.drop_zone, night)
    else:
        kms = _number(trip.total_kms)
        if trip.trip_type == RENTAL and (kms is None or not trip.trip_duration):
            return MisQuote(None, "Needs Pick up Time, Drop Time, Trip End Date and Total kms.")
        if kms is None:
            return MisQuote(None, "Needs Total kms.")
        got = (dec.rental(rates, name, _number(trip.package), kms, minutes, night) if trip.trip_type == RENTAL
               else dec.km_to_km(rates, name, kms, night))
    if isinstance(got, str):
        return MisQuote(None, got)
    # Package holds the slab's, the airport's or the rental package's fare, as the team's sheet did.
    return MisQuote(got.fare, got.note, f"{got.base:.2f}".rstrip("0").rstrip("."), got.extra_km, got.extra_time, got.night)


def _clock(value: str) -> int | None:
    try:
        hours, minutes = value.split(":")[:2]
        return int(hours) * 60 + int(minutes)
    except (AttributeError, ValueError):
        return None


def _capgemini(trip, rates: CapgeminiRates) -> MisQuote:
    guard = trip.guard_route == "Yes"
    fare = rates.fare(trip.pickup_zone, trip.drop_zone, trip.total_kms, guard)
    if fare is not None:
        return MisQuote(fare, "Capgemini rate card" + (" with the guard's fare" if guard else ""), has_extras=False)
    if _number(trip.total_kms) is None:
        return MisQuote(None, "Needs Total kms.", has_extras=False)
    return MisQuote(None, "Above the Capgemini card's km slabs: type the fare (add the guard's fare on a guard route).",
                    has_extras=False)


def _mongodb(trip, rates: MongoRateList) -> MisQuote:
    """The billing zone is the pick-up's on a login and the drop's on a logout; the uploader writes which one it was
    first in the remarks. Without it, the costlier end the list knows."""
    direction = (trip.remarks or "").split(" ")[0].lower()
    zone = {"login": trip.pickup_zone, "logout": trip.drop_zone}.get(direction, "")
    ends = [zone] if zone else [end for end in (trip.pickup_zone, trip.drop_zone) if rates.fare_for(end) is not None]
    billed, fare, _ = rates.costliest(ends)
    if fare is None:
        return MisQuote(None, "Its zone is not on the MongoDB rate list: type the fare.", has_extras=False)
    return MisQuote(fare, f"MongoDB zone {billed}", has_extras=False)


@dataclass(frozen=True)
class Engine:
    """One client: its card, how a trip is priced from it, and what the form needs."""
    card: CardType
    price: Callable[[Any, Any], MisQuote]                       # (trip, the card) -> the fare
    packages: Callable[[Any], list[dict]] | None = None         # its rental packages for the form
    cab_model: Callable[[Any], Callable[[str], str]] | None = None   # the card -> a make's Model Name, when priced by it
    # The trip types whose fare goes by the zones ("" for a client with no Trip Type); none when its card names no zones.
    by_zone: tuple[str, ...] = ()
    # A trip saved with no Trip Fare is given the card's. Not MongoDB's: its trips come priced by the uploader, and one
    # left without a fare is a cab no guest boarded or a zone not on the list, which must not be billed by itself.
    fills: bool = True


ENGINES: dict[str, Engine] = {
    PWC: Engine(eee_taxi_rates.CARD, _pwc, _pwc_packages, by_zone=(P2P,)),
    EY: Engine(ey_rates.CARD, _ey, _ey_packages),
    MONGODB: Engine(mongodb_rates.CARD, _mongodb, by_zone=("",), fills=False),
    CAPGEMINI: Engine(capgemini_rates.CARD, _capgemini, by_zone=("",)),
    DALMIA: Engine(dal.CARD, _dalmia, _dalmia_packages, cab_model=lambda card: card.vehicle_for_make, by_zone=(P2P,)),
    DECATHLON: Engine(dec.CARD, _decathlon, _decathlon_packages, cab_model=lambda card: dec.own_cab_class,
                      by_zone=(dec.AIRPORT_TRANSFER,)),
}


def zones_of(cards: dict[str, Any]) -> dict[str, tuple[CardZone, ...]]:
    """The zones each client's rate card names (``cards`` by the client): what its trips are filed under."""
    return {client: tuple(cards[client].trip_zones()) for client, engine in ENGINES.items() if engine.by_zone and client in cards}


def package_choices(db: Session) -> dict[str, list[dict]]:
    """Every client's rental packages."""
    return {client: engine.packages(read_card(db, engine.card)) for client, engine in ENGINES.items() if engine.packages}


def rental_package_fares(db: Session, company: str) -> frozenset[int]:
    engine = ENGINES[company]
    return frozenset(int(choice["fare"]) for choice in engine.packages(read_card(db, engine.card)))


def cab_models(db: Session, company: str = DALMIA) -> dict[str, str]:
    """The client's Model Name of every cab of the vehicle master that has one: Dalmia 'HR55ZZ0001' -> 'Tigor',
    Decathlon -> 'Sedan'. Dalmia's comes from the Makes keywords on its card, so a new model is a row there."""
    engine = ENGINES[company]
    model_of = engine.cab_model(read_card(db, engine.card))
    return {normalize_vehicle_no(plate): kind for plate, make in vehicle_make_map(db).items() if (kind := model_of(make))}


def with_cab_model(db: Session, trip):
    """An own cab on a Dalmia or Decathlon trip is priced as its make in the vehicle master, whatever was sent; a hired
    one keeps the Model Name the dispatcher chose."""
    engine = ENGINES.get(trip.company_name)
    if engine is None or engine.cab_model is None or trip.hired:
        return trip
    return trip.model_copy(update={"vehicle_model": cab_models(db, trip.company_name).get(trip.cab_no, "")})


def _priced_by_card(trip) -> Engine | None:
    """The engine of the trip's client; None when it has no card, or is priced by Trip Type and has none yet."""
    if trip.company_name in TRIP_TYPES_BY_CLIENT and not trip.trip_type:
        return None
    return ENGINES.get(trip.company_name)


def quote(db: Session, trip) -> MisQuote:
    """The rate card's fare for a trip; ``fare`` is None, with the reason, when it cannot be worked out yet. A Dalmia or
    Decathlon trip's own cab is to have its Model Name from the master already (``with_cab_model``)."""
    engine = _priced_by_card(trip)
    if engine is None:
        return MisQuote(None)
    try:
        return engine.price(trip, read_card(db, engine.card))
    except ValueError as exc:   # the invoice code refuses a time or duration it cannot read
        return MisQuote(None, str(exc))


def fill_fare(db: Session, trip: MisTrip) -> MisTrip:
    """A trip being saved, with its rate card's package and, when no Trip Fare was typed, its fare.

    Package holds the package's fare as the old Excel MIS did, which the invoice uploader reads: a Rental keeps the
    package its hours and km reach; a P2P keeps no rental package fare, or the invoice would take it for a rental.
    A Decathlon Km to Km or airport transfer keeps its slab's or airport's fare, as the team's sheet did."""
    trip = with_cab_model(db, trip)
    engine = _priced_by_card(trip)
    if engine is None or not engine.fills:
        return trip
    values = trip.model_dump()
    if trip.trip_type == P2P and trip.package.isdigit() and int(trip.package) in rental_package_fares(db, trip.company_name):
        values["package"] = ""
    found = quote(db, trip)
    if found.fare is not None:
        parts = found.as_json()
        fare, package = parts.pop("fare"), parts.pop("package")
        parts.pop("note")
        if package:
            values["package"] = package
        if not trip.trip_fare:
            values.update(trip_fare=fare, total_trip_fare="", **parts)   # parts: the extras, when the card prices them
    return parse_trip(values)
