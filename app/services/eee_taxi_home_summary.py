"""UI-6, 19 Dec 2026: the figures the home screen puts on its module cards, in one read a sign-in.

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

from datetime import date
from typing import Callable

from loguru import logger
from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.models import EeeTaxiBranchExpense as Expense
from app.models import EeeTaxiChallan as Challan
from app.models import EeeTaxiDriverEntry as Entry
from app.models import EeeTaxiDriverMaster, EeeTaxiGateEntry, EeeTaxiInvoice, EeeTaxiVehicleMaster
from app.models import EeeTaxiKhataEntry as Khata
from app.models import EeeTaxiMisTrip as Trip
from app.models import EeeTaxiSalaryMonth as SalaryMonth
from app.services.eee_taxi_driver_entries import CASH, DEBIT
from app.services.eee_taxi_khata import IN as KHATA_IN
from app.services.eee_taxi_mis_query import _amount, _is_platform, ist_today
from app.services.eee_taxi_salary_months import SUBMITTED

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
    return {key: value for key, value in out.items() if value is not None}


def _mis(db: Session, rights: dict[str, str], today: date) -> dict:
    """The month so far: the corporate trips and their Trip Fare. Uber and Rapido are days, not trips, and
    are left out, as the MIS dashboard's own Corp figures leave them out."""
    if not _sees(rights, "mis.trips"):
        return {}

    def month() -> dict:
        trips, fare = (db.query(func.count(Trip.id), _amount("trip_fare"))
                       .filter(Trip.trip_date >= today.replace(day=1), Trip.trip_date <= today, ~_is_platform())
                       .one())
        return {"trips": trips, "fare": round(float(fare or 0))}

    return _safe("MIS month", month, {})


def _billing(db: Session, rights: dict[str, str]) -> dict:
    if not _sees(rights, "billing.invoices"):
        return {}

    def by_status() -> dict:
        rows = db.query(EeeTaxiInvoice.status, func.count(EeeTaxiInvoice.id)).group_by(EeeTaxiInvoice.status).all()
        counts = {getattr(status, "value", status): n for status, n in rows}
        return {"waiting": sum(counts.get(one, 0) for one in WAITING),
                "done": counts.get("done", 0), "failed": counts.get("failed", 0)}

    return _safe("invoices", by_status, {})


def _maintenance(db: Session, rights: dict[str, str]) -> dict:
    if not _sees(rights, "maint.challan"):
        return {}

    def unpaid() -> dict:
        n, amount = (db.query(func.count(Challan.id), func.coalesce(func.sum(Challan.amount), 0))
                     .filter(Challan.paid.is_(False)).one())
        return {"unpaid": n, "penalty": int(amount or 0)}

    return _safe("challans", unpaid, {})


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
        "maint": _maintenance(db, rights),
        "hr": _hr(db, rights),
        "masters": _masters(db, rights),
        "accounts": _accounts(db, rights),
    }
    return {"month": today.isoformat()[:7], **{key: value for key, value in blocks.items() if value}}
