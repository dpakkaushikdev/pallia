"""MIS pages, counts and totals worked out in the database.

The page shows 50 trips at a time, so only those rows are read in full; the
counts on the tabs, the dashboard cards and the summary table are sums the
database does. Trip values are text inside the JSON ``data`` column. A duty is
Closed when Trip Fare, Drop Time and Total kms are all filled, the same rule
as ``MisTrip.status``.

An Uber or Rapido row is a driver's whole day there: it is closed once its Trip
Fare is in, names no cab, and stands for as many trips as its No of Trips says.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import Integer, Numeric, String, and_, case, cast, extract, false, func, literal, not_, or_, true, tuple_
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from app.models import EeeTaxiMisTrip as Trip
from app.services.eee_taxi_contracts import contract_totals
from app.services.eee_taxi_cost_centres import normalize_vehicle_no
from app.services.eee_taxi_mis import (
    CLOSING_KEYS, CLOSING_RULES_FROM, COLUMN_LABELS, DEAD_RUN_CLIENT, END_DATE_KEY, HOURS_KEY, PLATFORM_CLOSING_KEYS, Crew,
    MasterIndex, id_key,
)
from app.services.eee_taxi_mis_zones import NOT_INCOME, PLATFORMS
from app.utils.clock import utcnow

VIEWS = ("all", "open", "closed", "fix", "pipeline", "docs")
GROUP_KEYS = ("company_name", "date", "dispatcher_name", "driver_name", "cab_no", "pickup_zone")
SEARCH_KEYS = ("guest_name", "driver_name", "driver_id", "cab_no", "route_no", "pickup_address", "drop_location",
               "dispatcher_name", "pickup_zone", "drop_zone", "company_other")
# What decides a driver problem and a cab problem; "hired" is in both because a hired cab or driver is never one.
DRIVER_KEYS = ("driver_id", "driver_name", "driver_contact", "hired", "still_open", "awaiting")
CAB_KEYS = ("cab_no", "hired", "platform", "awaiting")
MAX_GROUPS = 500
# Excel-like column filters (the user, 10 Dec 2026): every MIS column, and four the page works out.
BLANK = "(Blank)"
MAX_VALUES = 2000
WORKED_OUT = ("status", "fare", "department", "check")
NUMBER_KEYS = frozenset({"start_odometer", "end_odometer", "total_kms", "dead_run_kms", "extra_km_charges",
                         "extra_time_charges", "night_charge", "trip_fare", "gst", "mcd", "parking", "toll",
                         "total_trip_fare", "driver_hours", "cash_to_receive", "mmt_base_cost", "mmt_prepaid_amount",
                         "no_of_trips", "fare"})
FILTER_KEYS = frozenset({*COLUMN_LABELS, *WORKED_OUT})
IST_OFFSET = timedelta(minutes=330)


@dataclass(frozen=True)
class TripFilter:
    """What the page has chosen: dates, client, search text and tab."""
    date_from: date | None = None
    date_to: date | None = None
    company: str = ""
    q: str = ""
    view: str = "all"
    pipeline_from: date | None = None   # the Pipeline tab lists pick-ups from this day on (today when not given)
    columns: tuple[tuple[str, tuple[str, ...]], ...] = ()   # column filters: the values left ticked in each
    sort: str = ""   # a column to sort by, else the usual order
    sort_dir: int = 1
    driver: str = ""   # one driver's trips alone, by his Truein ID: a link from his card opened the page
    cab: str = ""      # one cab's


def ist_today() -> date:
    return (utcnow() + IST_OFFSET).date()


def field(key: str) -> ColumnElement:
    """One MIS column as text ('' when empty)."""
    return func.coalesce(Trip.data[key].as_string(), "")


def _crew_column(key: str) -> ColumnElement:
    """A ``Crew`` field as the database sees it; ``still_open`` and ``platform`` are worked out, the rest are MIS columns."""
    if key == "still_open":
        return case((_closed(), ""), else_="Yes")
    if key == "awaiting":
        return case((Trip.in_pipeline.is_(True), "Yes"), else_="")
    return case((_is_platform(), "Yes"), else_="") if key == "platform" else field(key)


def _is_platform() -> ColumnElement:
    return Trip.company_name.in_(PLATFORMS)


def is_income() -> ColumnElement:
    """The trips that are business done: all but the runs credited to a driver for going to the workshop."""
    return Trip.company_name.notin_(NOT_INCOME)


def _amount(key: str) -> ColumnElement:
    return func.coalesce(func.sum(cast(func.nullif(field(key), ""), Numeric(16, 2))), 0)


# Trip Duration as the app writes it, "HH:MM", under a week: a longer one is a mistyped end date, and what an old sheet
# left there ("#VALUE!", a date, a time with AM) is no duration.
RUN_DURATION = r"^([0-9]{1,2}|1[0-5][0-9]|16[0-7]):[0-5][0-9]$"


def _run_duration(db: Session, conditions: list[ColumnElement]) -> tuple[int, int]:
    """Pick-up to drop of these trips added up in minutes, and how many of them have one (an open trip has none, nor an
    Uber or Rapido day). The same durations are counted together first, so a trip's JSON is read once: worked out trip
    by trip it was read five times, which added 3.5 s to a year on live where this adds 0.4 (0.03 to a month)."""
    each = (db.query(field("trip_duration").label("spent"), func.count(Trip.id).label("trips"))
            .filter(*conditions).group_by("spent").subquery())
    size = func.length(each.c.spent)
    minutes = cast(func.substr(each.c.spent, 1, size - 3), Integer) * 60 + cast(func.substr(each.c.spent, size - 1, 2), Integer)
    real = each.c.spent.regexp_match(RUN_DURATION)
    total, trips = db.query(func.sum(case((real, minutes * each.c.trips))), func.sum(case((real, each.c.trips)))).one()
    return int(total or 0), int(trips or 0)


def _filled(keys: tuple[str, ...]) -> ColumnElement:
    return and_(*(field(key) != "" for key in keys))


def _closed() -> ColumnElement:
    # From CLOSING_RULES_FROM on a trip also needs its Trip End Date, and a Decathlon duty its Dead Run Kms
    # (``MisTrip.closing_keys`` says the same).
    before_rules = Trip.trip_date < date.fromisoformat(CLOSING_RULES_FROM)
    newer_done = and_(field(END_DATE_KEY) != "", field(HOURS_KEY) != "",
                      or_(Trip.company_name != DEAD_RUN_CLIENT, field("dead_run_kms") != ""))
    platform_done = and_(_is_platform(), _filled(PLATFORM_CLOSING_KEYS), or_(before_rules, field(HOURS_KEY) != ""))
    return or_(and_(~_is_platform(), _filled(CLOSING_KEYS), or_(before_rules, newer_done)), platform_done)


def _rides() -> ColumnElement:
    """No of Trips as a number; NULL where the row has none."""
    return cast(func.nullif(field("no_of_trips"), ""), Numeric(16, 2))


def _trip_count() -> ColumnElement:
    """Trips: one a corporate row, and the rides an Uber or Rapido row stands for."""
    return func.coalesce(func.sum(case((_is_platform(), func.coalesce(_rides(), 0)), else_=1)), 0)


def _closed_count() -> ColumnElement:
    return func.coalesce(func.sum(case((_closed(), 1), else_=0)), 0)


# What stands between the letters and the digits of a Driver ID in the trips ("EEED/VK-0044", "EEED VK (0044)").
ID_MARKS = "/- ._()#"


def driver_is(truein_id: str) -> ColumnElement:
    """The trips of one driver, however his ID was typed: ``id_key``, as the database works it out."""
    key, typed = id_key(truein_id), func.upper(field("driver_id"))
    for mark in ID_MARKS:
        typed = func.replace(typed, mark, "")
    return typed == key if key else false()


def cab_is(plate: str) -> ColumnElement:
    """The trips of one cab. A trip's Cab No is kept without spaces, in capitals (``MisTrip``)."""
    wanted = normalize_vehicle_no(plate)
    return field("cab_no") == wanted if wanted else false()


def _scope(date_from: date | None, date_to: date | None, company: str, q: str, driver: str = "", cab: str = "") -> list[ColumnElement]:
    conditions = []
    if driver:
        conditions.append(driver_is(driver))
    if cab:
        conditions.append(cab_is(cab))
    if date_from:
        conditions.append(Trip.trip_date >= date_from)
    if date_to:
        conditions.append(Trip.trip_date <= date_to)
    if company:
        conditions.append(Trip.company_name == company)
    query = q.strip().lower()
    if query:
        haystack = Trip.company_name
        for key in SEARCH_KEYS:
            haystack = haystack + " " + field(key)
        conditions.append(func.lower(haystack).contains(query, autoescape=True))
    return conditions


def _pipeline_scope(chosen: TripFilter) -> list[ColumnElement]:
    """Bookings still to be picked up, whatever dates the page is showing."""
    return [*_scope(chosen.pipeline_from or ist_today(), None, chosen.company, chosen.q, chosen.driver, chosen.cab), Trip.in_pipeline.is_(True)]


def _totals(db: Session, conditions: list[ColumnElement]) -> dict:
    """The counts and sums; ``km_trips`` and ``run_trips`` are the trips that have kms and a duration, to average over."""
    trips, closed, kms, km_trips, fare, total = db.query(
        func.count(Trip.id), _closed_count(), _amount("total_kms"), func.count(func.nullif(field("total_kms"), "")),
        _amount("trip_fare"), _amount("total_trip_fare")).filter(*conditions).one()
    minutes, run_trips = _run_duration(db, conditions)
    return {"trips": trips, "closed": int(closed), "open": trips - int(closed), "total_kms": float(kms),
            "km_trips": km_trips, "run_minutes": minutes, "run_trips": run_trips,
            "trip_fare": float(fare), "total_trip_fare": float(total)}


# The driver's department in Truein that keeps a trip's fare from being the company's own revenue (the user,
# 17 Dec 2026: "the part timers and daily rental revenue wont be part of our direct revenue so better show breakup").
FARE_SPLITS = (("rental", "daily rental"), ("part_time", "part time"))


def _fare_split(db: Session, conditions: list[ColumnElement], columns: "Columns") -> dict:
    """Of the Fare and Revenue totals, the part driven by Daily Rental drivers and by Part Time drivers (their
    department in the driver master, by Driver ID): ``rental_fare``, ``rental_total``, ``rental_trips`` and the
    same for ``part_time``; and ``maintenance``, the runs to the workshop, whoever drove them, which are no income."""
    department = func.lower(columns.expr("department"))
    parts = [(name, and_(is_income(), department.contains(word))) for name, word in FARE_SPLITS] + [("maintenance", not_(is_income()))]
    sums = []
    for _, hit in parts:
        for key in ("trip_fare", "total_trip_fare"):
            sums.append(func.coalesce(func.sum(case((hit, cast(func.nullif(field(key), ""), Numeric(16, 2))), else_=0)), 0))
        sums.append(func.coalesce(func.sum(case((hit, 1), else_=0)), 0))
    values = db.query(*sums).filter(*conditions).one()
    found = {}
    for n, (name, _) in enumerate(parts):
        fare, total, trips = values[n * 3:n * 3 + 3]
        found.update({f"{name}_fare": float(fare), f"{name}_total": float(total), f"{name}_trips": int(trips)})
    return found


def _crew_check(db: Session, conditions: list[ColumnElement], index: MasterIndex) -> tuple[int, ColumnElement]:
    """How many trips have a driver or cab the masters do not know, and the filter that picks them.

    The masters are matched in Python (Truein ID, then phone, then name), so the
    distinct driver and cab values are read, not the trips themselves.
    """
    columns = [_crew_column(key).label(key) for key in Crew._fields]
    rows = db.query(*columns, func.count(Trip.id)).filter(*conditions).group_by(*Crew._fields)
    flagged, bad_drivers, bad_cabs = 0, set(), set()
    for *values, count in rows:
        crew = Crew(*values)
        driver_bad, cab_bad = index.crew_issues(crew, awaiting_crew=bool(crew.awaiting))
        if driver_bad:
            bad_drivers.add(tuple(getattr(crew, key) for key in DRIVER_KEYS))
        if cab_bad:
            bad_cabs.add(tuple(getattr(crew, key) for key in CAB_KEYS))
        flagged += count if driver_bad or cab_bad else 0
    by_driver = tuple_(*(_crew_column(key) for key in DRIVER_KEYS)).in_(bad_drivers) if bad_drivers else false()
    by_cab = tuple_(*(_crew_column(key) for key in CAB_KEYS)).in_(bad_cabs) if bad_cabs else false()
    return flagged, or_(by_driver, by_cab)


class Columns:
    """Each filterable column as a text expression the database can group, filter and sort by.

    Department comes from the driver master by Driver ID and Check from the
    masters too, so those two are worked out once per request as a CASE.
    """

    def __init__(self, db: Session, index: MasterIndex, base: list[ColumnElement]):
        self.db, self.index, self.base = db, index, base
        self._made: dict[str, ColumnElement] = {}

    def expr(self, key: str) -> ColumnElement:
        if key not in self._made:
            self._made[key] = self._make(key)
        return self._made[key]

    def _make(self, key: str) -> ColumnElement:
        if key == "date":
            return cast(Trip.trip_date, String)
        if key == "company_name":
            return func.coalesce(Trip.company_name, "")
        if key == "status":
            return case((_closed(), "Closed"), else_="Open")
        if key == "fare":   # what the list shows: Total Trip Fare, else Trip Fare
            return case((field("total_trip_fare") != "", field("total_trip_fare")), else_=field("trip_fare"))
        if key == "department":
            return self._department()
        if key == "check":
            _count, fix = _crew_check(self.db, self.base, self.index)
            return case((field("hired") != "", "Hired"), (fix, "Needs fixing"), else_="OK")
        return field(key)

    def _department(self) -> ColumnElement:
        ids = [value for (value,) in self.db.query(field("driver_id")).filter(field("driver_id") != "").distinct()]
        known = {}
        for raw in ids:
            driver = self.index.by_truein.get(id_key(raw))
            if driver and driver.department:
                known[raw] = driver.department.strip()
        return case(known, value=field("driver_id"), else_="") if known else literal("")

    def conditions(self, chosen: TripFilter, skip: str = "") -> list[ColumnElement]:
        found = []
        for key, values in chosen.columns:
            if key == skip:
                continue
            wanted = ["" if value == BLANK else value for value in values]
            found.append(self.expr(key).in_(wanted) if wanted else false())
        return found

    def order(self, chosen: TripFilter) -> list:
        expr = self.expr(chosen.sort)
        value = cast(func.nullif(expr, ""), Numeric(16, 2)) if chosen.sort in NUMBER_KEYS else func.lower(expr)
        # A blank stays at the bottom whichever way the column is sorted.
        return [case((expr == "", 1), else_=0), value.desc() if chosen.sort_dir < 0 else value]


def _with_columns(db: Session, index: MasterIndex, chosen: TripFilter, skip: str = ""):
    """The dates' trips and the pipeline's, each narrowed by the column filters; and the columns used."""
    ranged = _scope(chosen.date_from, chosen.date_to, chosen.company, chosen.q, chosen.driver, chosen.cab)
    piped = _pipeline_scope(chosen)
    columns = Columns(db, index, [or_(and_(true(), *ranged), and_(true(), *piped))])
    extra = columns.conditions(chosen, skip)
    return [*ranged, *extra], [*piped, *extra], columns


def _docs_to_file(db: Session, ranged: list[ColumnElement]) -> ColumnElement:
    """The closed EY and PWC trips in the dates whose invoice documents are not all filed (the Docs to file tab)."""
    from app.services import eee_taxi_trip_docs
    ids = eee_taxi_trip_docs.to_file(eee_taxi_trip_docs.scan(db, [*ranged, _closed()]))
    return Trip.id.in_(sorted(ids)) if ids else false()


def _view_conditions(db: Session, index: MasterIndex, chosen: TripFilter, skip: str = "") -> list[ColumnElement]:
    ranged, piped, _columns = _with_columns(db, index, chosen, skip)
    if chosen.view == "pipeline":
        return piped
    if chosen.view == "open":
        return [*ranged, not_(_closed())]
    if chosen.view == "closed":
        return [*ranged, _closed()]
    if chosen.view == "fix":
        return [*ranged, _crew_check(db, ranged, index)[1]]
    if chosen.view == "docs":
        return [*ranged, _docs_to_file(db, ranged)]
    return ranged


def list_page(db: Session, index: MasterIndex, chosen: TripFilter, page: int, size: int) -> tuple[list[Trip], dict]:
    """One page of the chosen tab, and the counts and totals of the dates on screen (after the column filters)."""
    ranged, piped, columns = _with_columns(db, index, chosen)
    summary = {**_totals(db, ranged), **_fare_split(db, ranged, columns)}
    need_fixing, fix_filter = _crew_check(db, ranged, index)
    docs_filter = _docs_to_file(db, ranged)
    summary.update(need_fixing=need_fixing, pipeline=db.query(func.count(Trip.id)).filter(*piped).scalar(),
                   docs_missing=db.query(func.count(Trip.id)).filter(*ranged, docs_filter).scalar())
    conditions = {"open": [*ranged, not_(_closed())], "closed": [*ranged, _closed()],
                  "fix": [*ranged, fix_filter], "pipeline": piped, "docs": [*ranged, docs_filter]}.get(chosen.view, ranged)
    # The pipeline reads soonest first; every other tab reads latest first.
    order = ((Trip.trip_date, field("pickup_time")) if chosen.view == "pipeline"
             else (Trip.trip_date.desc(), field("pickup_time").desc()))
    if chosen.sort:
        order = (*columns.order(chosen), *order)
    rows = (db.query(Trip).filter(*conditions).order_by(*order, Trip.created_at.desc(), Trip.id)
            .offset((page - 1) * size).limit(size).all())
    return rows, summary


def column_values(db: Session, index: MasterIndex, chosen: TripFilter, key: str) -> dict:
    """The values a column has in the chosen tab, with how many trips have each, as Excel's filter lists them.

    The column's own filter is left out, so values ticked off can be ticked again.
    """
    conditions = _view_conditions(db, index, chosen, skip=key)
    expr = Columns(db, index, conditions).expr(key)
    rows = db.query(expr.label("value"), func.count(Trip.id)).filter(*conditions).group_by("value").all()
    values = [{"value": value or BLANK, "count": count} for value, count in rows]

    def sort_key(item: dict):
        value = item["value"]
        if value == BLANK:
            return (2, 0, "")
        if key in NUMBER_KEYS:
            try:
                return (0, float(value), "")
            except ValueError:
                return (1, 0, value.lower())
        return (0, 0, value.lower())

    values.sort(key=sort_key)
    if key == "date":   # newest first, as a register is read
        values = [v for v in values if v["value"] != BLANK][::-1] + [v for v in values if v["value"] == BLANK]
    return {"values": values[:MAX_VALUES], "more": len(values) > MAX_VALUES}


def view_total(summary: dict, view: str) -> int:
    return {"open": summary["open"], "closed": summary["closed"], "fix": summary["need_fixing"],
            "pipeline": summary["pipeline"], "docs": summary.get("docs_missing", 0)}.get(view, summary["trips"])


def grouped(db: Session, index: MasterIndex, chosen: TripFilter, group: str) -> list[dict]:
    """The trips of the chosen tab added up by client, date, dispatcher, driver, cab or zone."""
    name = {"company_name": Trip.company_name, "date": Trip.trip_date}.get(group)
    name = field(group) if name is None else name
    trips = _trip_count()
    query = (db.query(name.label("group_name"), trips, func.count(Trip.id), _closed_count(), _amount("total_kms"),
                      _amount("total_trip_fare"))
             .filter(*_view_conditions(db, index, chosen)).group_by("group_name"))
    # Dates read oldest first; when there are more days than fit, the oldest are the ones left out.
    query = query.order_by(name.desc()) if group == "date" else query.order_by(trips.desc(), "group_name")
    rows = [{"name": value.isoformat() if isinstance(value, date) else value, "trips": int(count),
             "open": entries - int(closed), "total_kms": float(kms), "total_trip_fare": float(fare)}
            for value, count, entries, closed, kms, fare in query.limit(MAX_GROUPS)]
    return rows[::-1] if group == "date" else rows


def dashboard(db: Session, year: int | None, month: int | None) -> dict:
    """Totals of one month, one year, one month across the years, or everything.

    Bookings still in the pipeline are open trips and are counted; ``pipeline`` says how many. The trips, kms
    and fare are the corporate trips'; Uber and Rapido have their own totals under ``uber`` and ``rapido``, and
    the fixed monthly contracts (Tata Play ETS), which are no trips at all, theirs under ``contracts``.
    """
    period = _period(Trip.trip_date, year, month)
    conditions = [*period, not_(_is_platform()), is_income()]
    first, last = db.query(func.min(Trip.trip_date), func.max(Trip.trip_date)).one()
    years = list(range(last.year, first.year - 1, -1)) if first else []
    in_pipeline = db.query(func.count(Trip.id)).filter(*conditions, Trip.in_pipeline.is_(True)).scalar()
    return {**_totals(db, conditions), "pipeline": in_pipeline, "years": years,
            **_platform_totals(db, period), "contracts": contract_totals(year, month, ist_today())}


def _period(column: ColumnElement, year: int | None, month: int | None) -> list[ColumnElement]:
    """The conditions that keep a date column inside the year and month chosen."""
    if year and month:
        return [column >= date(year, month, 1), column < date(year + month // 12, month % 12 + 1, 1)]
    if year:
        return [column >= date(year, 1, 1), column < date(year + 1, 1, 1)]
    return [extract("month", column) == month] if month else []


def _platform_totals(db: Session, conditions: list[ColumnElement]) -> dict[str, dict]:
    """What the drivers earned on Uber and on Rapido, and the trips they did there: the MIS rows of the two.

    ``entries`` is the driver-days; ``no_trip_count`` how many of them have no No of Trips, so the page can say
    the count is short.
    """
    rows = db.query(Trip.company_name, _amount("trip_fare"), func.coalesce(func.sum(_rides()), 0), func.count(Trip.id),
                    func.count(_rides())).filter(*conditions, _is_platform()).group_by(Trip.company_name).all()
    found = {name: {"earnings": float(earnings), "trips": int(trips), "entries": entries, "no_trip_count": entries - counted}
             for name, earnings, trips, entries, counted in rows}
    nothing = {"earnings": 0.0, "trips": 0, "entries": 0, "no_trip_count": 0}
    return {name.lower(): found.get(name, nothing) for name in PLATFORMS}


def trips_with(db: Session, date_from: date, date_to: date, driver: str = "", cab: str = "") -> dict:
    """What the MIS shows of one driver or one cab in these dates, for the card that opens it (eee_taxi_about): its Trips
    and its Total, which leaves the runs to the workshop out and names them apart."""
    here = _scope(date_from, date_to, "", "", driver, cab)
    trips, closed, fare = db.query(func.count(Trip.id), _closed_count(), _amount("trip_fare")).filter(*here).one()
    runs, run_fare = db.query(func.count(Trip.id), _amount("trip_fare")).filter(*here, not_(is_income())).one()
    return {"n": trips, "open": trips - int(closed), "fare": round(float(fare - run_fare)), "runs": runs, "run_fare": round(float(run_fare))}


def fare_by_driver(db: Session, date_from: date, date_to: date) -> dict[str, dict]:
    """Each driver's Trip Fare and trip count for trips dated in the range, by ``id_key`` of the Driver ID.

    Hired cabs are left out: their Driver ID cell is not one of our drivers. A driver's Uber and Rapido days are
    in the MIS too, so they are part of the fare (the user, 3 Dec 2026: revenue is Corp + Uber + Rapido) and of
    the trips, by their No of Trips. Used by the HR salary sheet.
    """
    # Grouped by the column's label: Postgres does not see two spellings of the same JSON lookup as one column.
    rows = db.query(field("driver_id").label("typed_id"), _amount("trip_fare"), _trip_count()).filter(
        Trip.trip_date >= date_from, Trip.trip_date <= date_to, func.lower(field("hired")) != "yes",
    ).group_by("typed_id").all()
    totals: dict[str, dict] = {}
    for typed, fare, trips in rows:
        key = id_key(typed)
        if not key:
            continue
        found = totals.setdefault(key, {"fare": 0.0, "trips": 0})   # the same ID typed two ways is one driver
        found["fare"] += float(fare or 0)
        found["trips"] += int(trips or 0)
    return totals


def trips_of_driver(db: Session, key: str, day: date) -> list[dict]:
    """One driver's duties of a day, for his own home (eee_taxi_driver_portal): the pick-up time, the client,
    the guest, where from and to, the cab, and whether the duty is closed. By ``id_key`` of the Driver ID, so
    any spelling of it finds him; a day is a couple of hundred trips, so they are read once and his picked out."""
    from app.services.eee_taxi_mis import id_key   # the MIS imports this module's helpers
    rows = db.query(Trip.company_name, Trip.in_pipeline, _closed().label("closed"), field("driver_id"), field("pickup_time"),
                    field("guest_name"), field("pickup_zone"), field("drop_zone"), field("pickup_address"), field("drop_location"),
                    field("cab_no"), field("trip_fare"), field("drop_time")).filter(Trip.trip_date == day)
    mine = []
    for company, pipeline, closed, driver_id, pickup, guest, from_zone, to_zone, from_addr, to_addr, cab, fare, drop in rows:
        if id_key(driver_id) != key:
            continue
        mine.append({"company": company or "", "pickup_time": pickup, "drop_time": drop, "guest": guest,
                     "from": from_zone or from_addr, "to": to_zone or to_addr, "cab": cab,
                     "closed": bool(closed), "in_pipeline": bool(pipeline), "platform": company in PLATFORMS,
                     "fare": fare})
    mine.sort(key=lambda one: (one["pickup_time"] or "99:99", one["company"]))
    return mine
