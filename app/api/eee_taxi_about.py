"""The card a driver's name or a cab's number opens, on any page (Q-14, 25 Dec 2026): ``app.services.eee_taxi_about``.

Both are OPEN in ``_RULES``, as the home's figures are: they belong to no page, and what each user gets is decided inside,
page by page.
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.services import eee_taxi_about as about
from app.services import eee_user_groups
from app.services.auth import require_permission
from app.services.eee_taxi_cost_centres import normalize_vehicle_no
from app.services.eee_taxi_mis import id_key

router = APIRouter(prefix="/api/eee-taxi/about", tags=["eee-taxi"])
_eee_user = require_permission("eee_taxi")


@router.get("/driver")
def driver(truein_id: str = Query(alias="id", max_length=40), user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """One driver, by the Truein ID (a query and not a part of the address, as the ID has slashes)."""
    if not id_key(truein_id):
        raise HTTPException(404, "That is no Driver ID.")
    return about.driver_card(db, eee_user_groups.rights_for(db, user), truein_id)


@router.get("/cab")
def cab(number: str = Query(alias="no", max_length=20), user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    if not normalize_vehicle_no(number):
        raise HTTPException(404, "That is no cab number.")
    return about.cab_card(db, eee_user_groups.rights_for(db, user), number)
