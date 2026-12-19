"""The home screen's figures (UI-6, 19 Dec 2026): one read a sign-in, rights-filtered.

``GET /api/eee-taxi/home/summary``. The work is in ``app.services.eee_taxi_home_summary``; this only hands
it the user's rights. It is OPEN in ``_RULES`` because it has no page of its own: the figures a user gets
are decided inside, page by page, so the endpoint can refuse nobody who may see any page at all.
"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.services import eee_taxi_home_summary as home
from app.services import eee_user_groups
from app.services.auth import require_permission

router = APIRouter(prefix="/api/eee-taxi/home", tags=["eee-taxi"])
_eee_user = require_permission("eee_taxi")


@router.get("/summary")
def summary(user: User = Depends(_eee_user), db: Session = Depends(get_db)):
    return home.summary(db, eee_user_groups.rights_for(db, user))
