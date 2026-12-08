"""PWC and EY fares for MIS trips, from the same rate cards and code as their invoices (the user, 8 Dec 2026).

Nothing here changes how a fare is worked out: a trip's fields are handed to the invoice code as one row would be.
PWC: Rental -> ``eee_taxi_rental_calc.calculate_rental_fare``, P2P -> ``RateCard.card_fare`` (route fare by zone).
EY: both -> ``ey_fares.calculate_ey_fare`` (P2P by minutes and km, Rental by package 4/40, 6/60, 8/80).
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from types import SimpleNamespace

from sqlalchemy.orm import Session

from app.services.eee_taxi_rates import RateCard, get_rate_card
from app.services.eee_taxi_rental_calc import calculate_rental_fare
from app.services.ey_fares import calculate_ey_fare
from app.services.ey_rates import EyRateCard, get_ey_rates

PWC, EY = "PWC", "EY"
RATE_CLIENTS = (PWC, EY)
P2P, RENTAL = "P2P", "Rental"
TRIP_TYPES = (P2P, RENTAL)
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
    pwc, ey = get_rate_card(db), get_ey_rates(db)
    return {
        PWC: [{"fare": pwc.small_fare, "label": f"{pwc.small_hours} hrs / {pwc.small_kms} km"},
              {"fare": pwc.large_fare, "label": f"{pwc.large_hours} hrs / {pwc.large_kms} km"}],
        EY: [{"fare": p.fare, "label": f"{p.hours} hrs / {p.kms} km"} for p in ey.packages],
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


def rental_package_fares(db: Session, company: str) -> frozenset[int]:
    return get_rate_card(db).rental_packages if company == PWC else get_ey_rates(db).rental_packages


def quote(db: Session, trip) -> MisQuote:
    """The rate card's fare for a PWC or EY trip with a Trip Type; ``fare`` is None when it cannot be worked out yet."""
    if trip.company_name not in RATE_CLIENTS or trip.trip_type not in TRIP_TYPES:
        return MisQuote(None)
    try:
        return _pwc(trip, get_rate_card(db)) if trip.company_name == PWC else _ey(trip, get_ey_rates(db))
    except ValueError as exc:   # the invoice code refuses a time or duration it cannot read
        return MisQuote(None, str(exc))
