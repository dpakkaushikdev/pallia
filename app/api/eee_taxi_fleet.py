"""The Fleet page (EEE-Taxi -> Operations -> Fleet; ``app.services.eee_taxi_fleet``), and Intellicar's data push.

``router`` is behind the user's rights like every EEE-Taxi router (See on ops.fleet is enough for all of it:
a refresh or a sync writes only what Intellicar says). ``push_router`` has no user behind it: Intellicar calls
it with the shared secret in ``X-Intellicar-Secret``, and it is included without the rights check.
"""
import secrets
from datetime import date

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import User
from app.services import eee_taxi_fleet as fleet
from app.services.eee_taxi_mis_query import ist_today
from app.services import intellicar
from app.services.auth import require_permission

router = APIRouter(prefix="/api/eee-taxi/fleet", tags=["eee-taxi"])
push_router = APIRouter(prefix="/api/intellicar", tags=["eee-taxi"])
_eee_user = require_permission("eee_taxi")
MAX_BUDGET_SECONDS = 20.0


@router.get("")
def read(_: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """Every cab as the store has it. Nothing is asked of Intellicar here: /refresh does that."""
    return fleet.page(db)


@router.get("/refresh")
def refresh(budget: float = 8.0, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """Ask Intellicar where the stalest cabs are, within the budget, then the page as it stands."""
    done = fleet.refresh_state(db, budget_seconds=max(1.0, min(budget, MAX_BUDGET_SECONDS)))
    return {**fleet.page(db), "refresh": done}


@router.get("/sync")
def sync(_: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """Yesterday's running for the fleet (one call, once the day is over), a few cabs' running today (the cron
    does the rest; see app/api/cron.py), and the week-old trail pruned."""
    return {**fleet.sync_days(db), "today": fleet.sync_today(db, budget_seconds=6.0), "pruned": fleet.prune(db)}


@router.get("/trail")
def trail(vehicle_no: str, day: str = "", _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """A cab's trail on a day: from the store, else read from Intellicar once and kept."""
    try:
        when = date.fromisoformat(day) if day else ist_today()
    except ValueError:
        raise HTTPException(400, "Give the day as YYYY-MM-DD.") from None
    if when > ist_today():
        raise HTTPException(400, "That day has not come yet.")
    if not fleet.plate(vehicle_no):
        raise HTTPException(400, "Which cab?")
    try:
        return fleet.trail(db, vehicle_no, when)
    except intellicar.IntellicarError as exc:
        raise HTTPException(502, str(exc)) from exc


@push_router.post("/push")
async def push(request: Request, x_intellicar_secret: str = Header(default=""), db: Session = Depends(get_db, scope="function")):
    """Intellicar's data push (https://docs.intellicar.in/data-push-pipline): a batch of GPS and CAN records."""
    if not settings.intellicar_push_secret:
        raise HTTPException(503, "The push is not set up on this server (INTELLICAR_PUSH_SECRET).")
    if not secrets.compare_digest(x_intellicar_secret.encode(), settings.intellicar_push_secret.encode()):
        raise HTTPException(401, "Wrong secret.")
    try:
        payload = await request.json()
    except ValueError:
        raise HTTPException(400, "The body is not JSON.") from None
    return fleet.push(db, payload)
