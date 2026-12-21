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
from app.models import EeeTaxiChallan as Challan
from app.models import EeeTaxiDriverEntry as Entry
from app.models import (EeeTaxiAssetDoc, EeeTaxiAssetItem, EeeTaxiAssetLine, EeeTaxiCashCollection, EeeTaxiDriverMaster,
                        EeeTaxiGateEntry, EeeTaxiInvoice, EeeTaxiJobCard, EeeTaxiMaintRequest, EeeTaxiVehicleDay,
                        EeeTaxiVehicleState, EeeTaxiVehicleMaster)
from app.models import EeeTaxiKhataEntry as Khata
from app.models import EeeTaxiMisTrip as Trip
from app.models import EeeTaxiDriverDoc as DriverDoc
from app.models import EeeTaxiSalaryMonth as SalaryMonth
from app.services.eee_taxi_driver_sync import attendance_today
from app.services.eee_taxi_drivers import get_driver_rows
from app.services.eee_taxi_hiring import REQUIRED
from app.services.eee_taxi_mis import id_key
from app.services.eee_taxi_vehicles import date_of, get_vehicle_rows
from app.services.eee_taxi_driver_entries import CASH, DEBIT
from app.services.eee_taxi_khata import IN as KHATA_IN
from app.services.eee_taxi_mis_query import _amount, _closed, _is_platform, ist_today
from app.services.eee_taxi_salary_months import SUBMITTED
from app.utils.clock import utcnow

# An invoice not finished with: the Invoices page's own work queue.
WAITING = ("pending", "generating", "awaiting_signature")
PENDING_EXPENSE = "pending"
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
                                    .filter(Entry.section == CASH, Entry.settled_in.is_(None)).scalar() or 0))
        out["cash_drivers"] = _safe("drivers owing cash", lambda: db.query(
            func.count(func.distinct(Entry.driver_id)))
            .filter(Entry.section == CASH, Entry.settled_in.is_(None)).scalar() or 0)
    # Each page of the module carries its own figure on its card (the user, 21 Dec 2026), so each is read
    # only for a user who may see that page and each is _safe on its own.
    if _sees(rights, "ops.debit_credit"):
        month = ist_today().replace(day=1)

        def debits() -> dict:
            # The Driver Debit Credit page's own section (maintenance and kit have pages of their own).
            n, amount = (db.query(func.count(Entry.id), func.coalesce(func.sum(Entry.amount), 0))
                         .filter(Entry.amount_type == DEBIT, Entry.entry_at >= month,
                                 func.coalesce(Entry.section, "") == "").one())
            waiting = (db.query(func.count(Entry.id))
                       .filter(func.coalesce(Entry.section, "").notin_((CASH,)), Entry.settled_in.is_(None),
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
            .filter(Trip.trip_date >= first, Trip.trip_date <= last, ~_is_platform()).one())


def _mis(db: Session, rights: dict[str, str], today: date) -> dict:
    """The month so far and the same stretch of last month to measure it against, today, the last fortnight
    a day at a time for the chart, today's clients, and the trips of earlier days nobody has closed."""
    if not _sees(rights, "mis.trips"):
        return {}

    def month() -> dict:
        trips, fare = _corporate(db, today.replace(day=1), today)
        last_end = today.replace(day=1) - timedelta(days=1)
        # The same stretch of last month, so the comparison is like for like on the 5th as on the 25th.
        _, before = _corporate(db, last_end.replace(day=1), last_end.replace(day=min(today.day, last_end.day)))
        return {"trips": trips, "fare": round(float(fare or 0)), "fare_before": round(float(before or 0))}

    def day() -> dict:
        trips, fare = _corporate(db, today, today)
        return {"trips_today": trips, "fare_today": round(float(fare or 0))}

    def fortnight() -> list:
        first = today - timedelta(days=13)
        rows = (db.query(Trip.trip_date, _amount("trip_fare"))
                .filter(Trip.trip_date >= first, Trip.trip_date <= today, ~_is_platform())
                .group_by(Trip.trip_date).all())
        got = {str(when): round(float(fare or 0)) for when, fare in rows}
        days = [(first + timedelta(days=n)).isoformat() for n in range(14)]
        return [[when, got.get(when, 0)] for when in days]

    def clients() -> list:
        rows = (db.query(Trip.company_name, func.count(Trip.id), _amount("trip_fare"), _amount("total_kms"))
                .filter(Trip.trip_date == today).group_by(Trip.company_name)
                .order_by(_amount("trip_fare").desc()).limit(8).all())
        return [{"name": name or "(none)", "trips": trips, "fare": round(float(fare or 0)),
                 "kms": round(float(kms or 0))} for name, trips, fare, kms in rows]

    out: dict = {}
    out.update(_safe("MIS month", month, {}))
    out.update(_safe("MIS today", day, {}))
    out["days"] = _safe("MIS fortnight", fortnight, [])
    out["clients"] = _safe("MIS clients", clients, [])
    out["open_before_today"] = _safe("MIS trips left open",
                                     lambda: db.query(func.count(Trip.id))
                                     .filter(Trip.trip_date < today, ~_closed()).scalar() or 0, 0)
    return out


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


def _count_json(db: Session, model) -> int:
    """How long the list in a master's one JSON row is, counted in the database. Reading the row to call
    ``len`` on it would fetch every cab or driver just to learn how many there are."""
    return db.query(func.coalesce(func.json_array_length(model.rows), 0)).filter(model.id == 1).scalar() or 0


def _masters(db: Session, rights: dict[str, str]) -> dict:
    out: dict = {}
    if _sees(rights, "masters.vehicles"):
        out["cabs"] = _safe("cabs", lambda: _count_json(db, EeeTaxiVehicleMaster))
    if _sees(rights, "masters.drivers"):
        out["drivers"] = _safe("drivers", lambda: _count_json(db, EeeTaxiDriverMaster))
    return {key: value for key, value in out.items() if value is not None}


def _accounts(db: Session, rights: dict[str, str]) -> dict:
    out: dict = {}
    if _sees(rights, "accounts.khata"):
        # The cash in hand: opening + in - out over the whole book, the same balance the Khata page shows.
        signed = func.sum(case((Khata.kind == KHATA_IN, Khata.amount), else_=-Khata.amount))
        out["balance"] = _safe("khata balance", lambda: int(db.query(func.coalesce(signed, 0)).scalar() or 0))
    if _sees(rights, "accounts.expenses"):
        out["to_clear"] = _safe("expenses to clear", lambda: db.query(func.count(Expense.id))
                                .filter(Expense.status == PENDING_EXPENSE).scalar() or 0)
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
    return {"month": today.isoformat()[:7], "today": today.isoformat(),
            **{key: value for key, value in blocks.items() if value}}
