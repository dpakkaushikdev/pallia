"""The vehicle master's Overview: the fleet as it stands, in one read (the user, 22 Dec 2026).

"not happy with the vehicle dashboard it should be detailed like home dashboard". The page already has
every cab's row, its documents and its live picture from the fleet store; what it lacked was the
figures that live on other pages -- how far each cab ran this month, what it earned, the challans
against it, the job card it is on -- and whether it is standing at the hub. This gathers those, one
grouped query each, so the Overview can rank cabs and point at the ones that need someone.

Two rules carried over from the home summary (``eee_taxi_home_summary``):

* **Rights-filtered, page by page.** A figure from a page the user may not see is not read and is
  absent from the reply, so the browser can tell "no right" from "nothing to show".
* **No figure fails the page** (``_safe``): a broken aggregate costs its own card.

A master has no date filters (the user, 19 Dec 2026): the only period here is *this month to date*,
fixed, because "which cabs earn" and "which cabs ran" mean nothing without one.

**IN/OUT is the guard's gate alone** (the user, 22 Dec 2026: "it is never going to be hand typed ... if
there is no entry in guard table the vehicle is IN, if there is a single OUT entry the status shows as
OUT"). ``out_now`` is that rule; the master's stored ``availability`` field is no longer read for it.
"""
from __future__ import annotations

from datetime import date

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import EeeTaxiBranch as Branch
from app.models import EeeTaxiBranchSpot as Spot
from app.models import EeeTaxiChallan as Challan
from app.models import EeeTaxiGateEntry as Gate
from app.models import EeeTaxiJobCard as Job
from app.models import EeeTaxiMisTrip as Trip
from app.models import EeeTaxiVehicleDay as Day
from app.models import EeeTaxiVehicleState as State
from app.services.eee_taxi_app_attendance import distance_m
from app.services.eee_taxi_driver_entries import now_ist
from app.services.eee_taxi_home_summary import _safe, _sees
from app.services.eee_taxi_mis_query import _amount, is_income, ist_today
from app.services.eee_taxi_mis_query import field as trip_field

OUT = "out"


# ---- IN/OUT, by the gate ----

def out_now(db: Session) -> dict[str, dict]:
    """The cabs the guard has taken OUT and not yet brought IN, by plate: the driver and how long."""
    now = now_ist()
    out = {}
    for plate, out_at, driver in db.query(Gate.vehicle_no, Gate.out_at, Gate.driver_name).filter(Gate.status == OUT):
        hours = round((now - out_at).total_seconds() / 3600, 1) if out_at else None
        out[plate] = {"since": out_at.isoformat(timespec="minutes") if out_at else None,
                      "driver": driver or "", "hours": hours}
    return out


# ---- the month's figures, by cab ----

def _km(db: Session, first: date, last: date) -> dict[str, dict]:
    """How far each cab ran this month and on how many days, from the fleet's own day table."""
    rows = (db.query(Day.vehicle_no, func.sum(Day.distance_km), func.count(Day.day))
            .filter(Day.day >= first, Day.day <= last, Day.distance_km > 0).group_by(Day.vehicle_no).all())
    return {plate: {"km": round(float(km or 0), 1), "days": int(days or 0)} for plate, km, days in rows}


def _revenue(db: Session, first: date, last: date) -> dict[str, dict]:
    """What each of our cabs earned this month: the MIS trip fare by cab number, hired plates and runs to the workshop left out."""
    plate = func.upper(func.replace(trip_field("cab_no"), " ", "")).label("plate")
    rows = (db.query(plate, _amount("trip_fare"), func.count(Trip.id))
            .filter(Trip.trip_date >= first, Trip.trip_date <= last, is_income(),
                    func.lower(trip_field("hired")) != "yes", trip_field("cab_no") != "")
            .group_by("plate").all())
    return {found: {"fare": round(float(fare or 0)), "trips": int(trips or 0)} for found, fare, trips in rows if found}


def _challans(db: Session) -> dict[str, dict]:
    """Unpaid challans by cab: how many and the penalty they add up to."""
    rows = (db.query(Challan.vehicle_no, func.count(Challan.id), func.coalesce(func.sum(Challan.amount), 0))
            .filter(Challan.paid.is_(False)).group_by(Challan.vehicle_no).all())
    return {plate: {"n": int(n), "amount": int(amount or 0)} for plate, n, amount in rows}


def _jobs(db: Session) -> dict[str, dict]:
    """Job cards not yet closed, by cab."""
    rows = (db.query(Job.vehicle_no, func.count(Job.id), func.max(Job.number))
            .filter(Job.closed_at.is_(None)).group_by(Job.vehicle_no).all())
    return {plate: {"n": int(n), "number": number or ""} for plate, n, number in rows}


def _hub(db: Session) -> dict:
    """Which cabs are standing inside a branch's geofence, by the tracker's last position."""
    spots = [(spot.lat, spot.lng, spot.radius_m) for spot in
             db.query(Spot).join(Branch, Branch.id == Spot.branch_id).filter(Branch.active.is_(True)).all()]
    if not spots:
        return {"spots": 0, "at_hub": []}
    at_hub = []
    for plate, lat, lng in db.query(State.vehicle_no, State.lat, State.lng).filter(State.lat.isnot(None), State.lng.isnot(None)):
        if any(distance_m(lat, lng, s_lat, s_lng) <= radius for s_lat, s_lng, radius in spots):
            at_hub.append(plate)
    return {"spots": len(spots), "at_hub": sorted(at_hub)}


def overview(db: Session, rights: dict[str, str], today: date | None = None) -> dict:
    """Everything the Overview needs beyond the master's own read, rights-filtered."""
    today = today or ist_today()
    first = today.replace(day=1)
    out = {"month": {"first": first.isoformat(), "last": today.isoformat(), "label": today.strftime("%B %Y")},
           "km": _safe("km by cab", lambda: _km(db, first, today), {}),
           "hub": _safe("cabs at the hub", lambda: _hub(db), {"spots": 0, "at_hub": []}),
           "out": _safe("cabs out of the hub", lambda: out_now(db), {})}
    if _sees(rights, "mis.trips"):
        out["revenue"] = _safe("revenue by cab", lambda: _revenue(db, first, today), {})
    if _sees(rights, "maint.challan"):
        out["challans"] = _safe("challans by cab", lambda: _challans(db), {})
    if _sees(rights, "maint.jobs"):
        out["jobs"] = _safe("job cards by cab", lambda: _jobs(db), {})
    return out
