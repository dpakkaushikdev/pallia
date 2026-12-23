"""EEE-Taxi MIS: list, add, edit, delete and upload corporate trips and Uber's days; MongoDB, Capgemini, Dalmia and
Decathlon rates."""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from urllib.parse import quote as url_quote
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.services import eee_taxi_bin, eee_taxi_trip_docs
from app.models import EeeTaxiDeletedRow
from app.models import EeeTaxiMisClient, EeeTaxiMisTrip, User
from app.services import eee_rights
from app.services.auth import require_permission
from app.services.eee_user_groups import rights_for
from app.utils.assets import script_version
from app.services.capgemini_rates import (
    CAPGEMINI, CapgeminiRates, capgemini_rate_response, get_capgemini_rates, save_capgemini_rates,
)
from app.services.dalmia_rates import (
    DALMIA, DalmiaRates, dalmia_rate_response, get_dalmia_rates, save_dalmia_rates,
    set_lists as set_dalmia_lists, zone_list as dalmia_zone_list,
)
from app.services.decathlon_rates import (
    AUTO_BANDS, CLASSES as DECATHLON_CLASSES, DecathlonRates, decathlon_rate_response, get_decathlon_rates,
    save_decathlon_rates,
    set_stores as set_decathlon_stores,
)
from app.services.eee_taxi_challans import Masters
from app.services.eee_taxi_driver_sync import attendance_today, sync_if_stale
from app.services.eee_taxi_drivers import get_driver_rows
from app.services.eee_taxi_hiring import photo_ids
from app.services.eee_taxi_earnings import read_uber_file, uber_range
from app.services.eee_taxi_mis import (
    HUB_TO_HUB, HUB_TO_HUB_CLIENTS, STATUSES, TRIP_TYPES_BY_CLIENT, FixList, MasterIndex, MisTrip, copy_for_date,
    drop_before_pickup, id_key, find_duplicate, list_trips, parse_trip, stamp_closer, store_trip, trip_response,
)
from app.services.eee_taxi_mis_fares import (
    DECATHLON, P2P, RATE_CLIENTS, cab_models, package_choices, quote, rental_package_fares, with_cab_model,
)
from app.services.eee_taxi_day_report import day_report, day_workbook
from app.services.eee_taxi_mis_excel import build_mis_workbook, parse_mmt_export
from app.services.eee_taxi_mis_mongodb import COMPANY as MONGODB, merge_file_values, parse_mongodb_report
from app.services.eee_taxi_mis_platforms import find_platform_day, row_problems, row_driver, save_days
from app.services.eee_taxi_mis_query import (
    FILTER_KEYS, TripFilter, column_values, dashboard, grouped, ist_today, list_page, view_total,
)
from app.services.eee_taxi_mis_zones import (
    OTHERS, ZONES, all_companies, canonical_company, new_company_name, set_added_companies,
)
from app.services.eee_taxi_vehicles import get_vehicle_rows
from app.services.mongodb_rates import MongoRateList, get_mongodb_rates, mongodb_rate_response, save_mongodb_rates

_eee_user = require_permission("eee_taxi")


def _load_clients(db: Session = Depends(get_db, scope="function")) -> None:
    """Every MIS request starts with the lists the masters hold — the clients, Decathlon's stores and Dalmia's vehicle
    types and locations — because the trip's own validators have no database session (each server instance has its
    own memory of them)."""
    set_added_companies([name for (name,) in db.query(EeeTaxiMisClient.name).order_by(EeeTaxiMisClient.created_at)])
    set_decathlon_stores(get_decathlon_rates(db).stores)
    dalmia = get_dalmia_rates(db)
    set_dalmia_lists([v.name for v in dalmia.vehicles], [p.location for p in dalmia.airport])


router = APIRouter(prefix="/api/eee-taxi/mis", tags=["eee-taxi"], dependencies=[Depends(_load_clients)])
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_UBER_BYTES = 2 * 1024 * 1024
PAGE_SIZE = 50
MAX_PAGE_SIZE = 200
View = Literal["all", "open", "closed", "fix", "pipeline", "docs"]


class TripIds(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[str] = Field(min_length=1, max_length=3000)


class PipelineChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[str] = Field(min_length=1, max_length=500)
    in_pipeline: bool


class MongoRateUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    edit_password: str = Field(default="", max_length=128)   # ignored since 18 Dec 2026
    rates: MongoRateList


class CapgeminiRateUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    edit_password: str = Field(default="", max_length=128)   # ignored since 18 Dec 2026
    rates: CapgeminiRates


class DalmiaRateUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    edit_password: str = Field(default="", max_length=128)   # ignored since 18 Dec 2026
    rates: DalmiaRates


class DecathlonRateUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    edit_password: str = Field(default="", max_length=128)   # ignored since 18 Dec 2026
    rates: DecathlonRates


# Trips opened by hand from this moment (UTC) on must have every booking field; older ones can still be closed as they are.
BOOKING_RULE_FROM = datetime(2026, 12, 7, 18, 30)   # 8 Dec 2026, 00:00 IST


class NewClient(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=60)


class TripCopy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[str] = Field(min_length=1, max_length=500)
    date: date


def _matches(trip: dict, query: str) -> bool:
    keys = ("guest_name", "driver_name", "driver_id", "cab_no", "route_no", "pickup_address", "drop_location",
            "company_other")
    return query in " ".join(trip.get(k, "") for k in keys).lower()


def _client(company: str) -> str:
    """Client list spelling of a filter value ('' for all clients)."""
    return canonical_company(company) or company.strip()


def _filtered(db: Session, date_from: date | None, date_to: date | None, company: str, q: str, status: str = ""):
    rows, truncated = list_trips(db, date_from, date_to, _client(company))
    index = MasterIndex.build(db)
    trips = [trip_response(row, index) for row in rows]
    query = q.strip().lower()
    return [t for t in trips if (not query or _matches(t, query)) and (not status or t["status"] == status)], truncated


def _closer(user: User) -> str:
    return user.full_name or user.email


DUPLICATE = "Another trip is already entered"   # eee_mis.js offers Save anyway on an edit when it sees this


def _already_entered(conflict: EeeTaxiMisTrip) -> HTTPException:
    """Names the other trip — its time, guest, driver and cab — so it is not read as the trip being edited."""
    data = conflict.data or {}
    at = data.get("pickup_time") or "no pick-up time"
    who = " · ".join(part for part in (data.get("guest_name"), data.get("driver_name"), data.get("cab_no")) if part)
    return HTTPException(409, f"{DUPLICATE} for {conflict.company_name} route {conflict.route_no} on "
                              f"{conflict.trip_date:%d/%m/%Y} at {at}" + (f" ({who})" if who else "") +
                              ". The same client, route, date and pick-up time count as one trip entered twice.")


def _one_day_each(db: Session, trip: MisTrip, exclude_id: str | None = None) -> None:
    """Uber and Rapido have one row a driver a day; a second one is refused."""
    if find_platform_day(db, trip, exclude_id):
        raise HTTPException(409, f"{trip.driver_name or 'This driver'} already has a {trip.company_name} row for "
                                 f"{date.fromisoformat(trip.date):%d/%m/%Y}. Change that one: {trip.company_name} is one row a "
                                 "driver a day.")


def _chosen(date_from: date | None = None, date_to: date | None = None,
            company: str = Query("", max_length=32), q: str = Query("", max_length=120),
            view: View = "all", pipeline_from: date | None = None,
            filters: str = Query("", max_length=20000), sort: str = Query("", max_length=40),
            sort_dir: int = Query(1, ge=-1, le=1)) -> TripFilter:
    if sort and sort not in FILTER_KEYS:
        raise HTTPException(422, f"Cannot sort by {sort}.")
    return TripFilter(date_from, date_to, _client(company), q, view, pipeline_from, _column_filters(filters),
                      sort, -1 if sort_dir < 0 else 1)


def _column_filters(text: str) -> tuple[tuple[str, tuple[str, ...]], ...]:
    """The column filters as the page sends them: JSON, each column with the values left ticked."""
    if not text:
        return ()
    try:
        chosen = json.loads(text)
    except ValueError:
        raise HTTPException(422, "The column filters could not be read.") from None
    if not isinstance(chosen, dict) or not all(isinstance(v, list) for v in chosen.values()):
        raise HTTPException(422, "The column filters could not be read.")
    unknown = [key for key in chosen if key not in FILTER_KEYS]
    if unknown:
        raise HTTPException(422, f"There is no column {unknown[0]} to filter.")
    return tuple((key, tuple(str(v) for v in values)) for key, values in chosen.items())


@router.get("")
def read(chosen: TripFilter = Depends(_chosen), page: int = Query(1, ge=1, le=100000),
         page_size: int = Query(PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
         _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """One page of a tab (All, Open, Closed, Needs fixing, Pipeline).

    ``summary`` counts every tab for the dates, client and search chosen, so the
    page can show them without reading the trips. The Pipeline tab ignores the
    dates: it lists marked trips from today (``pipeline_from``) onward, soonest first.
    """
    index = MasterIndex.build(db)
    rows, summary = list_page(db, index, chosen, page, page_size)
    trips = [trip_response(row, index) for row in rows]
    # What the invoice expects of each trip on the page against what is filed: the Documents column
    # ("4/5" and what is missing). Five fields a row and a grouped count a client, nothing more.
    papers = eee_taxi_trip_docs.scan(db, [EeeTaxiMisTrip.id.in_([row.id for row in rows])]) if rows else {}
    for one in trips:
        one["docs"] = papers.get(one["id"])
    return {"trips": trips, "page": page, "page_size": page_size,
            "total": view_total(summary, chosen.view), "summary": summary,
            # What the recycle bin is holding, so its button can carry the number without a request of
            # its own and is right again after every delete (the list reloads anyway).
            "bin_waiting": eee_taxi_bin.waiting(db)}


@router.get("/values")
def read_values(column: str = Query(..., max_length=40), chosen: TripFilter = Depends(_chosen),
                _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """The values of one column in the chosen tab, for its Excel-like filter."""
    if column not in FILTER_KEYS:
        raise HTTPException(422, f"There is no column {column} to filter.")
    return column_values(db, MasterIndex.build(db), chosen, column)


@router.get("/dashboard")
def read_dashboard(year: int | None = Query(None, ge=2000, le=2100), month: int | None = Query(None, ge=1, le=12),
                   _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """Trips, kms and fare of a month, a year or everything; ``years`` lists the years that have trips."""
    return dashboard(db, year, month)


@router.get("/summary")
def read_summary(group: Literal["company_name", "date", "dispatcher_name", "driver_name", "cab_no", "pickup_zone"],
                 chosen: TripFilter = Depends(_chosen),
                 _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """The chosen tab's trips added up by client, date, dispatcher, driver, cab or pickup zone."""
    return {"groups": grouped(db, MasterIndex.build(db), chosen, group)}


def _page_version() -> str:
    """The MIS script version the server is serving; an open tab compares it with its own to see it is out of date.

    It must be worked out exactly as ``/`` works out the tag it serves, which is why both call
    ``script_version`` (app/utils/assets.py). Until 19 Dec 2026 this read the ``?v=`` out of index.html, but
    that is only a placeholder: ``_versioned_index`` replaces it with a hash of the file before the page goes
    out, so the two never matched and "This page has been updated" could not be cleared by reloading.
    """
    return script_version("eee_mis.js")


@router.get("/lookups")
def lookups(_: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """Choices for the trip form: drivers (with today's clock-in from Truein), cabs and companies."""
    sync_if_stale(db)
    today, photos = attendance_today(db), photo_ids(db)
    _dalmia_card = get_dalmia_rates(db)
    return {
        # photo: the id of the driver's photo in HR -> Driver Hiring, shown beside his name in the Driver Name list.
        "drivers": [{"name": d.name, "truein_id": d.truein_id, "mobile": d.mobile,
                     "alternate_mobile": d.alternate_mobile, "status": d.status, "today": today.get(id_key(d.truein_id)),
                     "photo": photos.get(id_key(d.truein_id)) if d.truein_id else None}
                    for d in get_driver_rows(db)],
        "cabs": sorted(row.vehicle_no for row in get_vehicle_rows(db)),
        "companies": list(all_companies()), "statuses": list(STATUSES), "zones": list(ZONES),
        # A client whose rate card names its own places gets them as its zone list (the user, 17 Dec 2026: "drop down
        # should always reference the masters"): Dalmia's Airport and ten locations. The others keep the MIS zones,
        # which their cards already price by.
        "zones_by_client": {DALMIA: list(dalmia_zone_list())},
        "capgemini_rates": get_capgemini_rates(db).model_dump(mode="json"),
        "rate_packages": package_choices(db),
        # Model Name: a hired cab's is chosen from the card's vehicle types, an own cab's is its make in the master.
        # Every list is the card's own: a vehicle type, a location or a package is added on Masters, Dalmia rates.
        "dalmia": {"vehicles": [v.name for v in _dalmia_card.vehicles],
                   "locations": [p.location for p in _dalmia_card.airport], "cab_models": cab_models(db),
                   "zone_locations": {p.location: p.location for p in _dalmia_card.airport}},
        # Decathlon: Sedan or SUV (an own cab's from the master), and the stores a duty starts from (Hub Out).
        "decathlon": {"vehicles": list(DECATHLON_CLASSES), "cab_models": cab_models(db, DECATHLON),
                      "stores": list(get_decathlon_rates(db).stores), "auto_package": {"bands": AUTO_BANDS}},
        "trip_types": TRIP_TYPES_BY_CLIENT, "hub_to_hub": {"note": HUB_TO_HUB, "clients": list(HUB_TO_HUB_CLIENTS)},
        "page_version": _page_version(),
    }


@router.post("/clients", status_code=201)
def add_client(body: NewClient, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """Add a client to the list every dispatcher chooses from."""
    try:
        name = new_company_name(body.name)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    db.add(EeeTaxiMisClient(name=name, created_by=user.email))
    db.commit()
    _load_clients(db)
    return {"name": name, "companies": list(all_companies())}


@router.get("/day")
def day(day: date | None = Query(None, alias="date"), _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """One day in full, as the dispatcher's daily report (the user, 18 Dec 2026): yesterday when no date is given.
    The page works every figure out from the trips and drivers sent, so its filters ask nothing more."""
    chosen = day or (ist_today() - timedelta(days=1))
    if chosen > ist_today():
        raise HTTPException(422, "That day has not come yet.")
    sync_if_stale(db)
    return day_report(db, chosen)


@router.get("/day/export")
def day_export(day: date | None = Query(None, alias="date"), _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    chosen = day or (ist_today() - timedelta(days=1))
    if chosen > ist_today():
        raise HTTPException(422, "That day has not come yet.")
    sync_if_stale(db)
    return Response(day_workbook(day_report(db, chosen)),
                    headers={"Content-Disposition": f'attachment; filename="Day_report_{chosen}.xlsx"'},
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@router.get("/export")
def export(date_from: date | None = None, date_to: date | None = None,
           company: str = Query("", max_length=32), q: str = Query("", max_length=120),
           status: Literal["", "Open", "Closed"] = "", filters: str = Query("", max_length=20000),
           _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    trips, _truncated = _filtered(db, date_from, date_to, company, q, status)
    # Several clients ticked in the Client box come as the Company column's filter (the user, 17 Dec 2026).
    clients = {_client(value) for key, values in _column_filters(filters) if key == "company_name" for value in values}
    if clients:
        trips = [t for t in trips if t["company_name"] in clients]
    trips.sort(key=lambda t: (t["date"], t["pickup_time"]))
    # The sheet has no column for a one-off client's name, so it rides in Company Name.
    trips = [{**t, "company_name": f"{OTHERS} - {t['company_other']}"} if t["company_other"] else t for t in trips]
    # Nor one for a hired cab; the old sheets wrote such trips with a word in the Driver ID column.
    trips = [{**t, "driver_id": "Hired"} if t["hired"] and not t["driver_id"] else t for t in trips]
    named = _client(company) if _client(company) in all_companies() else (next(iter(clients)) if len(clients) == 1 else "")
    label = re.sub(r"[^A-Za-z0-9]+", "", named) if named else ("Several" if clients else "All")
    name = f"MIS_{label}_{date_from or 'start'}_to_{date_to or 'latest'}.xlsx"
    return Response(build_mis_workbook(trips), headers={"Content-Disposition": f'attachment; filename="{name}"'},
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@router.get("/mongodb-rates")
def read_mongodb_rates(_: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    return mongodb_rate_response(db)


@router.put("/mongodb-rates")
def update_mongodb_rates(body: MongoRateUpdate, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    save_mongodb_rates(db, body.rates, user.email)
    return mongodb_rate_response(db)


@router.get("/capgemini-rates")
def read_capgemini_rates(_: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    return capgemini_rate_response(db)


@router.put("/capgemini-rates")
def update_capgemini_rates(body: CapgeminiRateUpdate, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    save_capgemini_rates(db, body.rates, user.email)
    return capgemini_rate_response(db)


@router.get("/dalmia-rates")
def read_dalmia_rates(_: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    return dalmia_rate_response(db)


@router.put("/dalmia-rates")
def update_dalmia_rates(body: DalmiaRateUpdate, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    save_dalmia_rates(db, body.rates, user.email)
    return dalmia_rate_response(db)


@router.get("/decathlon-rates")
def read_decathlon_rates(_: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    return decathlon_rate_response(db)


@router.put("/decathlon-rates")
def update_decathlon_rates(body: DecathlonRateUpdate, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    save_decathlon_rates(db, body.rates, user.email)
    return decathlon_rate_response(db)


def _parse(body: dict) -> MisTrip:
    try:
        return parse_trip(body)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


def _rate_card_fare(db: Session, trip: MisTrip) -> MisTrip:
    """A PWC, EY, Dalmia or Decathlon trip with a Trip Type gets its rate card's package and, with no Trip Fare, its fare.

    Package holds the package's fare as the old Excel MIS did, which the invoice uploader reads: a Rental keeps the
    package its hours and km reach; a P2P keeps no rental package fare, or the invoice would take it for a rental.
    A Decathlon Km to Km or airport transfer keeps its slab's or airport's fare, as the team's sheet did."""
    if trip.company_name not in RATE_CLIENTS or not trip.trip_type:
        return trip
    values = trip.model_dump()
    if trip.trip_type == P2P and trip.package.isdigit() and int(trip.package) in rental_package_fares(db, trip.company_name):
        values["package"] = ""
    found = quote(db, trip)
    if found.fare is not None:
        parts = found.as_json()
        if parts["package"]:
            values["package"] = parts["package"]
        if not trip.trip_fare:
            values.update({"trip_fare": parts["fare"], "total_trip_fare": "",
                           **{key: parts[key] for key in ("extra_km_charges", "extra_time_charges", "night_charge")}})
    return _parse(values)


@router.post("/quote")
def read_quote(body: dict = Body(...), _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """The rate card fare of a PWC, EY, Dalmia or Decathlon trip as typed in the form (PWC and EY by the invoice code).

    The form sends the trip as the list gave it (id, status, issues, ...); only the trip's own fields are read."""
    trip = _parse({key: value for key, value in body.items() if key in MisTrip.model_fields})
    return quote(db, with_cab_model(db, trip)).as_json()


# A cab number as the user gave it (10 Dec 2026): "XX12XX1234", the series of one or two letters.
CAB_NO = re.compile(r"[A-Z]{2}\d{2}[A-Z]{1,2}\d{4}")


def _check_booking(trip: MisTrip, in_pipeline: bool = False) -> None:
    """Every booking field; a pipeline booking still to be run may wait for its cab and driver."""
    waiting = in_pipeline and trip.status == "Open"
    # Stored as digits (normalize_phone); a driver of the master has the master's mobile (MasterIndex.fill).
    if trip.driver_contact and len(trip.driver_contact) != 10:
        raise HTTPException(422, "Driver Cont No must be a 10-digit mobile number.")
    # Stored in capitals without spaces (normalize_vehicle_no); every cab of the vehicle master has this shape.
    if trip.cab_no and not CAB_NO.fullmatch(trip.cab_no):
        raise HTTPException(422, f"Cab No {trip.cab_no} is not a cab number: write it like XX12XX1234.")
    gaps = trip.booking_gaps(awaiting_crew=waiting)
    if not gaps:
        return
    start = "Before closing the duty fill in " if in_pipeline and not waiting else "To open a trip fill in "
    raise HTTPException(422, start + ", ".join(gaps) + ".")


def _check_drop_time(trip: MisTrip) -> None:
    if drop_before_pickup(trip):
        raise HTTPException(422, f"Drop Time {trip.drop_time} on {trip.trip_end_date} is before the Pick up Time "
                                 f"{trip.pickup_time} on {trip.date}: check the Drop Time and Trip End Date.")


def _check_leaving_pipeline(rows: list[EeeTaxiMisTrip]) -> None:
    """A booking that waited for its cab and driver has them before it leaves the pipeline: nothing is changed otherwise."""
    for row in rows:
        if not (row.in_pipeline and _held_to_booking(row)):
            continue
        trip = MisTrip(**row.data)
        gaps = trip.booking_gaps()
        if gaps:
            day = date.fromisoformat(trip.date).strftime("%d/%m/%Y")
            raise HTTPException(422, f"{trip.guest_name or 'The trip'} of {day} still needs {', '.join(gaps)}. Assign the "
                                     "cab and driver first, or delete the trip if the booking is cancelled.")


def _held_to_booking(row: EeeTaxiMisTrip) -> bool:
    """A trip opened from the New trip form since the rule began; uploaded and older trips are not held to it."""
    return row.source == "manual" and row.created_at is not None and row.created_at >= BOOKING_RULE_FROM


def _capgemini_fare(db: Session, trip: MisTrip) -> MisTrip:
    """A Capgemini trip with no Trip Fare gets the rate master's, when the master gives one (not above its last slab)."""
    if trip.company_name != CAPGEMINI or trip.trip_fare:
        return trip
    fare = get_capgemini_rates(db).fare(trip.pickup_zone, trip.drop_zone, trip.total_kms, trip.guard_route == "Yes")
    return trip if fare is None else _parse({**trip.model_dump(), "trip_fare": str(fare), "total_trip_fare": ""})


@router.post("", status_code=201)
def create(body: dict = Body(...), pipeline: bool = False,
           user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    index = MasterIndex.build(db)
    trip = stamp_closer(index.fill(_rate_card_fare(db, with_cab_model(db, _capgemini_fare(db, _parse(body))))), True, _closer(user))
    # The user, 10 Dec 2026: the trip is booked in the name of whoever creates it, and that cannot be typed over.
    trip = trip.model_copy(update={"dispatcher_name": _closer(user)[:120]})
    _check_booking(trip, in_pipeline=pipeline)
    _check_drop_time(trip)
    conflict = find_duplicate(db, trip)
    if conflict:
        raise _already_entered(conflict)
    _one_day_each(db, trip)
    row = store_trip(EeeTaxiMisTrip(source="manual", created_by=user.email, in_pipeline=pipeline), trip, user.email)
    db.add(row)
    db.commit()
    return trip_response(row, index)


@router.put("/{trip_id}")
def update(trip_id: str, body: dict = Body(...), allow_duplicate: bool = False,
           user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    row = db.get(EeeTaxiMisTrip, trip_id)
    if row is None:
        raise HTTPException(404, "Trip not found. It may have been deleted.")
    index = MasterIndex.build(db)
    was_open = MisTrip(**row.data).status == "Open"
    # The form does not show Uber's other figures of the day or the phone in its file, so they ride along from the row.
    kept = {key: (row.data or {})[key] for key in ("platform_details", "platform_phone") if key in (row.data or {})}
    body = {**kept, **body}
    trip = stamp_closer(index.fill(_rate_card_fare(db, with_cab_model(db, _capgemini_fare(db, _parse(body))))), was_open, _closer(user))
    booked_by = (row.data or {}).get("dispatcher_name")
    if booked_by:   # who booked the trip is not changed by an edit (the user, 10 Dec 2026)
        trip = trip.model_copy(update={"dispatcher_name": booked_by})
    if _held_to_booking(row):
        _check_booking(trip, in_pipeline=bool(row.in_pipeline))
    _check_drop_time(trip)
    # A closed duty is not reopened by emptying one of its closing fields (the user, 8 Dec 2026).
    if not was_open and trip.status == "Open":
        raise HTTPException(422, "This duty is closed: " + ", ".join(trip.missing) + " cannot be left empty.")
    # Correcting a trip (a pick-up time typed PM for AM, say) can land it on another row's time. The person is
    # looking at both trips, so the page offers Save anyway and sends it back with allow_duplicate (18 Dec 2026).
    conflict = find_duplicate(db, trip, exclude_id=trip_id)
    if conflict and not allow_duplicate:
        raise _already_entered(conflict)
    _one_day_each(db, trip, exclude_id=trip_id)
    store_trip(row, trip, user.email)
    db.commit()
    return trip_response(row, index)


@router.post("/delete")
def delete(body: TripIds, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """A dispatcher cancels an open booking himself; a closed duty takes the Delete right (the user, 18 Dec 2026).

    The Edit right is enough to reach here (app/services/eee_rights.py); a trip that has been run and billed is
    deleted only by an admin or a user with Delete on MIS, Trips.
    """
    if not eee_rights.allowed(rights_for(db, user), ("mis.trips",), eee_rights.DELETE):
        closed = sum(1 for (data,) in db.query(EeeTaxiMisTrip.data).filter(EeeTaxiMisTrip.id.in_(body.ids))
                     if MisTrip(**(data or {})).status == "Closed")
        if closed:
            raise HTTPException(403, f"{closed} of the trips chosen {'is' if closed == 1 else 'are'} closed. "
                                     "A closed duty is deleted by an admin or a user with the Delete tick on "
                                     "MIS, Trips. Open trips can be deleted here.")
    # The bin first, in the same transaction (22 Dec 2026): a trip is never deleted without its copy, and
    # if the copy cannot be written the delete rolls back with it. See app/services/eee_taxi_bin.py.
    rows = db.query(EeeTaxiMisTrip).filter(EeeTaxiMisTrip.id.in_(body.ids)).all()
    bin_ids = [one.id for one in rows]
    eee_taxi_bin.put_trips(db, rows, user.email)
    deleted = db.query(EeeTaxiMisTrip).filter(EeeTaxiMisTrip.id.in_(body.ids)).delete(synchronize_session=False)
    db.commit()
    return {"deleted": deleted, "row_ids": bin_ids}


@router.get("/bin")
def deleted_bin(_: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """What has been deleted and can still be put back. Opening the bin is also when it is swept."""
    eee_taxi_bin.prune(db)
    return {"rows": eee_taxi_bin.listing(db), "keep_days": eee_taxi_bin.KEEP_DAYS,
            "started_on": eee_taxi_bin.STARTED_ON.isoformat()}


@router.post("/bin/restore")
def restore(body: TripIds, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """Put deleted trips back, with their own ids. ``ids`` are the bin's rows, not the trips'; a trip that
    is already back is counted and skipped, so pressing Undo twice cannot double a booking."""
    if not body.ids:
        raise HTTPException(400, "Choose what to put back.")
    return eee_taxi_bin.restore_trips(db, body.ids, user.email)


@router.post("/bin/restore-rows")
def restore_rows(body: TripIds, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """Undo, straight after a delete: the trips' own ids, which is what the delete answered with."""
    if not body.ids:
        raise HTTPException(400, "Choose what to put back.")
    found = (db.query(EeeTaxiDeletedRow.id)
             .filter(EeeTaxiDeletedRow.kind == eee_taxi_bin.MIS_TRIP,
                     EeeTaxiDeletedRow.row_id.in_(body.ids),
                     EeeTaxiDeletedRow.restored_at.is_(None)).all())
    return eee_taxi_bin.restore_trips(db, [one for (one,) in found], user.email)


# ---- a trip's supporting documents, filed at close (the user, 22 Dec 2026) ----

MAX_DOC_BYTES = 3 * 1024 * 1024
DOC_TYPES = {b"%PDF-": ("application/pdf", ".pdf")}


def _trip_or_404(db, trip_id):
    row = db.get(EeeTaxiMisTrip, trip_id)
    if row is None:
        raise HTTPException(404, "Trip not found. It may have been deleted.")
    return row, MisTrip(**row.data)


@router.get("/{trip_id}/documents")
def trip_documents(trip_id: str, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """What the close form offers for this trip, and what is already filed against its route."""
    _, trip = _trip_or_404(db, trip_id)
    offer = eee_taxi_trip_docs.offer(trip)
    offer["filed"] = eee_taxi_trip_docs.filed(db, offer["profile"], trip.route_no)
    offer["files"] = eee_taxi_trip_docs.files_filed(db, offer["profile"], trip.route_no)
    return offer


@router.get("/{trip_id}/documents/{file_id}")
def trip_document(trip_id: str, file_id: str, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """One filed document, inline, for the close form's preview (23 Dec 2026). The same file as the Documents tab
    serves; this door needs See on MIS Trips, which the dispatcher has, not a Documents right."""
    from app.services.eee_taxi_files import document_bytes
    _, trip = _trip_or_404(db, trip_id)
    file = eee_taxi_trip_docs.file_of(db, eee_taxi_trip_docs.profile_of(trip), trip.route_no, file_id)
    if file is None:
        raise HTTPException(404, "No such document on this trip.")
    return Response(document_bytes(file), media_type=file.content_type, headers={
        "Content-Disposition": f"inline; filename*=UTF-8''{url_quote(file.filename, safe='')}",
        "Cache-Control": "private, max-age=86400, immutable", "X-Content-Type-Options": "nosniff"})


@router.delete("/{trip_id}/documents/{file_id}")
def remove_trip_document(trip_id: str, file_id: str, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """Take one filed document off the trip's route, as the Documents tab's Remove does."""
    _, trip = _trip_or_404(db, trip_id)
    profile = eee_taxi_trip_docs.profile_of(trip)
    entry = eee_taxi_trip_docs.entry_of(db, profile, trip.route_no)
    file = eee_taxi_trip_docs.file_of(db, profile, trip.route_no, file_id)
    if entry is None or file is None:
        raise HTTPException(404, "No such document on this trip.")
    eee_taxi_trip_docs.remove_file(db, entry, file, user.email)
    return {"removed": file_id, "filed": eee_taxi_trip_docs.filed(db, profile, trip.route_no),
            "files": eee_taxi_trip_docs.files_filed(db, profile, trip.route_no)}


@router.post("/{trip_id}/documents")
def add_trip_document(trip_id: str, category: str = Form(...), file: UploadFile = File(...),
                      user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """File one supporting document against the trip's route. Never required: the close has already saved."""
    _, trip = _trip_or_404(db, trip_id)
    profile = eee_taxi_trip_docs.profile_of(trip)
    if not profile:
        raise HTTPException(400, f"{trip.company_name}'s invoices carry no supporting documents.")
    if category not in eee_taxi_trip_docs.categories_for(profile):
        raise HTTPException(400, "That document does not apply to this client.")
    data = file.file.read(MAX_DOC_BYTES + 1)
    if len(data) > MAX_DOC_BYTES:
        raise HTTPException(413, "Each document must be 3 MB or smaller.")
    content_type, suffix = _document_kind(data)
    if content_type != "application/pdf":
        from app.services.eee_taxi_files import shrink_image
        data, content_type, suffix = shrink_image(data, content_type, suffix)
    name = (file.filename or "document").replace("\\", "/").split("/")[-1]
    name = "".join(ch for ch in name if ord(ch) >= 32).strip()[:200] or "document"
    if not name.lower().endswith(suffix):
        name += suffix
    try:
        entry = eee_taxi_trip_docs.entry_for(db, profile, trip.route_no, user.email, eee_taxi_trip_docs.trip_day(trip))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    added = eee_taxi_trip_docs.put_file(db, entry, category, data, name, content_type, user.email)
    db.commit()
    return {"added": added, "route_no": entry.route_no,
            "filed": eee_taxi_trip_docs.filed(db, profile, trip.route_no),
            "files": eee_taxi_trip_docs.files_filed(db, profile, trip.route_no)}


def _document_kind(data: bytes) -> tuple[str, str]:
    """A PDF or a picture, as the Documents tab checks it. Anything else is refused."""
    import io

    if data.startswith(b"%PDF-"):
        from pypdf import PdfReader
        try:
            if not PdfReader(io.BytesIO(data)).pages:
                raise ValueError("empty")
        except Exception as exc:
            raise HTTPException(400, "This PDF cannot be read.") from exc
        return DOC_TYPES[b"%PDF-"]
    from PIL import Image
    try:
        with Image.open(io.BytesIO(data)) as picture:
            kinds = {"PNG": ("image/png", ".png"), "JPEG": ("image/jpeg", ".jpg"), "WEBP": ("image/webp", ".webp")}
            found = kinds.get(picture.format)
            picture.verify()
            if found:
                return found
    except Exception:   # noqa: BLE001 - a picture Pillow cannot read (it raises SyntaxError on a broken PNG) is a 400, never a 500
        pass
    raise HTTPException(400, "Attach a PDF, PNG, JPG or WebP that opens.")


@router.post("/{trip_id}/gps-map")
def trip_gps_map(trip_id: str, force: bool = False, user: User = Depends(_eee_user),
                 db: Session = Depends(get_db, scope="function")):
    """Draw the map of the trip from the cab's tracker and file it as the GPS document.

    A request of its own, not part of the close: it asks Intellicar and fetches map tiles, and a slow
    or silent tracker must never fail a dispatcher's save (22 Dec 2026).
    """
    _, trip = _trip_or_404(db, trip_id)
    try:
        return eee_taxi_trip_docs.draw_map(db, trip, user.email, force=force)
    except eee_taxi_trip_docs.MapNotDrawn as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from exc
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc


class TripTimes(BaseModel):
    """The times as they stand on the form, which may not be saved yet: the map is previewed and the km
    asked for them, not for what the trip holds."""
    date: str = Field(default="", max_length=20)
    pickup_time: str = Field(default="", max_length=20)
    drop_time: str = Field(default="", max_length=20)
    trip_end_date: str = Field(default="", max_length=20)


def _with_times(trip: MisTrip, times: TripTimes) -> MisTrip:
    typed = {key: value.strip() for key, value in times.model_dump().items() if value.strip()}
    return trip.model_copy(update=typed) if typed else trip


@router.post("/{trip_id}/gps-map/preview")
def trip_gps_preview(trip_id: str, body: TripTimes, _: User = Depends(_eee_user),
                     db: Session = Depends(get_db, scope="function")):
    """The map drawn for the times as typed and sent back as a picture, filed nowhere (the user, 23 Dec 2026:
    "there should be preview as well before i save"). The form shows it and sends it back with the save."""
    _, trip = _trip_or_404(db, trip_id)
    try:
        picture, points = eee_taxi_trip_docs.preview_map(_with_times(trip, body))
    except eee_taxi_trip_docs.MapNotDrawn as exc:
        raise HTTPException(422, str(exc)) from exc
    return Response(picture, media_type="image/png", headers={"X-Map-Points": str(points), "Cache-Control": "no-store",
                                                              "X-Content-Type-Options": "nosniff"})


@router.post("/{trip_id}/gps-map/keep")
def trip_gps_keep(trip_id: str, file: UploadFile = File(...), user: User = Depends(_eee_user),
                  db: Session = Depends(get_db, scope="function")):
    """File the map the dispatcher previewed and accepted, as drawn, in place of any map there before."""
    _, trip = _trip_or_404(db, trip_id)
    data = file.file.read(MAX_DOC_BYTES + 1)
    if len(data) > MAX_DOC_BYTES or _document_kind(data) != ("image/png", ".png"):
        raise HTTPException(400, "That is not a map this page drew.")
    try:
        return eee_taxi_trip_docs.keep_map(db, trip, data, user.email)
    except eee_taxi_trip_docs.MapNotDrawn as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from exc
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc


@router.post("/{trip_id}/tracker-km")
def trip_tracker_km(trip_id: str, body: TripTimes, _: User = Depends(_eee_user),
                    db: Session = Depends(get_db, scope="function")):
    """What the cab's tracker says the trip ran, for the close form to offer (never written here: the typed
    figure is the sheet's, and the dispatcher may change what the tracker says)."""
    _, trip = _trip_or_404(db, trip_id)
    return eee_taxi_trip_docs.tracker_km(db, _with_times(trip, body))


@router.post("/pipeline")
def set_pipeline(body: PipelineChange, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """Show or stop showing trips in the Pipeline view; the trips themselves are not changed."""
    changed = 0
    rows = db.query(EeeTaxiMisTrip).filter(EeeTaxiMisTrip.id.in_(body.ids)).all()
    if not body.in_pipeline:
        _check_leaving_pipeline(rows)
    for row in rows:
        # A closed trip has been run, so it has no place among the bookings still to come.
        if body.in_pipeline and MisTrip(**row.data).status == "Closed":
            continue
        row.in_pipeline = body.in_pipeline
        changed += 1
    db.commit()
    return {"changed": changed}


@router.post("/copy")
def copy(body: TripCopy, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """Book the chosen trips again on another date, as open trips with the dispatch details only."""
    rows = db.query(EeeTaxiMisTrip).filter(EeeTaxiMisTrip.id.in_(body.ids)).all()
    rows.sort(key=lambda r: (r.data or {}).get("pickup_time", ""))
    added, skipped = 0, 0
    for row in rows:
        trip = copy_for_date(MisTrip(**row.data), body.date.isoformat())
        if find_duplicate(db, trip) or find_platform_day(db, trip):
            skipped += 1
            continue
        db.add(store_trip(EeeTaxiMisTrip(source="copy", created_by=user.email), trip, user.email))
        db.flush()
        added += 1
    db.commit()
    return {"added": added, "skipped_existing": skipped}


@router.post("/upload-mmt")
def upload_mmt(file: UploadFile = File(...), dispatcher_name: str = Form("", max_length=120),
               dry_run: bool = Form(False), user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """Add every trip in an MMT Trip Report; trips already in the MIS are left as they are.

    ``dry_run`` reads the file and reports what would happen, with the drivers and
    cabs that would need fixing, and adds nothing.
    """
    data = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "MMT file must be smaller than 5 MB.")
    try:
        trips, errors = parse_mmt_export(data, dispatcher_name.strip())
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    existing = {route for (route,) in db.query(EeeTaxiMisTrip.route_no)
                .filter(EeeTaxiMisTrip.company_name == "MMT", EeeTaxiMisTrip.route_no.isnot(None))}
    index = MasterIndex.build(db)
    added, skipped, repeated, in_file, fixes = [], 0, 0, set(), FixList(index)
    for trip in trips:
        trip = index.fill(trip)
        fixes.note(trip)   # the whole file is checked, so it can be corrected before anything is added
        if trip.route_no and trip.route_no in in_file:
            repeated += 1
            continue
        in_file.add(trip.route_no)
        if trip.route_no and trip.route_no in existing:
            skipped += 1
            continue
        db.add(store_trip(EeeTaxiMisTrip(source="mmt_upload", created_by=user.email), trip, user.email))
        added.append(trip.date)
    db.rollback() if dry_run else db.commit()
    return {"trips_in_file": len(trips), "added": len(added), "skipped_existing": skipped, "repeated_in_file": repeated,
            "errors": errors, "dry_run": dry_run, **fixes.report(),
            "first_date": min(added, default=None), "last_date": max(added, default=None)}


@router.post("/upload-mongodb")
def upload_mongodb(file: UploadFile = File(...), dispatcher_name: str = Form("", max_length=120),
                   dry_run: bool = Form(False), user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """Add the trips of a MongoDB raw data report, one per Trip ID.

    A trip already in the MIS is left alone, unless it is still open and the
    report now closes it (an evening trip uploaded before it ran). ``dry_run``
    reports what would happen, with the drivers and cabs that would need fixing,
    and changes nothing.
    """
    data = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "MongoDB file must be smaller than 5 MB.")
    try:
        trips, messages = parse_mongodb_report(data, dispatcher_name.strip(), get_mongodb_rates(db))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    # Only the trips named in the file are read back, not every MongoDB trip ever stored.
    existing = {row.route_no: row for row in db.query(EeeTaxiMisTrip)
                .filter(EeeTaxiMisTrip.company_name == MONGODB,
                        EeeTaxiMisTrip.route_no.in_([trip.route_no for trip in trips]))}
    index = MasterIndex.build(db)
    dates, added, updated, skipped, still_open, fixes = [], 0, 0, 0, 0, FixList(index)
    for trip in trips:
        trip = index.fill(trip)
        fixes.note(trip)   # the whole file is checked, so it can be corrected before anything is added
        row = existing.get(trip.route_no)
        if row is None:
            row = store_trip(EeeTaxiMisTrip(source="mongodb", created_by=user.email), trip, user.email)
            db.add(row)
            existing[trip.route_no] = row
            added += 1
        elif MisTrip(**row.data).status == "Open" and trip.status == "Closed":
            trip = index.fill(parse_trip(merge_file_values(row.data, trip)))
            store_trip(row, trip, user.email)
            updated += 1
        else:
            skipped += 1
            continue
        dates.append(trip.date)
        still_open += trip.status == "Open"
    db.rollback() if dry_run else db.commit()
    return {"trips_in_file": len(trips), "added": added, "updated": updated, "skipped_existing": skipped,
            "repeated_in_file": 0, "still_open": still_open,
            "errors": messages, "dry_run": dry_run, **fixes.report(),
            "first_date": min(dates, default=None), "last_date": max(dates, default=None)}


def _uber_day(filename: str) -> date:
    """The day an Uber file is for: the first date of its name (the user, 10 Dec 2026).

    Uber's day runs into the small hours of the next one, so '20261209-20261210-driver_performance-...' is the trips
    of 9 Dec (those up to 4 am on the 10th included). A name that spans more than that holds several days added
    together and is refused.
    """
    named = uber_range(filename)
    if named is None:
        raise HTTPException(400, "This file's name has no dates, so the day of its trips is not known. Upload the file "
                                 "as Uber named it, for example 20261209-20261210-driver_performance-....csv.")
    first, last = named
    if (last - first).days > 1:
        raise HTTPException(400, f"This file's name says {first:%d %b %Y} to {last:%d %b %Y}: it holds the trips of several "
                                 f"days added together. Download one day from Uber's portal, for example "
                                 f"{first:%Y%m%d}-{first + timedelta(days=1):%Y%m%d}, and upload that file.")
    if first >= ist_today():
        raise HTTPException(400, f"{first:%d %b %Y} is not over yet. Uber's file is complete only once the day has ended.")
    return first


@router.post("/upload-uber")
def upload_uber(file: UploadFile = File(...), day: str = Form(""), dry_run: bool = Form(False),
                user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """Puts one day of Uber's driver performance file in the MIS: one row a driver, with Uber as the client.

    The file has no dates inside: the day is the first date of its name (``_uber_day``; ``day`` is no longer
    asked and is ignored). A file whose rows repeat those of the two days before is refused as the same file
    uploaded again, or whose figures a trip cannot hold, is listed with its reason and left out; the rest go in
    (``row_problems``). The same day again updates the rows already there and removes nothing.
    ``dry_run`` reads the file and reports what would happen.
    """
    name = file.filename or ""
    if not name.lower().endswith((".csv", ".xlsx")):
        raise HTTPException(400, "Upload Uber's driver performance file (.csv or .xlsx).")
    content = file.file.read(MAX_UBER_BYTES + 1)
    if len(content) > MAX_UBER_BYTES:
        raise HTTPException(413, "That file is larger than 2 MB.")
    the_day = _uber_day(name)
    try:
        found = read_uber_file(content, name, the_day)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:   # a file that is not really a .csv or .xlsx
        raise HTTPException(400, "That file could not be read.") from exc
    if not found:
        raise HTTPException(400, "No driver in this file was online.")
    sync_if_stale(db)
    masters = Masters.build(db)
    # A row the MIS cannot take is listed with its reason and left out; the rest go in. The person sees the
    # whole picture at the check step and decides (the user, 19 Dec 2026: "show user that this is the issue
    # and let him accept or cancel. he can accept and upload all rows except the one with error or cancel and
    # fix the row which has issue and reupload").
    problems = row_problems(db, found, masters)
    report = save_days(db, found, masters, user.email, "uber_upload", skip=set(problems))
    db.rollback() if dry_run else db.commit()
    return {**report, "dry_run": dry_run, "day": the_day.isoformat(),
            "rejected": [{"driver": row_driver(found[at], masters), "reason": reason} for at, reason in sorted(problems.items())]}
