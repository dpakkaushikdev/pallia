"""The home screen's figures (UI-6, 19 Dec 2026): one read a sign-in, rights-filtered.

``GET /api/eee-taxi/home/summary``, and ``GET /api/eee-taxi/home/period`` for the Control room's period
chips (22 Dec 2026). The work is in ``app.services.eee_taxi_home_summary``; this only hands it the user's
rights. Both are OPEN in ``_RULES`` because they have no page of their own: the figures a user gets are
decided inside, page by page, so the endpoint can refuse nobody who may see any page at all.
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.services import eee_taxi_home_summary as home
from app.services import eee_user_groups
from app.services.auth import require_permission

router = APIRouter(prefix="/api/eee-taxi/home", tags=["eee-taxi"])
_eee_user = require_permission("eee_taxi")


@router.get("/summary")
def summary(user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    return home.summary(db, eee_user_groups.rights_for(db, user))


@router.get("/period")
def period(period: str = home.DEFAULT_PERIOD, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """One period chip of the Control room (22 Dec 2026). The chip the home opens on rides with
    ``/summary``, so this is asked only when someone presses another one, and the browser keeps each
    answer for the visit. A user who may not see MIS Trips gets an empty reply rather than a refusal:
    the chips are not drawn for them at all."""
    if period not in home.PERIODS:
        raise HTTPException(status_code=400, detail=f"Period must be one of {', '.join(home.PERIODS)}.")
    return home.period_block(db, eee_user_groups.rights_for(db, user), period)
