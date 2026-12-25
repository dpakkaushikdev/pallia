"""What the app holds on one driver or one cab: the card a driver's name or a cab's number opens (Q-14, 25 Dec 2026).

A driver's name stands on some twenty pages and a cab's number on as many, and until then each was only text: to get from
a trip to its driver's debits one opened that page and typed the driver in again. Now either opens a card with a line for
each page that has something on the driver or the cab, and the line opens that page showing nobody else.

* **Rights, page by page**, as on the home (``eee_taxi_home_summary``): a page the user may not see is not read and is
  not in the reply, so the browser can tell "no right" from "nothing there".
* **A line counts what the page it opens will list**: the same conditions over the same dates (``of_driver``,
  ``driver_is``, ``cab_is``), so the figure pressed and the list it opens cannot differ. The trips and the cash handed in
  are of the month so far, as those two pages open on it; all the rest is of every date, being where somebody stands now.
* **Nothing here writes**, and a figure that cannot be read costs its own line, which says so, and not the card.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Callable

from loguru import logger
from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.models import EeeTaxiAssetDoc as KitDoc
from app.models import EeeTaxiAssetLine as KitLine
from app.models import EeeTaxiCashCollection as Collection
from app.models import EeeTaxiChallan as Challan
from app.models import EeeTaxiDriverDoc as DriverDoc
from app.models import EeeTaxiDriverEntry as Entry
from app.models import EeeTaxiGateEntry as Gate
from app.models import EeeTaxiJobCard as JobCard
from app.models import EeeTaxiMaintRequest as Issue
from app.models import EeeTaxiMisTrip as Trip
from app.models import EeeTaxiRentalDriver as Rental
from app.models import EeeTaxiVehicleDay as CabDay
from app.models import EeeTaxiVehicleDoc as CabDoc
from app.models import EeeTaxiVehicleState as CabState
from app.services import eee_taxi_cash_pending as cash_pending
from app.services import eee_taxi_fleet as fleet
from app.services import eee_taxi_hiring as hiring
from app.services import eee_taxi_maintenance as maintenance
from app.services import eee_taxi_vehicle_docs as cab_docs
from app.services.eee_rights import PHOTO_PAGES
from app.services.eee_taxi_assets import ISSUE
from app.services.eee_taxi_cost_centres import normalize_vehicle_no
from app.services.eee_taxi_driver_entries import DEBIT, MAINTENANCE, OPEN, RECOVERABLE, UNIFORM, drivers_by_id, status_of
from app.services.eee_taxi_driver_sync import attendance_today
from app.services.eee_taxi_drivers import get_driver_rows
from app.services.eee_taxi_home_summary import _sees
from app.services.eee_taxi_mis import id_key, of_driver
from app.services.eee_taxi_mis_query import cab_is, driver_is, field, ist_today, trips_with
from app.services.eee_taxi_rental import record_of
from app.services.eee_taxi_vehicles import get_vehicle_rows
from app.utils.clock import utcnow

# The page of each kind of debit and credit. Cash Pending is worked out on its own (cash_pending.standing).
ENTRY_PAGES = {"": "ops.debit_credit", MAINTENANCE: "maint.debit", UNIFORM: "ops.uniform_kit"}
# Whoever sees one of these knows from the day's trips which driver is with which cab.
WITH_PAGES = ("mis.trips", "ops.fleet", "masters.vehicles", "maint.master")
CAB_MASTER = ("masters.vehicles", "maint.master")   # one page under two names
CAB_DATES = ("insurance_expiry", "fitness_expiry", "tax_expiry", "pollution_expiry")
FAILED = {"failed": True}


def _any(rights: dict[str, str], pages: tuple[str, ...]) -> bool:
    return any(_sees(rights, page) for page in pages)


def _read(db: Session, name: str, read: Callable, default=None):
    """One figure. One that cannot be read is logged and the rest go on: the statement that failed has spoilt the
    transaction (Postgres refuses everything after it), and nothing here writes, so a new one is begun."""
    try:
        return read()
    except Exception:      # noqa: BLE001 - one broken figure must not cost the card
        logger.exception("The card's {} could not be read.", name)
        db.rollback()
        return default


def _lines(db: Session, rights: dict[str, str], reads: dict[str, Callable]) -> dict[str, dict]:
    return {page: _read(db, page, read, FAILED) for page, read in reads.items() if _sees(rights, page)}


# ---- who is with which cab ----

def _on_trip_today(db: Session, today: date, mine) -> dict | None:
    """The trip of the day that says which driver has which cab: one still open first, else the latest."""
    rows = db.query(field("driver_name").label("name"), field("driver_id").label("id"), field("cab_no").label("cab"),
                    field("pickup_time").label("at"), field("drop_time").label("drop"), field("hired").label("hired")).filter(Trip.trip_date == today, mine)
    rows = [row for row in rows if row.cab and row.name and row.hired.lower() != "yes"]
    row = max(rows, key=lambda one: (not one.drop, one.at), default=None)
    return {"why": "trip", "cab": row.cab, "driver_id": row.id, "driver_name": row.name} if row else None


def _out(db: Session, mine) -> dict | None:
    """The gate's entry still out: the cab, the driver and since when (India's time, as the guard's page shows it)."""
    row = db.query(Gate.vehicle_no, Gate.driver_id, Gate.driver_name, Gate.out_at).filter(Gate.status == "out", mine).order_by(Gate.out_at.desc()).first()
    return {"why": "out", "cab": row.vehicle_no, "driver_id": row.driver_id or "", "driver_name": row.driver_name or "",
            "since": row.out_at.isoformat(timespec="minutes") if row.out_at else None} if row else None


def _with(db: Session, rights: dict[str, str], today: date, gate, trip, rental: Callable) -> dict | None:
    """Who has which cab now, by the best word there is: the guard's gate, else the day's trips, else the cab a Daily
    Rental driver has on rent."""
    return ((_sees(rights, "ops.in_out") and _read(db, "gate", lambda: _out(db, gate)))
            or (_any(rights, WITH_PAGES) and _read(db, "trip of today", lambda: _on_trip_today(db, today, trip)))
            or _read(db, "cab on rent", rental) or None)


# ---- the lines ----

def _entries(db: Session, truein_id: str) -> dict[str, dict]:
    """The driver's debits and credits on each of the three pages: how many, and what no salary has taken yet."""
    found = {page: {"n": 0, "debit": 0, "credit": 0, "recoverable": 0} for page in ENTRY_PAGES.values()}
    rows = db.query(Entry.section, Entry.amount_type, Entry.amount, Entry.entry_at, Entry.debit_month, Entry.settled_in,
                    Entry.settled_as).filter(of_driver(Entry.driver_id, truein_id))
    for row in rows:
        page = ENTRY_PAGES.get(row.section or "")
        if page is None:
            continue
        line, standing, debit = found[page], status_of(row), row.amount_type == DEBIT
        line["n"] += 1
        if standing == RECOVERABLE:
            line["recoverable"] += row.amount if debit else -row.amount
        elif standing == OPEN:
            line["debit" if debit else "credit"] += row.amount
    return found


def _kit(db: Session, truein_id: str) -> int:
    """The pieces of uniform and kit issued to the driver, AppSheet's history included."""
    return int(db.query(func.coalesce(func.sum(KitLine.quantity), 0)).join(KitDoc, KitDoc.id == KitLine.doc_id)
               .filter(KitDoc.kind == ISSUE, of_driver(KitDoc.driver_id, truein_id)).scalar() or 0)


def _handed_in(db: Session, first: date, today: date, truein_id: str) -> dict:
    """What the driver handed in this month: cash, online and the expenses counted with them, as the page's Collected card."""
    paid = sum((getattr(Collection, f"{client}_{kind}") for client in ("uber", "mmt", "rapido", "rental") for kind in ("cash", "online")),
               Collection.parking_toll + Collection.misc_expense)
    n, amount = db.query(func.count(Collection.id), func.coalesce(func.sum(paid), 0)).filter(
        of_driver(Collection.driver_id, truein_id), Collection.collected_at >= datetime.combine(first, time.min),
        Collection.collected_at < datetime.combine(today + timedelta(days=1), time.min)).one()
    return {"n": n, "amount": int(amount)}


def _challans(db: Session, mine) -> dict:
    def part(hit) -> tuple:
        return func.coalesce(func.sum(case((hit, 1), else_=0)), 0), func.coalesce(func.sum(case((hit, Challan.amount), else_=0)), 0)
    n, unpaid, unpaid_amount, left, left_amount = db.query(func.count(Challan.id), *part(Challan.paid.is_(False)),
                                                           *part(Challan.driver_debit.is_(False))).filter(mine).one()
    return {"n": n, "unpaid": int(unpaid), "unpaid_amount": int(unpaid_amount), "not_debited": int(left), "not_debited_amount": int(left_amount)}


def _job_cards(db: Session, driver: str = "", cab: str = "") -> dict:
    cards = db.query(JobCard.number, JobCard.status).filter(*maintenance.whose(JobCard, driver, cab)).order_by(JobCard.opened_at.desc()).all()
    issues, waiting = db.query(func.count(Issue.id), func.coalesce(func.sum(case((Issue.status == maintenance.PENDING, 1), else_=0)), 0)).filter(
        *maintenance.whose(Issue, driver, cab)).one()
    still = [card.number for card in cards if card.status != maintenance.CLOSED]
    return {"n": len(cards), "open": len(still), "number": still[0] if still else "", "issues": issues, "waiting": int(waiting)}


def _papers(db: Session, key: str) -> dict:
    """The required documents the driver's hiring file does not have."""
    have = {kind for (kind,) in db.query(DriverDoc.kind).filter(DriverDoc.driver_key == key)}
    return {"n": len(have), "missing": [hiring.DOC_NAMES[kind] for kind in hiring.missing(have)]}


def driver_card(db: Session, rights: dict[str, str], truein_id: str, today: date | None = None) -> dict:
    """Who the driver is (the driver master's words, which every form reads), who has which cab now, and a line a page."""
    today = today or ist_today()
    first, key = today.replace(day=1), id_key(truein_id)
    row = drivers_by_id(get_driver_rows(db)).get(key)
    typed = row.truein_id if row else truein_id.strip()
    rental = cash_pending.is_rental(row) if row else False

    def on_rent() -> dict | None:
        record = record_of(db, key)
        return {"why": "rent", "cab": record.vehicle_no} if record and record.vehicle_no else None

    pages = _lines(db, rights, {
        "mis.trips": lambda: trips_with(db, first, today, driver=typed),
        "ops.cash_pending": lambda: {"platforms": cash_pending.standing(db, typed, rental), "rental": rental},
        "ops.cash_collection": lambda: _handed_in(db, first, today, typed),
        "maint.challan": lambda: _challans(db, of_driver(Challan.driver_id, typed)),
        "maint.jobs": lambda: _job_cards(db, driver=typed),
        "hr.hiring": lambda: _papers(db, key),
    })
    owed = [page for page in ENTRY_PAGES.values() if _sees(rights, page)]
    if owed:
        found = _read(db, "debits and credits", lambda: _entries(db, typed))
        pages.update({page: found[page] if found else FAILED for page in owed})
    if "ops.uniform_kit" in owed and found:
        pages["ops.uniform_kit"] = {**pages["ops.uniform_kit"], "pieces": _read(db, "kit", lambda: _kit(db, typed), 0)}
    photo = _any(rights, PHOTO_PAGES) and _read(db, "photo", lambda: db.query(DriverDoc.id).filter(
        DriverDoc.driver_key == key, DriverDoc.kind == "photo", DriverDoc.proof_type.like("image/%")).scalar())
    return {"id": typed, "known": row is not None, "name": row.name if row else "", "mobile": row.mobile if row else "",
            "status": row.status if row else "", "department": row.department if row else "", "branch": row.branch if row else "",
            "photo": photo or None, "punch": _read(db, "punch of today", lambda: attendance_today(db).get(key)) or {},
            "with": _with(db, rights, today, of_driver(Gate.driver_id, typed), driver_is(typed), on_rent),
            "month": [first.isoformat(), today.isoformat()], "pages": pages}


def _master_line(db: Session, row, plate: str) -> dict:
    """The cab's row of the vehicle master: the dates of its documents, and the required ones with no copy on file."""
    have = {kind for (kind,) in db.query(CabDoc.kind).filter(CabDoc.vehicle_no == plate)}
    return {"dates": {name: getattr(row, name) for name in CAB_DATES}, "missing": cab_docs.missing(have)} if row else {}


def _tracker(db: Session, plate: str, today: date) -> dict:
    state = db.get(CabState, plate)
    km = db.query(CabDay.distance_km).filter(CabDay.vehicle_no == plate, CabDay.day == today).scalar()
    if state is None and km is None:
        return {}
    return {"status": fleet.status_of(state, utcnow()), "km_today": round(km, 1) if km is not None else None,
            "soc": state.soc if state else None, "charging": bool(state.charging) if state else False}


def cab_card(db: Session, rights: dict[str, str], number: str, today: date | None = None) -> dict:
    """The same of a cab. One that is not in the master (sold since) has its old challans and trips all the same."""
    today = today or ist_today()
    first, plate = today.replace(day=1), normalize_vehicle_no(number)
    row = next((one for one in get_vehicle_rows(db) if normalize_vehicle_no(one.vehicle_no) == plate), None)
    master = next((page for page in CAB_MASTER if _sees(rights, page)), "")

    def on_rent() -> dict | None:
        record = db.query(Rental).filter(Rental.vehicle_no == plate).first()
        renter = drivers_by_id(get_driver_rows(db)).get(record.driver_key) if record else None
        return {"why": "rent", "cab": plate, "driver_id": renter.truein_id, "driver_name": renter.name} if renter else None

    pages = _lines(db, rights, {
        "mis.trips": lambda: trips_with(db, first, today, cab=plate),
        "maint.challan": lambda: _challans(db, Challan.vehicle_no == plate),
        "maint.jobs": lambda: _job_cards(db, cab=plate),
        "ops.fleet": lambda: _tracker(db, plate, today),
        **({master: lambda: _master_line(db, row, plate)} if master else {}),
    })
    return {"id": plate, "known": row is not None, "make": row.make if row else "", "customer": row.customer if row else "",
            "dispatcher": row.dispatcher if row else "", "with": _with(db, rights, today, Gate.vehicle_no == plate, cab_is(plate), on_rent),
            "month": [first.isoformat(), today.isoformat()], "pages": pages}
