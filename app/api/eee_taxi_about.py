"""One driver's or one cab's dashboard, on the Overview of its master: ``app.services.eee_taxi_about`` has what stands now and
``app.services.eee_taxi_about_month`` the year and a month.

Whoever sees the master may open it; what is on it is decided inside, page by page. The first request has the month still
running; pressing another month asks for that month alone. The attendance and the pay come from Truein and so by themselves.
"""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.services import eee_taxi_about as about
from app.services import eee_taxi_about_month as months
from app.services import eee_user_groups
from app.services.auth import require_permission
from app.services.eee_taxi_business import month_start
from app.services.eee_taxi_cost_centres import normalize_vehicle_no
from app.services.eee_taxi_driver_entries import drivers_by_id
from app.services.eee_taxi_drivers import DriverRow, get_driver_rows
from app.services.eee_taxi_mis import id_key
from app.services.eee_taxi_mis_query import ist_today
from app.services.eee_taxi_vehicles import get_vehicle_rows

router = APIRouter(prefix="/api/eee-taxi/about", tags=["eee-taxi"])
_eee_user = require_permission("eee_taxi")


def _who(db: Session, truein_id: str) -> tuple[str, DriverRow | None]:
    """The driver as the master spells the ID, and their row; none for somebody the master does not know."""
    key = id_key(truein_id)
    if not key:
        raise HTTPException(404, "That is no Driver ID.")
    row = drivers_by_id(get_driver_rows(db)).get(key)
    return (row.truein_id if row else truein_id.strip()), row


def _plate(number: str) -> str:
    plate = normalize_vehicle_no(number)
    if not plate:
        raise HTTPException(404, "That is no cab number.")
    return plate


def _month(text: str, today: date) -> date:
    try:
        first = month_start(text)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if first > today:
        raise HTTPException(400, "That month has not begun.")
    return first


@router.get("/driver")
def driver(truein_id: str = Query(alias="id", max_length=40), user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """One driver, by the Truein ID (a query and not a part of the address, as the ID has slashes)."""
    found, row = _who(db, truein_id)
    rights, today = eee_user_groups.rights_for(db, user), ist_today()
    return {"id": found, "known": row is not None, "now": about.driver_now(db, rights, found, row, today),
            "year": about.read(db, "year", lambda: months.driver_year(db, found, today), []),
            "month": months.driver_month(db, rights, found, today.replace(day=1), today)}


@router.get("/driver/month")
def driver_month(truein_id: str = Query(alias="id", max_length=40), month: str = Query(max_length=7), user: User = Depends(_eee_user),
                 db: Session = Depends(get_db, scope="function")):
    found, _ = _who(db, truein_id)
    today = ist_today()
    return months.driver_month(db, eee_user_groups.rights_for(db, user), found, _month(month, today), today)


@router.get("/driver/attendance")
def driver_attendance(truein_id: str = Query(alias="id", max_length=40), month: str = Query(max_length=7), user: User = Depends(_eee_user),
                      db: Session = Depends(get_db, scope="function")):
    """The attendance and the pay of a month, from Truein."""
    _, row = _who(db, truein_id)
    if row is None:
        raise HTTPException(404, "This driver is not in the driver master.")
    today = ist_today()
    return months.driver_attendance(db, eee_user_groups.rights_for(db, user), row, _month(month, today), today)


@router.get("/cab")
def cab(number: str = Query(alias="no", max_length=20), user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """One cab. One that is not in the master (sold since) has its old trips and challans all the same."""
    plate, today = _plate(number), ist_today()
    rights = eee_user_groups.rights_for(db, user)
    known = any(normalize_vehicle_no(row.vehicle_no) == plate for row in get_vehicle_rows(db))
    return {"id": plate, "known": known, "now": about.cab_now(db, rights, plate, today),
            "year": about.read(db, "year", lambda: months.cab_year(db, plate, today), []),
            "month": months.cab_month(db, rights, plate, today.replace(day=1), today)}


@router.get("/cab/month")
def cab_month(number: str = Query(alias="no", max_length=20), month: str = Query(max_length=7), user: User = Depends(_eee_user),
              db: Session = Depends(get_db, scope="function")):
    plate, today = _plate(number), ist_today()
    return months.cab_month(db, eee_user_groups.rights_for(db, user), plate, _month(month, today), today)
