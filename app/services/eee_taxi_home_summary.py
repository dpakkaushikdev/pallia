"""UI-6 and the Control room, 19 Dec 2026: every figure the home screen shows, in one read a sign-in.

One small dict keyed by the group ids of ``SHELL_GROUPS`` (``app/static/shell.js``), so the browser looks a
figure up without knowing where it came from. Everything here is **rights-filtered**: a module the user may
not see runs no query at all, which is both the rule and the reason this stays cheap — a dispatcher with
four pages costs two or three aggregates, an admin nine.

Rules this file keeps to:

* **Scalars only.** Every figure is a ``count`` or a ``sum`` the database does; nothing loads rows to add up
  in Python. The two master counts go through ``json_array_length`` and never ``db.get``, which would pull a
  90-cab or 336-driver JSON blob across the wire to learn its length. Every byte off Supabase is egress.
* **Nothing here writes**, and no figure fails the home: a block that raises is left out and logged
  (``_safe``), so a broken aggregate costs its own card and never the screen.
* **A Maintenance run is no income** (the user, 24 Dec 2026): it is out of the business's figures (revenue, trips, the
  chart, the clients, the hours, the cabs that ran) and stays in the drivers' own (the podium, earnings an hour), as
  it does in their salary.
* The response is a few hundred bytes. Keep it that way: it is read once a sign-in and cached in the browser
  (``_shell.sum``); it is not a page of its own, and a figure that needs a filter belongs on its page.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Callable

from loguru import logger
from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.models import EeeTaxiBranchExpense as Expense
from app.models import EeeTaxiCashRequest as CashRequest
from app.models import EeeTaxiChallan as Challan
from app.models import EeeTaxiDriverEntry as Entry
from app.models import (EeeTaxiAssetDoc, EeeTaxiAssetItem, EeeTaxiAssetLine, EeeTaxiCashCollection,
                        EeeTaxiGateEntry, EeeTaxiInvoice, EeeTaxiJobCard, EeeTaxiMaintRequest, EeeTaxiVehicleDay,
                        EeeTaxiVehicleState)
from app.models import EeeTaxiMisTrip as Trip
from app.models import EeeTaxiDriverDoc as DriverDoc
from app.models import EeeTaxiSalaryMonth as SalaryMonth
from app.services import eee_taxi_expenses as expenses
from app.services import eee_taxi_khata as khata
from app.services.eee_taxi_driver_sync import attendance_today
from app.services.eee_taxi_drivers import DRIVERS, get_driver_rows
from app.services.eee_taxi_hiring import REQUIRED
from app.services.eee_taxi_mis import id_key
from app.services.eee_taxi_vehicles import VEHICLES, date_of, get_vehicle_rows
from app.services.eee_taxi_driver_entries import CASH, DEBIT
from app.services.eee_taxi_mis_query import (_amount, _closed, _closed_count, _is_platform, _trip_count,
                                             field as trip_field, is_income, ist_today)
from app.services.eee_taxi_day_report import EPH_FAIR, EPH_GOOD
from app.services.eee_taxi_mis_zones import PLATFORMS
from app.services.eee_taxi_salary_months import SUBMITTED
from app.utils.clock import utcnow

# An invoice not finished with: the Invoices page's own work queue.
WAITING = ("pending", "generating", "awaiting_signature")
OUT = "out"


def _sees(rights: dict[str, str], page: str) -> bool:
    return "s" in (rights.get(page) or "")


def _safe(name: str, read: Callable, default=None):
    """One figure. A figure that cannot be read is left out and logged: the home draws without it."""
    try:
        return read()
    except Exception as error:      # noqa: BLE001 - one broken aggregate must not cost the home screen
        logger.warning(f"home summary: {name} could not be read ({error})")
        return default


def _ops(db: Session, rights: dict[str, str]) -> dict:
    out: dict = {}
    if _sees(rights, "ops.in_out"):
        out["out_now"] = _safe("cabs out", lambda: db.query(func.count(EeeTaxiGateEntry.id))
                               .filter(EeeTaxiGateEntry.status == OUT).scalar() or 0)
    if _sees(rights, "ops.cash_pending"):
        # What the Cash Pending page calls "Cash pending now": open and recoverable together, debits less
        # credits. An entry a submitted salary has dealt with carries ``settled_in``; cash entries began in
        # December 2026, so none of them is settled merely by predating the web app (see ``status_of``).
        signed = func.sum(case((Entry.amount_type == DEBIT, Entry.amount), else_=-Entry.amount))
        out["cash_pending"] = _safe("cash pending", lambda: int(db.query(func.coalesce(signed, 0))
                                    .filter(Entry.section == CASH, Entry.settled_in.is_(None), Entry.recovered_in.is_(None)).scalar() or 0))
        out["cash_drivers"] = _safe("drivers owing cash", lambda: db.query(
            func.count(func.distinct(Entry.driver_id)))
            .filter(Entry.section == CASH, Entry.settled_in.is_(None), Entry.recovered_in.is_(None)).scalar() or 0)
    # Each page of the module carries its own figure on its card (the user, 21 Dec 2026), so each is read
    # only for a user who may see that page and each is _safe on its own.
    if _sees(rights, "ops.debit_credit"):
        month = ist_today().replace(day=1)

        def debits() -> dict:
            # The Driver Debit Credit page's own section (maintenance and kit have pages of their own).
            n, amount = (db.query(func.count(Entry.id), func.coalesce(func.sum(Entry.amount), 0))
                         .filter(Entry.amount_type == DEBIT, Entry.entry_at >= month,
                                 func.coalesce(Entry.section, "") == "").one())
            # The same debits, still to be taken: not the credits, nor the entries of Maintenance Debit and Uniform & Kit.
            waiting = (db.query(func.count(Entry.id))
                       .filter(Entry.amount_type == DEBIT, func.coalesce(Entry.section, "") == "", Entry.settled_in.is_(None),
                               Entry.settled_as.is_(None), Entry.entry_at >= month).scalar() or 0)
            return {"debits_month": int(amount or 0), "debit_entries": n, "debits_waiting": waiting}
        out.update(_safe("debits this month", debits, {}))
    if _sees(rights, "ops.uniform_kit"):
        def kit() -> dict:
            # Stock is the opening count plus the bills less the issues, history left out, as the page counts it.
            sign = case((EeeTaxiAssetDoc.kind == "issue", -1), else_=1)
            rows = (db.query(EeeTaxiAssetLine.item_id,
                             func.sum(sign * EeeTaxiAssetLine.quantity),
                             func.sum(sign * EeeTaxiAssetLine.amount))
                    .join(EeeTaxiAssetDoc, EeeTaxiAssetDoc.id == EeeTaxiAssetLine.doc_id)
                    .filter(EeeTaxiAssetDoc.history.is_(False)).group_by(EeeTaxiAssetLine.item_id).all())
            held = {item_id: (int(quantity or 0), float(value or 0)) for item_id, quantity, value in rows}
            low = 0
            for item in db.query(EeeTaxiAssetItem).filter(EeeTaxiAssetItem.active.is_(True)):
                if item.low_stock and held.get(item.id, (0, 0))[0] <= item.low_stock:
                    low += 1
            return {"kit_value": int(sum(value for _, value in held.values())), "kit_low": low}
        out.update(_safe("kit in stock", kit, {}))
    if _sees(rights, "ops.cash_collection"):
        def collected() -> dict:
            day = ist_today()
            paid = sum((getattr(EeeTaxiCashCollection, f"{client}_{kind}")
                        for client in ("uber", "mmt", "rapido", "rental") for kind in ("cash", "online")),
                       EeeTaxiCashCollection.parking_toll + EeeTaxiCashCollection.misc_expense)
            n, amount = (db.query(func.count(EeeTaxiCashCollection.id), func.coalesce(func.sum(paid), 0))
                         .filter(func.date(EeeTaxiCashCollection.collected_at) == day).one())
            return {"collected_today": int(amount or 0), "collections_today": n}
        out.update(_safe("collected today", collected, {}))
    if _sees(rights, "ops.fleet"):
        def fleet() -> dict:
            # On the road is the Fleet page's own rule: the ignition on, and the tracker heard from today.
            fresh = utcnow() - timedelta(hours=6)
            on_road = (db.query(func.count(EeeTaxiVehicleState.vehicle_no))
                       .filter(EeeTaxiVehicleState.ignition.is_(True), EeeTaxiVehicleState.seen_at >= fresh).scalar() or 0)
            km = (db.query(func.coalesce(func.sum(EeeTaxiVehicleDay.distance_km), 0))
                  .filter(EeeTaxiVehicleDay.day == ist_today()).scalar() or 0)
            return {"on_road": on_road, "km_today": int(round(float(km)))}
        out.update(_safe("the fleet now", fleet, {}))
    if _sees(rights, "ops.in_out"):
        out["back_today"] = _safe("cabs back today", lambda: db.query(func.count(EeeTaxiGateEntry.id))
                                  .filter(EeeTaxiGateEntry.status == "in",
                                          func.date(EeeTaxiGateEntry.in_at) == ist_today()).scalar() or 0)
    return {key: value for key, value in out.items() if value is not None}


def _corporate(db: Session, first: date, last: date):
    """The count and Trip Fare of the corporate trips of a period. Uber and Rapido are driver-days, not
    trips, and are left out, as the MIS dashboard's own Corp figures leave them out."""
    return (db.query(func.count(Trip.id), _amount("trip_fare"))
            .filter(Trip.trip_date >= first, Trip.trip_date <= last, ~_is_platform(), is_income()).one())


def _mis(db: Session, rights: dict[str, str], today: date) -> dict:
    """What the MIS module's own square carries, and the trips of earlier days nobody has closed, which is
    a "Needs someone" row. Everything that moves with a period chip is in ``period_block`` instead."""
    if not _sees(rights, "mis.trips"):
        return {}

    def month() -> dict:
        trips, fare = _corporate(db, today.replace(day=1), today)
        return {"trips": trips, "fare": round(float(fare or 0))}

    def day() -> dict:
        # The band across the top of the home: today's duties, how many anyone has closed, and what they
        # have earned so far. A duty is usually closed the next day, so the fare climbs all evening.
        trips, closed, fare = (db.query(func.count(Trip.id), _closed_count(), _amount("trip_fare"))
                               .filter(Trip.trip_date == today, ~_is_platform(), is_income()).one())
        return {"trips_today": trips, "closed_today": int(closed or 0), "fare_today": round(float(fare or 0))}

    out: dict = {}
    out.update(_safe("MIS month", month, {}))
    out.update(_safe("MIS today", day, {}))
    out["open_before_today"] = _safe("MIS trips left open",
                                     lambda: db.query(func.count(Trip.id))
                                     .filter(Trip.trip_date < today, ~_closed()).scalar() or 0, 0)
    return out


# ---- the period chips of the Control room (22 Dec 2026) --------------------------------------------
#
# The user: "also need yesterday, today, last mnth, this month filter but make sure some things matter for
# today only ... driver presence, revenue by client, need fix wont change with filter it s for current
# data". So the dashboard has two zones. Everything above is the state of things **now** and no chip moves
# it; everything here is the **period**, and a chip is itself the deliberate press, so it fetches at once
# the way Driver Revenue's chips do. The browser keeps what each chip answered (``_shell.periods``), so
# pressing back and forth costs nothing.

PERIODS = ("today", "yesterday", "month", "last_month")
DEFAULT_PERIOD = "month"
CHART_DAYS = 14        # a one-day chip still gets the fortnight behind it: one bar says nothing
TOP_EARNERS = 5        # three take the incentive and are shown in colour; 4 and 5 say how close the race is
TOP_CLIENTS = 8


def period_range(period: str, today: date) -> tuple[date, date, date, date, str]:
    """A chip's days and the stretch before it to measure against: (first, last, before first, before last,
    label). "This month" is the month so far against the same days of last month, so the comparison reads
    the same on the 5th as on the 25th; the other three are a whole period against the one before it."""
    if period == "today":
        return today, today, today - timedelta(days=1), today - timedelta(days=1), "Today"
    if period == "yesterday":
        day = today - timedelta(days=1)
        return day, day, day - timedelta(days=1), day - timedelta(days=1), "Yesterday"
    last_end = today.replace(day=1) - timedelta(days=1)
    if period == "last_month":
        before_end = last_end.replace(day=1) - timedelta(days=1)
        return last_end.replace(day=1), last_end, before_end.replace(day=1), before_end, "Last month"
    return (today.replace(day=1), today, last_end.replace(day=1),
            last_end.replace(day=min(today.day, last_end.day)), "This month")


def _revenue(db: Session, first: date, last: date) -> dict:
    """What the business earned over the period, **and who from**, in one grouped read. Corporate trips,
    Uber and Rapido are counted apart and added: the home used to print the corporate figure alone and call
    it the revenue, which left Uber and Rapido out of the headline altogether. The clients come off the
    same read, so the Top clients card costs no query of its own."""
    rows = (db.query(Trip.company_name, _amount("trip_fare"), func.count(Trip.id),
                     _trip_count(), _closed_count(), _amount("total_kms"))
            .filter(Trip.trip_date >= first, Trip.trip_date <= last, is_income()).group_by(Trip.company_name).all())
    out = {"revenue": 0.0, "corp": 0.0, "uber": 0.0, "rapido": 0.0,
           "trips": 0, "corp_trips": 0, "closed": 0, "kms": 0.0}
    clients = []
    for name, fare, own_rows, rides, closed, kms in rows:
        money = float(fare or 0)
        out["revenue"] += money
        out["trips"] += int(rides or 0)
        clients.append({"name": name or "(none)", "trips": int(rides or 0), "closed": int(closed or 0),
                        "fare": round(money), "kms": round(float(kms or 0))})
        if name in PLATFORMS:
            out[str(name).lower()] += money
            continue
        out["corp"] += money
        out["corp_trips"] += int(own_rows or 0)
        out["closed"] += int(closed or 0)      # of the corporate duties: the rest are still to be closed
        out["kms"] += float(kms or 0)
    # Best first, and a client with no fare yet ordered by its duties, so a day whose duties are all still
    # open is not an arbitrary list.
    clients.sort(key=lambda one: (-one["fare"], -one["trips"]))
    done = {key: (round(value) if isinstance(value, float) else value) for key, value in out.items()}
    done["clients"] = clients[:TOP_CLIENTS]
    return done


def _before(db: Session, first: date, last: date) -> int:
    return round(float(db.query(_amount("trip_fare"))
                       .filter(Trip.trip_date >= first, Trip.trip_date <= last, is_income()).scalar() or 0))


def _series(db: Session, first: date, last: date) -> list:
    """Total revenue a day between two days, empty days included so a quiet Sunday shows as a gap."""
    rows = (db.query(Trip.trip_date, _amount("trip_fare"))
            .filter(Trip.trip_date >= first, Trip.trip_date <= last, is_income()).group_by(Trip.trip_date).all())
    got = {str(when): round(float(fare or 0)) for when, fare in rows}
    return [[when, got.get(when, 0)]
            for when in ((first + timedelta(days=n)).isoformat() for n in range((last - first).days + 1))]


def _chart(db: Session, first: date, last: date) -> tuple[list, list]:
    """The period day by day, and the same number of days immediately before it to draw behind -- so "are
    we ahead?" is answered without arithmetic. A one-day chip still gets the fortnight behind it, because
    one point says nothing."""
    start = min(first, last - timedelta(days=CHART_DAYS - 1))
    span = (last - start).days + 1
    before_end = start - timedelta(days=1)
    return (_series(db, start, last),
            [one[1] for one in _series(db, before_end - timedelta(days=span - 1), before_end)])


def _by_hour(db: Session, first: date, last: date) -> list:
    """When the day is busy: the pick-ups of each hour, corporate duties only (an Uber or Rapido row is a
    driver's whole day and has no pick-up time). The MIS keeps the time as text, so the hour is its first
    two characters and anything that is not an hour is left out."""
    at = func.substr(trip_field("pickup_time"), 1, 2)
    rows = (db.query(at, func.count(Trip.id))
            .filter(Trip.trip_date >= first, Trip.trip_date <= last, ~_is_platform(), is_income(),
                    trip_field("pickup_time") != "").group_by(at).all())
    hours = [0] * 24
    for text, n in rows:
        digits = "".join(one for one in str(text or "") if one.isdigit())
        if digits and 0 <= int(digits) <= 23:
            hours[int(digits)] += int(n or 0)
    return hours


def _faces(db: Session, keys: list[str]) -> dict[str, str]:
    """The photo document of each of these drivers, by the key of his Truein ID, so the home can show his
    face as the Driver master and the trip form do. Only the ids are read, never a file, and only for the
    three on the card (``photo_ids`` in the hiring service reads every driver's)."""
    if not keys:
        return {}
    rows = (db.query(DriverDoc.driver_key, DriverDoc.id)
            .filter(DriverDoc.kind == "photo", DriverDoc.proof_type.like("image/%"),
                    DriverDoc.driver_key.in_(keys)).all())
    return {key: doc_id for key, doc_id in rows}


def _by_driver(db: Session, first: date, last: date) -> list[dict]:
    """Every driver who ran in the period, with his revenue, trips and hours: Corp + Uber + Rapido, the
    figure the top revenue incentive goes by. Hired cabs are left out, as everywhere a driver's revenue is
    counted; the name comes off the trips themselves rather than the driver master, which would be a
    336-row JSON blob a chip. One read serves both the podium and the earnings-an-hour bands."""
    rows = (db.query(trip_field("driver_id").label("typed_id"), func.max(trip_field("driver_name")),
                     _amount("trip_fare"), _trip_count(), _amount("driver_hours"))
            .filter(Trip.trip_date >= first, Trip.trip_date <= last, func.lower(trip_field("hired")) != "yes")
            .group_by("typed_id").all())
    best: dict[str, dict] = {}
    for typed, who, fare, trips, hours in rows:
        key = id_key(typed)
        if not key:
            continue                           # a hired cab, or a row nobody has placed on a driver yet
        found = best.setdefault(key, {"key": key, "name": (who or typed).strip(),
                                      "revenue": 0.0, "trips": 0, "hours": 0.0})
        found["revenue"] += float(fare or 0)   # the same ID typed two ways is one driver
        found["trips"] += int(trips or 0)
        found["hours"] += float(hours or 0)
    return sorted(best.values(), key=lambda one: -one["revenue"])


def _top_earners(db: Session, drivers: list[dict]) -> list:
    """The five best, with the hiring photo of those five alone."""
    order = [one for one in drivers if one["revenue"] > 0][:TOP_EARNERS]
    faces = _safe("the top earners' photos", lambda: _faces(db, [one["key"] for one in order]), {})
    return [{"name": one["name"], "revenue": round(one["revenue"]), "trips": one["trips"],
             "hours": round(one["hours"]), "photo": faces.get(one["key"], "")} for one in order]


def _hourly(drivers: list[dict]) -> dict:
    """What each driver earned an hour, against the team's own line: ₹250 good, under ₹200 to look at
    (``EPH_GOOD`` / ``EPH_FAIR``, the Day report's thresholds, so the home and the sheet cannot disagree).
    The point of the card is the last group: how many drivers are under the line and what they cost."""
    good = fair = poor = 0
    poor_hours = poor_revenue = 0.0
    for one in drivers:
        if one["hours"] <= 0:
            continue                           # no hours recorded: he is in no band rather than in the worst
        rate = one["revenue"] / one["hours"]
        if rate >= EPH_GOOD:
            good += 1
        elif rate >= EPH_FAIR:
            fair += 1
        else:
            poor += 1
            poor_hours += one["hours"]
            poor_revenue += one["revenue"]
    return {"good": good, "fair": fair, "poor": poor,
            "poor_hours": round(poor_hours), "poor_revenue": round(poor_revenue)}


def _cabs_ran(db: Session, first: date, last: date) -> int:
    """How many of our own cabs worked in the period. A hired plate is not one of ours, and a run to the workshop
    is no work."""
    return (db.query(func.count(func.distinct(func.upper(trip_field("cab_no")))))
            .filter(Trip.trip_date >= first, Trip.trip_date <= last, is_income(),
                    func.lower(trip_field("hired")) != "yes", trip_field("cab_no") != "").scalar() or 0)


def _handed_in(db: Session, first: date, last: date) -> int:
    """What the drivers handed in over the period, counted exactly as the Cash Collection page counts a
    collection: each client's cash and online, plus the row's parking, toll and other expenses."""
    paid = sum((getattr(EeeTaxiCashCollection, f"{client}_{kind}")
                for client in ("uber", "mmt", "rapido", "rental") for kind in ("cash", "online")),
               EeeTaxiCashCollection.parking_toll + EeeTaxiCashCollection.misc_expense)
    return int(db.query(func.coalesce(func.sum(paid), 0))
               .filter(func.date(EeeTaxiCashCollection.collected_at) >= first,
                       func.date(EeeTaxiCashCollection.collected_at) <= last).scalar() or 0)


def period_block(db: Session, rights: dict[str, str], period: str, today: date | None = None) -> dict:
    """Everything a period chip moves. Absent for a user who may not see MIS Trips, as every figure in it
    is a figure of that page; each is ``_safe`` on its own, as in the rest of this file."""
    if not _sees(rights, "mis.trips"):
        return {}
    today = today or ist_today()
    if period not in PERIODS:
        period = DEFAULT_PERIOD
    first, last, before_first, before_last, label = period_range(period, today)
    out: dict = {"period": period, "label": label, "from": first.isoformat(), "to": last.isoformat()}
    out.update(_safe("the period's revenue", lambda: _revenue(db, first, last), {}))
    out["before"] = _safe("the period before", lambda: _before(db, before_first, before_last))
    days, before_days = _safe("the chart", lambda: _chart(db, first, last), ([], []))
    out["days"], out["before_days"] = days, before_days
    out["hours"] = _safe("the shape of the day", lambda: _by_hour(db, first, last), [])
    # One read a driver serves the podium and the bands; if it fails both are left out and nothing else.
    drivers = _safe("the drivers of the period", lambda: _by_driver(db, first, last), [])
    out["top"] = _safe("top earners", lambda: _top_earners(db, drivers), [])
    out["hourly"] = _safe("earnings an hour", lambda: _hourly(drivers), {})
    out["cabs_ran"] = _safe("cabs that ran", lambda: _cabs_ran(db, first, last))
    if _sees(rights, "ops.cash_collection"):
        out["handed_in"] = _safe("cash handed in", lambda: _handed_in(db, first, last))
    return {key: value for key, value in out.items() if value is not None}


def _billing(db: Session, rights: dict[str, str]) -> dict:
    if not _sees(rights, "billing.invoices"):
        return {}

    def by_status() -> dict:
        rows = db.query(EeeTaxiInvoice.status, func.count(EeeTaxiInvoice.id)).group_by(EeeTaxiInvoice.status).all()
        counts = {getattr(status, "value", status): n for status, n in rows}
        return {"waiting": sum(counts.get(one, 0) for one in WAITING),
                "done": counts.get("done", 0), "failed": counts.get("failed", 0)}

    return _safe("invoices", by_status, {})


EXPIRIES = (("insurance_expiry", "insurance_expired"), ("fitness_expiry", "fitness_expired"),
            ("tax_expiry", "tax_expired"))


def _maintenance(db: Session, rights: dict[str, str], today: date) -> dict:
    out: dict = {}
    if _sees(rights, "maint.challan"):
        def unpaid() -> dict:
            n, amount = (db.query(func.count(Challan.id), func.coalesce(func.sum(Challan.amount), 0))
                         .filter(Challan.paid.is_(False)).one())
            return {"unpaid": n, "penalty": int(amount or 0)}
        out.update(_safe("challans", unpaid, {}))
    if _sees(rights, "maint.jobs"):
        out.update(_safe("issues to decide", lambda: {
            "issues": db.query(func.count(EeeTaxiMaintRequest.id)).filter(EeeTaxiMaintRequest.status == "pending").scalar() or 0,
            "jobs_open": db.query(func.count(EeeTaxiJobCard.id)).filter(EeeTaxiJobCard.status != "closed").scalar() or 0}, {}))
    # The expiry dates live inside the vehicle master's one JSON row, so this is the only figure that reads
    # it whole. It is asked for only by a user who may see that master, which keeps the read off most
    # sign-ins; if the home ever feels slow, this is the line to move to a nightly count.
    if _sees(rights, "masters.vehicles") or _sees(rights, "maint.master"):
        def papers() -> dict:
            gone = dict.fromkeys((key for _, key in EXPIRIES), 0)
            for row in get_vehicle_rows(db):
                for field, key in EXPIRIES:
                    when = date_of(getattr(row, field, ""))
                    if when and when < today:
                        gone[key] += 1
            return gone
        out.update(_safe("papers expired", papers, {}))
    return out


def _hr(db: Session, rights: dict[str, str]) -> dict:
    """The last salary month HR has submitted. A month still open is nobody's figure yet: its sheet is read
    live from Truein and moves until it is submitted."""
    if not _sees(rights, "hr.salary"):
        return {}

    def last() -> dict:
        row = (db.query(SalaryMonth.month, SalaryMonth.net_pay).filter(SalaryMonth.status == SUBMITTED)
               .order_by(SalaryMonth.month.desc()).first())
        return {} if row is None else {"month": row.month, "net_pay": int(row.net_pay or 0)}

    return _safe("last salary", last, {})


def _people(db: Session, rights: dict[str, str]) -> dict:
    """Who is on duty today, and whose hiring file is short of a required document. Both need the driver
    master's rows, so they are read once and shared."""
    wants_present = _sees(rights, "hr.attendance") or _sees(rights, "mis.trips")
    wants_files = _sees(rights, "hr.hiring")
    if not (wants_present or wants_files):
        return {}
    out: dict = {}
    drivers = _safe("the driver master", lambda: get_driver_rows(db), [])
    active = [id_key(driver.truein_id) for driver in drivers
              if driver.status == "Active" and id_key(driver.truein_id)]
    out["active"] = len(active)
    if wants_present:
        # Truein's own punches, through the ten-minute copy the master row keeps. Truein being down costs
        # this figure and nothing else.
        punched = _safe("attendance", lambda: attendance_today(db), {})
        if punched:
            out["present"] = sum(1 for key in active if key in punched)
    if wants_files:
        def short() -> int:
            held: dict[str, set] = {}
            for key, kind in db.query(DriverDoc.driver_key, DriverDoc.kind):
                held.setdefault(key, set()).add(kind)
            return sum(1 for key in active if not set(REQUIRED) <= held.get(key, set()))
        out["docs_short"] = _safe("files short of a document", short, 0)
    return out


def _masters(db: Session, rights: dict[str, str]) -> dict:
    """How many cabs and drivers the masters hold: a count of their rows, never a read of them."""
    out: dict = {}
    if _sees(rights, "masters.vehicles"):
        out["cabs"] = _safe("cabs", lambda: VEHICLES.count(db))
    if _sees(rights, "masters.drivers"):
        out["drivers"] = _safe("drivers", lambda: DRIVERS.count(db))
    return {key: value for key, value in out.items() if value is not None}


def _accounts(db: Session, rights: dict[str, str]) -> dict:
    out: dict = {}
    if _sees(rights, "accounts.khata"):
        # The cash in hand: opening + in - out over the whole book, the balance the Khata page shows.
        out["balance"] = _safe("khata balance", lambda: khata.balance(db))
        out["asked"] = _safe("money asked for", lambda: db.query(func.count(CashRequest.id)).filter(CashRequest.status == "pending").scalar() or 0)
    if _sees(rights, "accounts.expenses"):
        out["to_clear"] = _safe("expenses to approve", lambda: db.query(func.count(Expense.id))
                                .filter(Expense.status == expenses.PENDING).scalar() or 0)
        out["to_pay"] = _safe("expenses to pay", lambda: db.query(func.count(Expense.id)).filter(*expenses.TO_PAY).scalar() or 0)
    return {key: value for key, value in out.items() if value is not None}


def summary(db: Session, rights: dict[str, str]) -> dict:
    """The home screen's figures, keyed by the group ids of SHELL_GROUPS. A group the user may not see is
    absent rather than empty, so the browser can tell "no right" from "nothing to show"."""
    today = ist_today()
    blocks = {
        "ops": _ops(db, rights),
        "mis": _mis(db, rights, today),
        "ebilling": _billing(db, rights),
        "maint": _maintenance(db, rights, today),
        "hr": {**_hr(db, rights), **_people(db, rights)},
        "masters": _masters(db, rights),
        "accounts": _accounts(db, rights),
    }
    # The chip the home opens on travels with the first read, so a sign-in is still one request.
    period = _safe("the default period", lambda: period_block(db, rights, DEFAULT_PERIOD, today), {})
    return {"month": today.isoformat()[:7], "today": today.isoformat(),
            **({"period": period} if period else {}),
            **{key: value for key, value in blocks.items() if value}}
