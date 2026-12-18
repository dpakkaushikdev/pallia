"""PWC and EY fares for MIS trips, from the same rate cards and code as their invoices (the user, 8 Dec 2026).

Nothing here changes how a fare is worked out: a trip's fields are handed to the invoice code as one row would be.
PWC: Rental -> ``eee_taxi_rental_calc.calculate_rental_fare``, P2P -> ``RateCard.card_fare`` (route fare by zone).
EY: both -> ``ey_fares.calculate_ey_fare`` (P2P by minutes and km, Rental by package 4/40, 6/60, 8/80).
Dalmia (the user, 10 Dec 2026): Rental -> ``calculate_rental_fare`` with PWC's card and upgrade rule (upgrade minutes
and kms) but the vehicle's own 4/40 and 8/80 fares and extra km rate, extra time by the minute (hour rate / 60), and no
night charge (Dalmia's sheet has none); P2P -> the airport transfer fare of the trip's Dalmia location and vehicle type (``dalmia_rates``).
Decathlon (the user, 10 Dec 2026): Km to Km, Airport Transfer and Rental from its own card by Sedan or SUV
(``decathlon_rates``), with its night charge.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from types import SimpleNamespace

from sqlalchemy.orm import Session

from app.services import dalmia_rates as dal
from app.services import decathlon_rates as dec
from app.services.dalmia_rates import DALMIA, DalmiaRates, DalmiaVehicle, get_dalmia_rates, vehicle_type
from app.services.decathlon_rates import DECATHLON, DecathlonRates, get_decathlon_rates
from app.services.ey_csv import duration_minutes
from app.services.eee_taxi_rates import RateCard, get_rate_card
from app.services.eee_taxi_rental_calc import calculate_rental_fare
from app.services.ey_fares import calculate_ey_fare
from app.services.ey_rates import EyRateCard, get_ey_rates
from app.services.eee_taxi_cost_centres import normalize_vehicle_no
from app.services.eee_taxi_vehicles import vehicle_make_map

PWC, EY = "PWC", "EY"
RATE_CLIENTS = (PWC, EY, DALMIA, DECATHLON)
P2P, RENTAL = "P2P", "Rental"
TRIP_TYPES = (P2P, RENTAL, dec.KM_TO_KM, dec.AIRPORT_TRANSFER)
ZERO = Decimal("0")


@dataclass(frozen=True)
class MisQuote:
    fare: Decimal | None
    note: str = ""               # what the fare is, or why there is none yet
    package: str = ""            # the package charged (after an upgrade), for a rental
    extra_km: Decimal = ZERO
    extra_time: Decimal = ZERO
    night: Decimal = ZERO

    def as_json(self) -> dict:
        text = lambda value: f"{value:.2f}".rstrip("0").rstrip(".")
        return {"fare": text(self.fare) if self.fare is not None else "", "note": self.note, "package": self.package,
                "extra_km_charges": text(self.extra_km), "extra_time_charges": text(self.extra_time),
                "night_charge": text(self.night)}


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


def package_choices(db: Session) -> dict[str, list[dict]]:
    """Each client's rental packages for the form's drop-down: the package's fare is what Package holds."""
    pwc, ey, dalmia, decathlon = get_rate_card(db), get_ey_rates(db), get_dalmia_rates(db), get_decathlon_rates(db)
    return {
        PWC: [{"fare": pwc.small_fare, "label": f"{pwc.small_hours} hrs / {pwc.small_kms} km"},
              {"fare": pwc.large_fare, "label": f"{pwc.large_hours} hrs / {pwc.large_kms} km"}],
        EY: [{"fare": p.fare, "label": f"{p.hours} hrs / {p.kms} km"} for p in ey.packages],
        # By vehicle: Tigor and Citroen share 900 for 4/40, so the form shows the trip's own vehicle's packages.
        DALMIA: [{"fare": int(fare), "label": f"{hours} hrs / {kms} km", "vehicle": v.name}
                 for v in dalmia.vehicles if v.has_rental
                 for fare, hours, kms in ((v.rental_small, dalmia.small_hours, dalmia.small_kms),
                                          (v.rental_large, dalmia.large_hours, dalmia.large_kms))],
        DECATHLON: [{"fare": int(fare), "label": f"{hours} hrs / {kms} km", "vehicle": name, "kms": kms}
                    for name in dec.CLASSES for hours, kms, fare in decathlon.package_fares(name)],
    }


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


def _dalmia_card(pwc: RateCard, rates: DalmiaRates, vehicle: DalmiaVehicle) -> RateCard:
    """PWC's card and rules with the vehicle's Dalmia fares (the user, 10 Dec 2026: the same 4/40 to 8/80 switch)."""
    return replace(pwc, small_fare=int(vehicle.rental_small), small_hours=rates.small_hours, small_kms=rates.small_kms,
                   large_fare=int(vehicle.rental_large), large_hours=rates.large_hours, large_kms=rates.large_kms,
                   extra_km_rate=vehicle.extra_km_rate, extra_hour_rate=vehicle.extra_hour_rate, night_charge=ZERO,
                   routes=(), zone_areas=())


def _dalmia(trip, pwc: RateCard, rates: DalmiaRates) -> MisQuote:
    name = trip.vehicle_model
    if not name:
        return MisQuote(None, "Needs the Model Name of the cab (an own cab's comes from the vehicle master's make).")
    if trip.trip_type == P2P:
        if "Airport" not in (trip.pickup_zone, trip.drop_zone):
            return MisQuote(None, "Dalmia's P2P rates are airport transfers: a trip with no Airport end is typed by hand.")
        if not trip.dalmia_location:
            return MisQuote(None, "Choose the Dalmia location of the end that is not the Airport.")
        fare = rates.airport_fare(trip.dalmia_location, name)
        if fare is None:
            return MisQuote(None, f"No Dalmia airport fare for {name} from {trip.dalmia_location}: type the fare.")
        return MisQuote(fare, f"Dalmia airport transfer, {trip.dalmia_location}, {name}")
    vehicle = rates.vehicle(name)
    if vehicle is None or not vehicle.has_rental:
        return MisQuote(None, f"No Dalmia rental rate for {name}: type the fare.")
    card = _dalmia_card(pwc, rates, vehicle)
    inputs = _rental_inputs(trip, card.small_fare)
    if isinstance(inputs, str):
        return MisQuote(None, inputs)
    result = calculate_rental_fare(_row(trip, *inputs, "rental"), card)
    hours, kms = card.package_base(result.effective_package)
    # Dalmia's extra time is by the minute at the hour rate / 60 (the user, 10 Dec 2026: 1 h 10 min on a Tigor is
    # 150 + 10 x 2.50 = 175), not PWC's rounding to whole hours. The package and extra km are PWC's working.
    extra_time = (Decimal(result.excess_minutes) * vehicle.extra_hour_rate / 60).quantize(Decimal("0.01"), ROUND_HALF_UP)
    # The night charge is on the pick-up or the drop time falling in 11 pm to 5 am, not on the run between them
    # (the user, 18 Dec 2026: "pickup or drop anyone lying in this range"). Rentals only; an airport transfer has none.
    night = (rates.night_charge or ZERO) if dal.at_night(_clock(trip.pickup_time)) or dal.at_night(_clock(trip.drop_time)) else ZERO
    fare = Decimal(result.effective_package) + result.extra_km_charge + extra_time + night
    note = f"Dalmia {name} rental {hours} hrs / {kms} km" + (" with night charge" if night else "")
    return MisQuote(fare, note, str(result.effective_package), result.extra_km_charge, extra_time, night)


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


def rental_package_fares(db: Session, company: str) -> frozenset[int]:
    if company in (DALMIA, DECATHLON):
        return frozenset(int(c["fare"]) for c in package_choices(db)[company])
    return get_rate_card(db).rental_packages if company == PWC else get_ey_rates(db).rental_packages


MODEL_OF_MAKE = {DALMIA: vehicle_type, DECATHLON: dec.own_cab_class}


def cab_models(db: Session, company: str = DALMIA) -> dict[str, str]:
    """The client's Model Name of every cab of the vehicle master that has one: Dalmia 'HR55ZZ0001' -> 'Tigor',
    Decathlon -> 'Sedan'."""
    model_of = MODEL_OF_MAKE[company]
    return {normalize_vehicle_no(plate): kind for plate, make in vehicle_make_map(db).items() if (kind := model_of(make))}


def with_cab_model(db: Session, trip):
    """An own cab on a Dalmia or Decathlon trip is priced as its make in the vehicle master, whatever was sent; a hired
    one keeps the Model Name the dispatcher chose."""
    if trip.company_name not in MODEL_OF_MAKE or trip.hired:
        return trip
    return trip.model_copy(update={"vehicle_model": cab_models(db, trip.company_name).get(trip.cab_no, "")})


def quote(db: Session, trip) -> MisQuote:
    """The rate card's fare for a PWC, EY, Dalmia or Decathlon trip with a Trip Type; ``fare`` is None when it cannot be
    worked out yet. A Dalmia or Decathlon trip's own cab is to have its Model Name from the master already
    (``with_cab_model``)."""
    if trip.company_name not in RATE_CLIENTS or trip.trip_type not in TRIP_TYPES:
        return MisQuote(None)
    try:
        if trip.company_name == DALMIA:
            return _dalmia(trip, get_rate_card(db), get_dalmia_rates(db))
        if trip.company_name == DECATHLON:
            return _decathlon(trip, get_decathlon_rates(db))
        return _pwc(trip, get_rate_card(db)) if trip.company_name == PWC else _ey(trip, get_ey_rates(db))
    except ValueError as exc:   # the invoice code refuses a time or duration it cannot read
        return MisQuote(None, str(exc))
