"""What the app holds on one driver or one cab, for the dashboard the two masters show when one is picked (the user, 25 Dec 2026:
"what if ... the driver and vehicle master overview behaves like that user pics a driver and dashboard gives a details related
to driver at all pages analysis").

Until then a driver's debits, cash, challans and trips stood on a page each, and somebody asking about one driver opened them
all. Here is what stands now, whichever month is on show: where the driver and the cab are, what is owed, the newest debits,
challans and repairs. One month's own figures are ``eee_taxi_about_month``.

* **Rights, page by page**, as on the home (``eee_taxi_home_summary``): what belongs to a page the user may not see is not read
  and is not in the reply, so the browser can tell "no right" from "nothing there". What a driver or a cab earned is of the
  Reports, which every office account may open.
* **A figure is worked out as the page behind it does**, over the same rows (``of_driver``, ``driver_is``, ``cab_is``), so the two
  cannot differ.
* **Nothing here writes**, and a figure that cannot be read costs its own tile, which says so, and not the dashboard.
"""
from __future__ import annotations

from datetime import date
from typing import Callable

from loguru import logger
from sqlalchemy.orm import Session

from app.models import EeeTaxiAssetDoc as KitDoc
from app.models import EeeTaxiAssetItem as KitItem
from app.models import EeeTaxiAssetLine as KitLine
from app.models import EeeTaxiChallan as Challan
from app.models import EeeTaxiDriverDoc as DriverDoc
from app.models import EeeTaxiDriverEntry as Entry
from app.models import EeeTaxiGateEntry as Gate
from app.models import EeeTaxiJobCard as JobCard
from app.models import EeeTaxiMaintRequest as Issue
from app.models import EeeTaxiMisTrip as Trip
from app.models import EeeTaxiRentalDriver as Rental
from app.services import eee_taxi_cash_pending as cash_pending
from app.services import eee_taxi_hiring as hiring
from app.services import eee_taxi_maintenance as maintenance
from app.services.eee_taxi_assets import ISSUE
from app.services.eee_taxi_driver_entries import DEBIT, MAINTENANCE, OPEN, RECOVERABLE, UNIFORM, drivers_by_id, status_of
from app.services.eee_taxi_driver_sync import attendance_today
from app.services.eee_taxi_drivers import DriverRow, get_driver_rows
from app.services.eee_taxi_home_summary import _sees
from app.services.eee_taxi_mis import id_key, of_driver
from app.services.eee_taxi_mis_query import cab_is, driver_is, field, ist_today, trips_of_driver
from app.services.eee_taxi_rental import record_of
from app.services.eee_taxi_spares import spares_of_cards

# The page of each kind of debit and credit. Cash Pending is worked out on its own (cash_pending.standing).
ENTRY_PAGES = {"": "ops.debit_credit", MAINTENANCE: "maint.debit", UNIFORM: "ops.uniform_kit"}
# Whoever sees one of these knows from the day's trips which driver is with which cab.
WITH_PAGES = ("mis.trips", "ops.fleet", "masters.vehicles", "maint.master")
FAILED = {"failed": True}
NEWEST = 4   # the lines a card lists; the page behind it has them all


def any_of(rights: dict[str, str], pages: tuple[str, ...]) -> bool:
    return any(_sees(rights, page) for page in pages)


def read(db: Session, name: str, get: Callable, default=None):
    """One figure. One that cannot be read is logged and the rest go on: the statement that failed has spoilt the
    transaction (Postgres refuses everything after it), and nothing here writes, so a new one is begun."""
    try:
        return get()
    except Exception:      # noqa: BLE001 - one broken figure must not cost the dashboard
        logger.exception("The dashboard's {} could not be read.", name)
        db.rollback()
        return default


def parts(db: Session, rights: dict[str, str], reads: dict[str, tuple[tuple[str, ...], Callable]]) -> dict:
    """The parts of a reply the user may see: each with the pages any one of which shows it (none: everybody's) and its read."""
    return {name: read(db, name, get, FAILED) for name, (pages, get) in reads.items() if not pages or any_of(rights, pages)}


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
    return ((_sees(rights, "ops.in_out") and read(db, "gate", lambda: _out(db, gate)))
            or (any_of(rights, WITH_PAGES) and read(db, "trip of today", lambda: _on_trip_today(db, today, trip)))
            or read(db, "cab on rent", rental) or None)


# ---- what stands now ----

def entries_of(db: Session, rights: dict[str, str], truein_id: str) -> list[Entry]:
    """The driver's debits and credits of the pages the user sees, newest first. The cash pending ones are apart."""
    seen = {section for section, page in ENTRY_PAGES.items() if _sees(rights, page)}
    rows = db.query(Entry).filter(of_driver(Entry.driver_id, truein_id)).order_by(Entry.entry_at.desc(), Entry.created_at.desc())
    return [row for row in rows if (row.section or "") in seen]


def challans_of(db: Session, mine) -> list[Challan]:
    """Newest first; one with no date is one to fix and comes last."""
    return sorted(db.query(Challan).filter(mine), key=lambda one: (one.offence_at is not None, one.offence_at or one.created_at), reverse=True)


def _entries(rows: list[Entry]) -> dict:
    """What no salary has taken yet, what is to be got from a driver with no pay to take it from, and the newest."""
    found = {"n": len(rows), "debit": 0, "credit": 0, "recoverable": 0, "debited": 0}
    for row in rows:
        standing, debit = status_of(row), row.amount_type == DEBIT
        if standing == RECOVERABLE:
            found["recoverable"] += row.amount if debit else -row.amount
        elif standing == OPEN:
            found["debit" if debit else "credit"] += row.amount
        elif debit:
            found["debited"] += row.amount
    return {**found, "rows": [{"date": row.entry_at.date().isoformat(), "reason": row.reason, "type": row.amount_type, "amount": row.amount,
                               "status": status_of(row), "page": ENTRY_PAGES[row.section or ""]} for row in rows[:NEWEST]]}


def _challans(rows: list[Challan]) -> dict:
    """``to_debit``: with a debit month set and not taken yet. One without comes off no salary until somebody sets it."""
    def some(hit: Callable) -> tuple[int, int]:
        amounts = [one.amount or 0 for one in rows if hit(one)]
        return len(amounts), sum(amounts)
    n, amount = some(lambda one: True)
    unpaid, unpaid_amount = some(lambda one: not one.paid)
    left, left_amount = some(lambda one: not one.driver_debit)
    to_debit, to_debit_amount = some(lambda one: not one.driver_debit and one.debit_month)
    return {"n": n, "amount": amount, "unpaid": unpaid, "unpaid_amount": unpaid_amount, "left": left, "left_amount": left_amount,
            "to_debit": to_debit, "to_debit_amount": to_debit_amount,
            "rows": [{"date": one.offence_at.date().isoformat() if one.offence_at else "", "offence": one.offence or "", "amount": one.amount or 0,
                      "cab": one.vehicle_no, "driver_id": one.driver_id or "", "driver": one.driver_name or "", "paid": bool(one.paid),
                      "debited": bool(one.driver_debit), "debit_month": one.debit_month or ""} for one in rows[:NEWEST]]}


def job_lines(db: Session, *mine) -> list[dict]:
    """Job cards, newest first: what was wrong, where it went, what it cost with the parts from the stores, the days off the road."""
    cards = db.query(JobCard).filter(*mine).order_by(JobCard.opened_at.desc()).all()
    spares = spares_of_cards(db, [card.id for card in cards])
    return [{"number": card.number, "date": maintenance.ist_day(card.opened_at).isoformat(), "complaint": card.complaint or "",
             "category": card.category or "", "workshop": card.workshop_name or "", "status": card.status,
             "status_text": maintenance.STATUS_LABELS.get(card.status, card.status), "open": card.status != maintenance.CLOSED,
             "closed": maintenance.ist_day(card.closed_at).isoformat() if card.closed_at else "",
             "cost": round(float(card.cost_total or 0) + spares.get(card.id, {}).get("total", 0)), "days": maintenance.days_off_road(card)} for card in cards]


def _jobs(db: Session, driver: str = "", cab: str = "") -> dict:
    lines = job_lines(db, *maintenance.whose(JobCard, driver, cab))
    still = [line for line in lines if line["open"]]
    return {"n": len(lines), "open": len(still), "first_open": still[0] if still else None, "last_closed": max((line["closed"] for line in lines), default=""),
            "waiting": db.query(Issue).filter(Issue.status == maintenance.PENDING, *maintenance.whose(Issue, driver, cab)).count(),
            "cost": sum(line["cost"] for line in lines), "days": round(sum(line["days"] for line in lines), 1), "rows": lines[:NEWEST]}


def _kit(db: Session, truein_id: str) -> dict:
    """What was given to the driver, AppSheet's history included: the pieces of each item, and the day of the last."""
    rows = (db.query(KitItem.name, KitLine.quantity, KitDoc.doc_date).join(KitLine, KitLine.item_id == KitItem.id).join(KitDoc, KitDoc.id == KitLine.doc_id)
            .filter(KitDoc.kind == ISSUE, of_driver(KitDoc.driver_id, truein_id)).all())
    pieces: dict[str, int] = {}
    for name, quantity, _ in rows:
        pieces[name] = pieces.get(name, 0) + int(quantity or 0)
    return {"pieces": sorted(pieces.items(), key=lambda one: (-one[1], one[0])), "last": max((day.isoformat() for _, _, day in rows), default="")}


def _papers(db: Session, key: str) -> dict:
    """The required documents the driver's hiring file does not have."""
    have = {kind for (kind,) in db.query(DriverDoc.kind).filter(DriverDoc.driver_key == key)}
    return {"n": len(have), "missing": [hiring.DOC_NAMES[kind] for kind in hiring.missing(have)]}


def _punch(db: Session, key: str) -> dict | None:
    """The first In and the last Out of today; None while nobody's punches of today have been copied from Truein."""
    everyone = attendance_today(db)
    return everyone.get(key, {}) if everyone else None


def _duties(db: Session, key: str, today: date) -> dict:
    """The driver's trips of today: how many, how many of them still to close, and their pick-up times."""
    trips = trips_of_driver(db, key, today)
    still = [trip for trip in trips if not trip["closed"] and not trip["platform"]]
    return {"n": len(trips), "open": len(still), "pickups": [trip["pickup_time"] for trip in still if trip["pickup_time"]]}


def driver_now(db: Session, rights: dict[str, str], truein_id: str, driver: DriverRow | None, today: date | None = None) -> dict:
    """Where the driver stands, whichever month is on show."""
    today, key = today or ist_today(), id_key(truein_id)
    rental = cash_pending.is_rental(driver) if driver else False

    def on_rent() -> dict | None:
        record = record_of(db, key)
        return {"why": "rent", "cab": record.vehicle_no} if record and record.vehicle_no else None

    return {"rental": rental, "with": _with(db, rights, today, of_driver(Gate.driver_id, truein_id), driver_is(truein_id), on_rent), **parts(db, rights, {
        "punch": ((), lambda: _punch(db, key)),
        "duties": (("mis.trips",), lambda: _duties(db, key, today)),
        "cash": (("ops.cash_pending",), lambda: cash_pending.standing(db, truein_id, rental)),
        "entries": (tuple(ENTRY_PAGES.values()), lambda: _entries(entries_of(db, rights, truein_id))),
        "challans": (("maint.challan",), lambda: _challans(challans_of(db, of_driver(Challan.driver_id, truein_id)))),
        "papers": (("hr.hiring",), lambda: _papers(db, key)),
        "jobs": (("maint.jobs",), lambda: _jobs(db, driver=truein_id)),
        "kit": (("ops.uniform_kit",), lambda: _kit(db, truein_id)),
    })}


def cab_now(db: Session, rights: dict[str, str], plate: str, today: date | None = None) -> dict:
    """Where the cab stands. The tracker's word and the documents are not here: the vehicle master's own page has read them."""
    today = today or ist_today()

    def on_rent() -> dict | None:
        record = db.query(Rental).filter(Rental.vehicle_no == plate).first()
        renter = drivers_by_id(get_driver_rows(db)).get(record.driver_key) if record else None
        return {"why": "rent", "cab": plate, "driver_id": renter.truein_id, "driver_name": renter.name} if renter else None

    return {"with": _with(db, rights, today, Gate.vehicle_no == plate, cab_is(plate), on_rent), **parts(db, rights, {
        "challans": (("maint.challan",), lambda: _challans(challans_of(db, Challan.vehicle_no == plate))),
        "jobs": (("maint.jobs",), lambda: _jobs(db, cab=plate)),
    })}
