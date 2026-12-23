"""The Masters page's dashboards (the user, 18 Dec 2026): one read of what each master is used for this month
(``app.services.eee_taxi_masters_summary``). See on any master lets a user read it (app/services/eee_rights.py)."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.services import eee_taxi_masters_summary as masters
from app.services.auth import require_permission

router = APIRouter(prefix="/api/eee-taxi/masters", tags=["eee-taxi"])
_eee_user = require_permission("eee_taxi")


@router.get("/summary")
def summary(_: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    return masters.summary(db)
