"""EEE-Taxi MIS: one row per corporate trip, entered by hand or uploaded.

Uber and Rapido are in the same sheet with one row for a driver's whole day: Trip Fare is the day's earnings,
Driver Hours the hours online, the driver's cash is in Cash to be Collected, and the last column (No of Trips) is
filled for them only.

Column order and headers follow the team's MMT_MIS.xlsx sheet. Every value is
kept as text (dates as YYYY-MM-DD, times as HH:MM) so a half-filled trip can
still be saved; drivers and cabs are checked against the masters and any
mismatch is reported with the trip instead of blocking the save.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Annotated, NamedTuple

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from sqlalchemy.orm import Session

from app.models import EeeTaxiMisTrip
from app.services.dalmia_rates import DALMIA, airport_location, location_name, vehicle_name
from app.services.decathlon_rates import AIRPORT_TRANSFER, DECATHLON, KM_TO_KM, class_name, store_name
from app.services.eee_taxi_cost_centres import normalize_vehicle_no
from app.services.eee_taxi_drivers import DriverRow, get_driver_rows
from app.services.eee_taxi_mis_zones import (
    OTHERS, PLATFORMS, canonical_company, canonical_zone, guess_zone, zone_on_card,
)
from app.services.eee_taxi_vehicles import get_vehicle_rows
from app.utils.clock import utcnow

# (key, Excel header) in the order of the team's "Corp Trips Mis" month sheets.
MIS_COLUMNS = [
    ("date", "Date"), ("dispatcher_name", "Dispatcher Name"), ("driver_id", "Driver ID"),
    ("driver_name", "Driver Name"), ("driver_contact", "Driver Cont No"), ("cab_no", "Cab No"),
    ("route_no", "DS no/Route No"), ("company_name", "Company Name"), ("guest_name", "Guest Name"),
    ("pickup_address", "Pickup Address"), ("pickup_zone", "Pickup Zone"), ("pickup_time", "Pick up Time"),
    ("drop_location", "Drop Location"), ("drop_zone", "Drop Zone"), ("drop_time", "Drop Time"),
    ("trip_end_date", "Trip End Date"), ("trip_duration", "Trip Duration"), ("hub_out", "Hub Out"),
    ("hub_in", "Hub In"), ("start_odometer", "Start Odometer"), ("end_odometer", "End Odometer"),
    ("total_kms", "Total kms"), ("dead_run_kms", "Dead Run Kms"), ("package", "Package"),
    ("extra_km_charges", "Km/Extra/Km Charges"), ("extra_time_charges", "Time Extra/Time Charges"),
    ("night_charge", "Night Charge 11pm to 5am"), ("trip_fare", "Trip Fare"), ("gst", "GST"), ("mcd", "MCD"),
    ("parking", "Parking"), ("toll", "Toll"), ("total_trip_fare", "Total Trip Fare"), ("driver_hours", "Driver Hours"),
    ("cash_to_receive", "Cash to be Collected"), ("remarks", "Remarks"), ("mmt_base_cost", "MMT Base Cost"),
    ("mmt_prepaid_amount", "MMT Peripaid Amt"), ("duty_closed_by", "Duty closed by"),
    ("b2c_payment_status", "B2C payment Status"),
    # Added for Uber and Rapido, after the sheet's own columns; empty on a corporate trip.
    ("no_of_trips", "No of Trips"),
]
DATE_KEYS = ("date", "trip_end_date")
OLD_CASH_KEY = "cash_collected"   # the Uber and Rapido column before 8 Dec 2026
RAPIDO_NAME = "Rapido"
TIME_KEYS = ("pickup_time", "drop_time")
NUMBER_KEYS = (
    "start_odometer", "end_odometer", "total_kms", "dead_run_kms", "extra_km_charges",
    "extra_time_charges", "night_charge", "trip_fare", "gst", "mcd", "parking", "toll",
    "total_trip_fare", "cash_to_receive", "mmt_base_cost", "mmt_prepaid_amount", "no_of_trips",
)
# Trip Fare already holds the package and extras; these are added on top for the total.
TOTAL_KEYS = ("trip_fare", "gst", "mcd", "parking", "toll")
# What a dispatcher enters when a trip is booked; the rest (Hub Out too, since 8 Dec 2026) when the duty closes.
DISPATCH_KEYS = (
    "dispatcher_name", "hired", "driver_id", "driver_name", "driver_contact", "cab_no", "company_name", "company_other",
    "guest_name", "guard_route", "vehicle_model",
    "pickup_address", "pickup_zone", "pickup_time", "drop_location", "drop_zone", "dalmia_location",
)
# A trip opened from the New trip form needs every one of these (the user, 8 Dec 2026), for every corporate client,
# hired cabs too. Uber and Rapido keep their short form; the MMT and MongoDB uploaders are not held to it.
BOOKING_KEYS = (
    "date", "company_name", "route_no", "dispatcher_name", "guest_name", "driver_name", "driver_id",
    "driver_contact", "cab_no", "pickup_address", "pickup_zone", "pickup_time", "drop_location", "drop_zone",
)
# A booking in the pipeline may wait for these (the dispatchers, 9 Dec 2026: the cab and driver of a later day are not
# known when it is booked). They are needed before the duty is closed or the trip leaves the pipeline.
CREW_KEYS = ("driver_name", "driver_id", "driver_contact", "cab_no")
# A hired cab on a Dalmia trip needs its Model Name, the vehicle type Dalmia's card is priced by (the user, 10 Dec 2026);
# an own cab's comes from the vehicle master. It is part of the cab, so a pipeline booking may wait for it too.
MODEL_KEY, MODEL_LABEL = "vehicle_model", "Model Name"
# Decathlon is priced by Sedan or SUV the same way (the user, 10 Dec 2026).
MODEL_CLIENTS = (DALMIA, DECATHLON)
# Trip Type by client: how its rate card works out the fare. Decathlon's are its three kinds of duty (10 Dec 2026).
TRIP_TYPES_BY_CLIENT = {"PWC": ("P2P", "Rental"), "EY": ("P2P", "Rental"), DALMIA: ("P2P", "Rental"),
                        DECATHLON: (KM_TO_KM, AIRPORT_TRANSFER, "Rental")}
TRIP_TYPE_NAMES = {re.sub(r"[^a-z0-9]", "", name.lower()): name
                   for names in TRIP_TYPES_BY_CLIENT.values() for name in names}
# A PWC or Decathlon rental's Hub In is this note, and a PWC trip has no Hub Out (the user, 10 Dec 2026).
HUB_TO_HUB, HUB_TO_HUB_CLIENTS = "20km hub to hub", ("PWC", DECATHLON)
DRIVER_MISSING, CAB_MISSING = "Driver missing", "Cab No missing"
# A trip stays Open until these are filled in.
CLOSING_KEYS = ("trip_fare", "drop_time", "total_kms")
# From this trip date on (the user, 8 Dec 2026) a corporate trip also needs its Trip End Date to close, and a Decathlon
# duty its Dead Run Kms. Older trips keep the old rule, so trips already closed stay closed.
CLOSING_RULES_FROM = "2026-12-08"
END_DATE_KEY = "trip_end_date"
HOURS_KEY = "driver_hours"   # needed from CLOSING_RULES_FROM on, for Uber and Rapido too
DEAD_RUN_CLIENT = "Decathlon"
# An Uber or Rapido day has no drop time or kms: it is closed once the day's earnings are in.
PLATFORM_CLOSING_KEYS = ("trip_fare",)
STATUSES = ("Open", "Closed")
MAX_LIST_ROWS = 8000   # a month is about 3,600 trips

Short = Annotated[str, Field(default="", max_length=120)]
Long = Annotated[str, Field(default="", max_length=500)]


class MisTrip(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    date: str = Field(min_length=1, max_length=20)
    dispatcher_name: Short
    driver_id: Short
    driver_name: Short
    driver_contact: str = Field(default="", max_length=20)
    cab_no: str = Field(default="", max_length=20)
    # "Yes" when the cab and driver were hired from outside for this trip, so neither is in the masters.
    hired: str = Field(default="", max_length=20)   # not a sheet column
    # "Yes" on a Capgemini guard route: the rate master adds the guard's fare.
    guard_route: str = Field(default="", max_length=20)   # not a sheet column
    # PWC, EY, Dalmia and Decathlon only (TRIP_TYPES_BY_CLIENT): decides how the rate card works out the fare.
    trip_type: str = Field(default="", max_length=20)   # not a sheet column
    # Dalmia: the vehicle type of its rate card (BYD, MGZS, Tigor, Citroen, Non EV); Decathlon: Sedan or SUV.
    # Dalmia only: for an airport transfer, the Dalmia location of the other end (dalmia_rates.LOCATIONS).
    vehicle_model: str = Field(default="", max_length=20)     # not a sheet column
    dalmia_location: str = Field(default="", max_length=40)   # not a sheet column
    route_no: str = Field(default="", max_length=64)
    company_name: str = Field(min_length=1, max_length=32)
    company_other: Short   # the client's name when Company Name is Others; not a sheet column
    guest_name: Long   # a shared cab lists every guest: "A/B/C"
    pickup_address: Long
    pickup_zone: Short
    pickup_time: str = ""
    drop_location: Long
    drop_zone: Short
    drop_time: str = ""
    trip_end_date: str = ""
    trip_duration: str = Field(default="", max_length=20)
    hub_out: Short   # a place ("Vasant Kunj") or a note ("20km hub to hub"), not a time
    hub_in: Short
    start_odometer: str = ""
    end_odometer: str = ""
    total_kms: str = ""
    dead_run_kms: str = ""
    package: Short
    extra_km_charges: str = ""
    extra_time_charges: str = ""
    night_charge: str = ""
    trip_fare: str = ""
    gst: str = ""
    mcd: str = ""
    parking: str = ""
    toll: str = ""
    total_trip_fare: str = ""
    driver_hours: str = Field(default="", max_length=20)
    cash_to_receive: str = ""
    remarks: Long
    mmt_base_cost: str = ""
    mmt_prepaid_amount: str = ""
    duty_closed_by: Short
    b2c_payment_status: Short
    no_of_trips: str = ""      # Uber and Rapido only: the rides this one row stands for
    # Uber's other figures for the day (hours on trip, confirmation rate, ...), for the Driver Revenue report.
    platform_details: dict[str, float] = Field(default_factory=dict)   # not a sheet column
    # The phone Uber's file has for the driver: it finds the row again when the file is uploaded again, even after
    # a person has put the right driver (with another mobile) on it.
    platform_phone: str = Field(default="", max_length=20)   # not a sheet column

    @field_validator(*DATE_KEYS)
    @classmethod
    def iso_date(cls, value: str) -> str:
        return format_date(value)

    @field_validator(*TIME_KEYS)
    @classmethod
    def hh_mm(cls, value: str) -> str:
        return format_time(value)

    @field_validator(*NUMBER_KEYS)
    @classmethod
    def number(cls, value: str) -> str:
        return format_number(value)

    @field_validator(HOURS_KEY)
    @classmethod
    def hours(cls, value: str) -> str:
        """Hours as a number: the form takes 4:30 as well as 4.5, and every sum of the column is a database one,
        which fails on anything that is not a number."""
        text = (value or "").strip()
        whole, colon, minutes = text.partition(":")
        if colon:
            if not (whole.isdigit() and minutes.isdigit() and int(minutes) < 60):
                raise ValueError(f"'{value}' is not a number of hours: write 4.5 or 4:30.")
            text = str(Decimal(int(whole)) + Decimal(int(minutes)) / 60)
        return format_number(text)

    @field_validator("cab_no")
    @classmethod
    def plate(cls, value: str) -> str:
        return normalize_vehicle_no(value)

    @field_validator("driver_contact")
    @classmethod
    def phone(cls, value: str) -> str:
        return normalize_phone(value)

    @field_validator("hired", "guard_route")
    @classmethod
    def yes_or_blank(cls, value: str) -> str:
        return "Yes" if value.lower() in ("yes", "y", "true", "hired") else ""

    @field_validator("company_name")
    @classmethod
    def company(cls, value: str) -> str:
        """Spelled as in the client list ('mongo db' -> 'MongoDB'); other names are refused."""
        match = canonical_company(value)
        if match is None:
            raise ValueError(f"'{value}' is not in the client list.")
        return match

    @field_validator("pickup_zone", "drop_zone")
    @classmethod
    def zone(cls, value: str) -> str:
        return canonical_zone(value)

    @field_validator("trip_type")
    @classmethod
    def known_trip_type(cls, value: str) -> str:
        key = re.sub(r"[^a-z0-9]", "", value.lower())
        if key and key not in TRIP_TYPE_NAMES:
            raise ValueError(f"'{value}' is not a trip type ({', '.join(TRIP_TYPE_NAMES.values())}).")
        return TRIP_TYPE_NAMES.get(key, "")

    @field_validator("dalmia_location")
    @classmethod
    def dalmia_place(cls, value: str) -> str:
        # A trip is read back long after it was saved: a place since renamed on the card stays as it was typed
        # (``off_card`` refuses it on a trip being entered).
        try:
            return location_name(value)
        except ValueError:
            return value

    @field_validator("route_no")
    @classmethod
    def no_dash(cls, value: str) -> str:
        return "" if value == "-" else value

    @property
    def platform(self) -> str:
        """'Yes' on an Uber or Rapido row (text, like ``hired``)."""
        return "Yes" if self.company_name in PLATFORMS else ""

    @property
    def closing_keys(self) -> tuple[str, ...]:
        if self.platform:
            return PLATFORM_CLOSING_KEYS + ((HOURS_KEY,) if self.date >= CLOSING_RULES_FROM else ())
        if self.date < CLOSING_RULES_FROM:
            return CLOSING_KEYS
        return CLOSING_KEYS + (END_DATE_KEY, HOURS_KEY) + (("dead_run_kms",) if self.company_name == DEAD_RUN_CLIENT else ())

    @property
    def missing(self) -> list[str]:
        """Sheet names of the closing fields still empty."""
        return [COLUMN_LABELS[key] for key in self.closing_keys if not getattr(self, key)]

    def booking_gaps(self, awaiting_crew: bool = False) -> list[str]:
        """Sheet names of the booking fields a trip opened by hand still lacks (none for Uber and Rapido).

        ``awaiting_crew`` is a pipeline booking still to be run: its cab and driver may come later.
        """
        if self.platform:
            # A Rapido day is typed in by hand and needs its cab (the user, 10 Dec 2026); Uber's come from its file.
            return [COLUMN_LABELS["cab_no"]] if self.company_name == RAPIDO_NAME and not self.cab_no else []
        # A hired driver has no Truein ID: the row says Hired instead.
        keys = [key for key in BOOKING_KEYS if not (self.hired and key == "driver_id")]
        if awaiting_crew:
            keys = [key for key in keys if key not in CREW_KEYS]
        gaps = [COLUMN_LABELS[key] for key in keys if not getattr(self, key)]
        if self.company_name in MODEL_CLIENTS and self.hired and not awaiting_crew and not self.vehicle_model:
            gaps.append(MODEL_LABEL)
        return gaps

    @property
    def status(self) -> str:
        return "Open" if self.missing else "Closed"

    def _model_name(self) -> str:
        """Model Name as the client's rate card spells it; another client's trip keeps none."""
        try:
            if self.company_name == DALMIA:
                try:
                    return vehicle_name(self.vehicle_model)
                except ValueError:
                    return self.vehicle_model      # a type since renamed on the card: kept, see ``off_card``
            if self.company_name == DECATHLON:
                return class_name(self.vehicle_model)
        except ValueError as exc:
            raise ValueError(f"{MODEL_LABEL}: {exc}") from None
        return ""

    def off_card(self) -> str:
        """Why this trip names a Dalmia vehicle type or location its rate card does not have ('' when it does).

        Asked of a trip being entered, never of one read back: the card's rows are renamed and removed on the
        Masters page, and a trip saved under the old name must still open."""
        if self.company_name != DALMIA:
            return ""
        try:
            vehicle_name(self.vehicle_model)
        except ValueError as exc:
            return f"{MODEL_LABEL}: {exc}"
        try:
            location_name(self.dalmia_location)
        except ValueError as exc:
            return f"Dalmia location: {exc}"
        return ""

    @property
    def still_open(self) -> str:
        """'Yes' while the duty is not closed (text, so a grouped database read can carry the same flag)."""
        return "Yes" if self.missing else ""

    @model_validator(mode="before")
    @classmethod
    def platform_cash(cls, values):
        """Uber and Rapido kept their cash in 'Cash Collected' until 8 Dec 2026; it is the cash to be collected."""
        if isinstance(values, dict) and OLD_CASH_KEY in values:
            values = dict(values)
            cash = values.pop(OLD_CASH_KEY)
            values["cash_to_receive"] = values.get("cash_to_receive") or cash
        return values

    @model_validator(mode="after")
    def derived_values(self):
        if self.company_name != OTHERS:
            self.company_other = ""
        if self.company_name != "Capgemini":
            self.guard_route = ""
        allowed = TRIP_TYPES_BY_CLIENT.get(self.company_name, ())
        if self.trip_type and allowed and self.trip_type not in allowed:
            raise ValueError(f"Trip Type: {self.trip_type} is not a {self.company_name} trip type ({', '.join(allowed)}).")
        if not allowed:
            self.trip_type = ""
        self.vehicle_model = self._model_name()
        if self.company_name != DALMIA:
            self.dalmia_location = ""
        if self.company_name == "PWC":
            self.hub_out = ""
        if self.company_name in HUB_TO_HUB_CLIENTS and self.trip_type == "Rental":
            self.hub_in = HUB_TO_HUB
        if self.company_name == DECATHLON:
            self.hub_out = store_name(self.hub_out)
        if not self.platform:
            self.no_of_trips, self.platform_details, self.platform_phone = "", {}, ""
        duration = trip_duration(self.date, self.pickup_time, self.trip_end_date, self.drop_time)
        if duration:
            self.trip_duration = duration
        if not self.platform and not self.driver_hours:
            self.driver_hours = hours_for_duration(self.trip_duration)
        if self.start_odometer and self.end_odometer:
            kms = Decimal(self.end_odometer) - Decimal(self.start_odometer)
            if kms < 0:
                raise ValueError("End Odometer is lower than Start Odometer.")
            # A typed Total kms stays: the old sheets add hub and dead-run km on top of the odometers.
            self.total_kms = self.total_kms or format_number(str(kms))
        if self.company_name == RAPIDO_NAME:
            self.cash_to_receive = self.trip_fare   # Rapido pays the driver in cash: all of it is to be collected
        if self.trip_fare:
            total = sum(Decimal(getattr(self, key) or "0") for key in TOTAL_KEYS)
            self.total_trip_fare = format_number(str(total))
        # A zone left empty is the address's, as the client's rate card names it; one that was typed is never changed.
        self.pickup_zone = self.pickup_zone or zone_on_card(self.company_name, guess_zone(self.pickup_address))
        self.drop_zone = self.drop_zone or zone_on_card(self.company_name, guess_zone(self.drop_location))
        if self.company_name == DALMIA and not self.dalmia_location:
            self.dalmia_location = airport_location(self.pickup_zone, self.drop_zone)
        return self


COLUMN_LABELS = dict(MIS_COLUMNS)
# The sheet's names, and the form's for the fields that are not sheet columns.
FIELD_LABELS = {**COLUMN_LABELS, "trip_type": "Trip Type", MODEL_KEY: MODEL_LABEL, "dalmia_location": "Dalmia location"}


def parse_trip(data: dict) -> MisTrip:
    """Validate one trip, naming the MIS column in every error message."""
    try:
        return MisTrip(**data)
    except ValidationError as exc:
        messages = []
        for error in exc.errors():
            column = FIELD_LABELS.get(error["loc"][0] if error["loc"] else "")
            text = error["msg"].removeprefix("Value error, ")
            messages.append(f"{column}: {text}" if column else text)
        raise ValueError("; ".join(messages)) from None


def format_date(value: str) -> str:
    value = (value or "").strip()
    if value in ("", "-"):
        return ""
    for pattern in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(value, pattern).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"'{value}' is not a date (use DD/MM/YYYY).")


def format_time(value: str) -> str:
    value = (value or "").strip()
    if value in ("", "-"):
        return ""
    match = re.fullmatch(r"(\d{1,2}):(\d{2})(?::\d{2})?", value)
    if not match or int(match[1]) > 23 or int(match[2]) > 59:
        raise ValueError(f"'{value}' is not a time (use HH:MM).")
    return f"{int(match[1]):02d}:{match[2]}"


def format_number(value: str) -> str:
    value = (value or "").strip().replace(",", "")
    if value in ("", "-"):
        return ""
    try:
        number = Decimal(value)
    except InvalidOperation:
        raise ValueError(f"'{value}' is not a number.") from None
    if not number.is_finite() or number < 0 or number >= 10 ** 9:
        raise ValueError(f"'{value}' is not a valid amount.")
    number = number.quantize(Decimal("0.01")).normalize()
    return format(number, "f")


def normalize_phone(value: str) -> str:
    digits = re.sub(r"\D", "", value or "")
    if len(digits) == 12 and digits.startswith("91"):
        return digits[2:]
    if len(digits) == 11 and digits.startswith("0"):
        return digits[1:]
    return digits


MIN_NAME_PREFIX = 4
MAX_FIX_ROWS = 200


class Crew(NamedTuple):
    """The driver and cab of a trip: all that the check against the masters reads."""
    driver_id: str
    driver_name: str
    driver_contact: str
    cab_no: str
    hired: str = ""
    still_open: str = "Yes"
    platform: str = ""
    awaiting: str = ""   # "Yes" for a pipeline booking: its cab and driver may still be to assign


def name_key(name: str) -> str:
    """'Umakant  Dwivedi.' and 'UMAKANTDWIVEDI' compare equal."""
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def name_fits(typed: str, driver: DriverRow) -> bool:
    """'Faisal' fits 'FAISAL KHAN'; a different name, or one too short to tell, does not."""
    key, full = name_key(typed), name_key(driver.name)
    return bool(key) and (key == full or (len(key) >= MIN_NAME_PREFIX and full.startswith(key)))


def id_key(value: str) -> str:
    """A Driver ID / Truein ID without case or punctuation ('eeed/vk-0044' = 'EEED/VK/0044'); 'N/A' is no ID."""
    key = re.sub(r"[^A-Z0-9]", "", (value or "").upper())
    return "" if key == "NA" else key


def of_driver(column, truein_id: str):
    """The rows of one driver in a table that keeps his Truein ID in a column of its own (or its key, on a row worked
    out for somebody who is not in the master)."""
    typed = (truein_id or "").strip()
    return column.in_(sorted({typed, typed.upper(), id_key(typed)} - {""}))


def hours_for_duration(duration: str) -> str:
    """Driver Hours from Trip Duration ('HH:MM'): the minutes rounded up to the hour, plus one (the user, 8 Dec 2026,
    as the MMT upload): 35 min is 2, 3 h 5 min is 5, exactly 2 h is 3."""
    match = re.fullmatch(r"(\d+):(\d{2})", duration or "")
    if not match:
        return ""
    minutes = int(match[1]) * 60 + int(match[2])
    return str(-(-minutes // 60) + 1)


def trip_duration(start_date: str, start_time: str, end_date: str, end_time: str) -> str:
    """'HH:MM' from pick-up to drop; a drop before pick-up with no end date means next day."""
    if not (start_date and start_time and end_time):
        return ""
    start = datetime.fromisoformat(f"{start_date}T{start_time}")
    end = datetime.fromisoformat(f"{end_date or start_date}T{end_time}")
    if end < start and not end_date:
        end += timedelta(days=1)
    if end < start:
        return ""
    minutes = int((end - start).total_seconds() // 60)
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def drop_before_pickup(trip: MisTrip) -> bool:
    """A drop dated (Trip End Date) and timed before the pick-up: a typing mistake (the user, 10 Dec 2026)."""
    if not (trip.date and trip.pickup_time and trip.drop_time and trip.trip_end_date):
        return False
    start = datetime.fromisoformat(f"{trip.date}T{trip.pickup_time}")
    return datetime.fromisoformat(f"{trip.trip_end_date}T{trip.drop_time}") < start


@dataclass
class MasterIndex:
    """Driver and cab lookups used to fill and check trips."""
    by_truein: dict[str, DriverRow] = field(default_factory=dict)
    by_phone: dict[str, list[DriverRow]] = field(default_factory=dict)   # two drivers can share a number
    by_name: dict[str, DriverRow] = field(default_factory=dict)
    all_names: list[tuple[str, DriverRow]] = field(default_factory=list)
    plates: set[str] = field(default_factory=set)

    @classmethod
    def build(cls, db: Session) -> "MasterIndex":
        index = cls(plates={row.vehicle_no for row in get_vehicle_rows(db)})
        names: dict[str, list[DriverRow]] = {}
        for driver in get_driver_rows(db):
            if id_key(driver.truein_id):
                index.by_truein[id_key(driver.truein_id)] = driver
            for phone in (driver.mobile, driver.alternate_mobile):
                owners = index.by_phone.setdefault(normalize_phone(phone), []) if normalize_phone(phone) else None
                if owners is not None and driver not in owners:
                    owners.append(driver)
            names.setdefault(name_key(driver.name), []).append(driver)
        # A name shared by two drivers cannot identify either of them.
        index.by_name = {name: rows[0] for name, rows in names.items() if len(rows) == 1}
        index.all_names = [(name, driver) for name, rows in names.items() for driver in rows]
        return index

    def find_by_name(self, name: str) -> DriverRow | None:
        """Same name ignoring spaces, case and dots; else the only master name starting with it."""
        key = name_key(name)
        if not key:
            return None
        if key in self.by_name:
            return self.by_name[key]
        if len(key) < MIN_NAME_PREFIX:
            return None
        starts = [driver for other, driver in self.all_names if other.startswith(key)]
        return starts[0] if len(starts) == 1 else None

    def find_driver(self, trip: MisTrip | Crew) -> DriverRow | None:
        """The Driver ID (Truein ID) decides when the trip has one.

        Without one (an uploaded file has none), the mobile and the name must both
        be the same master driver's; either alone is not enough.
        """
        key = id_key(trip.driver_id)
        if key:
            return self.by_truein.get(key)
        fits = [driver for driver in self.by_phone.get(trip.driver_contact, []) if name_fits(trip.driver_name, driver)]
        return fits[0] if len(fits) == 1 else None

    def _likely(self, trip: MisTrip | Crew) -> DriverRow | None:
        """Who the master probably means, named in the message on a trip that did not match."""
        owners = self.by_phone.get(trip.driver_contact, [])
        return owners[0] if len(owners) == 1 else self.find_by_name(trip.driver_name)

    def _half_match(self, trip: MisTrip | Crew) -> str:
        """Why a driver with no ID did not match, so the name or the mobile can be put right."""
        owners = self.by_phone.get(trip.driver_contact, [])
        named = self.find_by_name(trip.driver_name)
        if owners:
            return f"Driver mobile is {owners[0].name}'s in the master, but the name is {trip.driver_name or 'missing'}"
        if named and trip.driver_contact:
            return f"Driver {named.name} is in the master with a different mobile"
        if named:
            return f"Driver {named.name} is in the master, but the trip has no mobile to confirm it"
        return "Driver not in driver master"

    def fill(self, trip: MisTrip) -> MisTrip:
        """Copy the matched driver's Truein ID, master name and mobile onto the trip."""
        # A hired driver keeps what the dispatcher typed, even when a fleet driver has the same name.
        driver = None if trip.hired else self.find_driver(trip)
        if driver is None:
            return trip
        return trip.model_copy(update={
            "driver_id": driver.truein_id or trip.driver_id,
            "driver_name": driver.name,
            "driver_contact": normalize_phone(driver.mobile) or trip.driver_contact,
        })

    def driver_issue(self, trip: MisTrip | Crew) -> str:
        if trip.hired:
            # Hired with the cab: not in the master by design, so only an empty driver is worth a flag.
            return "" if trip.driver_name or trip.driver_contact else DRIVER_MISSING
        typed_id = id_key(trip.driver_id)
        if not (typed_id or trip.driver_name or trip.driver_contact):
            return DRIVER_MISSING
        driver = self.find_driver(trip)
        if driver is None and typed_id:
            # Say who the master thinks this is, so the wrong side (trip or master) can be corrected.
            known = self._likely(trip)
            hint = f" ({known.name} is {known.truein_id or 'without a Truein ID'} there)" if known else ""
            return f"Driver ID {trip.driver_id} not in driver master{hint}"
        if driver is None:
            return self._half_match(trip)
        # Someone who has since left drove their closed trips rightly; only a trip still to run is a problem.
        return "Driver is Deactive in the master" if driver.status == "Deactive" and trip.still_open else ""

    def cab_issue(self, trip: MisTrip | Crew) -> str:
        if trip.platform:   # Uber and Rapido name no cab
            return ""
        if not trip.cab_no:
            return CAB_MISSING
        return "" if trip.hired or trip.cab_no in self.plates else f"Cab {trip.cab_no} not in vehicle master"

    def crew_issues(self, trip: MisTrip | Crew, awaiting_crew: bool = False) -> tuple[str, str]:
        """The driver's problem and the cab's. A pipeline booking still waiting for its cab and driver
        (``awaiting_crew``) is not flagged for lacking them; one it names wrongly still is."""
        found = self.driver_issue(trip), self.cab_issue(trip)
        if not awaiting_crew:
            return found
        return tuple("" if problem in (DRIVER_MISSING, CAB_MISSING) else problem for problem in found)

    def issues(self, trip: MisTrip | Crew, awaiting_crew: bool = False) -> list[str]:
        return [problem for problem in self.crew_issues(trip, awaiting_crew) if problem]


@dataclass
class FixList:
    """Every driver and cab in an uploaded file that the masters do not know, with its trips."""
    index: MasterIndex
    trips: int = 0
    driver_trips: int = 0
    cab_trips: int = 0
    drivers: Counter = field(default_factory=Counter)
    cabs: Counter = field(default_factory=Counter)

    def note(self, trip: MisTrip) -> None:
        driver, cab = self.index.crew_issues(trip)
        if driver:
            self.drivers[(trip.driver_name, trip.driver_contact, driver)] += 1
        if cab:
            self.cabs[(trip.cab_no, cab)] += 1
        self.trips += bool(driver or cab)
        self.driver_trips += bool(driver)
        self.cab_trips += bool(cab)

    def report(self) -> dict:
        return {
            "need_fixing": self.trips, "drivers_to_fix": len(self.drivers), "driver_trips": self.driver_trips,
            "cabs_to_fix": len(self.cabs), "cab_trips": self.cab_trips,
            "fix_drivers": [{"name": name, "mobile": mobile, "problem": problem, "trips": count}
                            for (name, mobile, problem), count in self.drivers.most_common(MAX_FIX_ROWS)],
            "fix_cabs": [{"cab_no": cab, "problem": problem, "trips": count}
                         for (cab, problem), count in self.cabs.most_common(MAX_FIX_ROWS)],
        }


def trip_response(row: EeeTaxiMisTrip, index: MasterIndex) -> dict:
    trip = MisTrip(**row.data)
    driver = index.by_truein.get(id_key(trip.driver_id))
    # The trip's driver is Deactive in the master (the user, 17 Dec 2026): marked on the list and in the form,
    # closed trips too (``issues`` flags it on open trips only). The status is Truein's and is not changed here.
    found = None if trip.hired else index.find_driver(trip)
    return {
        **trip.model_dump(), "id": row.id, "department": (driver.department.strip() if driver else ""), "source": row.source, "status": trip.status, "missing": trip.missing,
        "driver_deactive": bool(found and found.status == "Deactive"),
        "in_pipeline": bool(row.in_pipeline),
        "created_by": row.created_by, "updated_by": row.updated_by,
        "updated_at": row.updated_at.isoformat() + "Z", "issues": index.issues(trip, awaiting_crew=bool(row.in_pipeline)),
    }


def find_duplicate(db: Session, trip: MisTrip, exclude_id: str | None = None) -> EeeTaxiMisTrip | None:
    """The same trip entered twice.

    An MMT booking id is used once ever. Other clients reuse a route number
    (often the guest's phone) day after day, so there a duplicate is the same
    client, route, date and pick-up time.
    """
    if not trip.route_no:
        return None
    query = db.query(EeeTaxiMisTrip).filter(
        EeeTaxiMisTrip.company_name == trip.company_name, EeeTaxiMisTrip.route_no == trip.route_no)
    if trip.company_name != "MMT":
        query = query.filter(EeeTaxiMisTrip.trip_date == date.fromisoformat(trip.date))
    if exclude_id:
        query = query.filter(EeeTaxiMisTrip.id != exclude_id)
    if trip.company_name == "MMT":
        return query.first()
    return next((row for row in query if (row.data or {}).get("pickup_time", "") == trip.pickup_time), None)


def copy_for_date(trip: MisTrip, new_date: str) -> MisTrip:
    """A fresh open booking of the same run on another day (shuttle rosters repeat daily)."""
    kept = {key: getattr(trip, key) for key in DISPATCH_KEYS}
    # A phone number used as the route number stays the same; a booking number does not.
    route_no = trip.route_no if re.fullmatch(r"\d{10}", trip.route_no) else ""
    return MisTrip(date=new_date, route_no=route_no, **kept)


def stamp_closer(trip: MisTrip, was_open: bool, closer: str) -> MisTrip:
    """Fill Duty closed by with whoever closes the trip, unless it was typed in."""
    if was_open and trip.status == "Closed" and not trip.duty_closed_by:
        return trip.model_copy(update={"duty_closed_by": closer[:120]})
    return trip


def store_trip(row: EeeTaxiMisTrip, trip: MisTrip, editor: str) -> EeeTaxiMisTrip:
    row.data = trip.model_dump()
    row.company_name = trip.company_name
    row.route_no = trip.route_no or None
    row.trip_date = date.fromisoformat(trip.date)
    row.updated_by = editor
    row.updated_at = utcnow()
    if trip.status == "Closed":
        row.in_pipeline = False   # the pipeline lists trips still to be run
    return row


def list_trips(db: Session, date_from: date | None, date_to: date | None,
               company: str = "") -> tuple[list[EeeTaxiMisTrip], bool]:
    """Every trip of a date range, for the Excel download. The page itself reads ``eee_taxi_mis_query``."""
    query = db.query(EeeTaxiMisTrip)
    if date_from:
        query = query.filter(EeeTaxiMisTrip.trip_date >= date_from)
    if date_to:
        query = query.filter(EeeTaxiMisTrip.trip_date <= date_to)
    if company:
        query = query.filter(EeeTaxiMisTrip.company_name == company)
    rows = query.order_by(EeeTaxiMisTrip.trip_date.desc(), EeeTaxiMisTrip.created_at.desc()).limit(MAX_LIST_ROWS + 1).all()
    rows.sort(key=lambda r: (r.trip_date, (r.data or {}).get("pickup_time", "")), reverse=True)
    return rows[:MAX_LIST_ROWS], len(rows) > MAX_LIST_ROWS
