"""Scheduled work, called by Vercel's cron (23 Dec 2026): the store stays fresh with nobody on a page.

Until this day every sync ran only when someone had a page open -- the Fleet page polled the trackers while
it was in front of someone, Truein's punches were read when a page asked for them -- so at 08:00 the fleet
read "No signal" on 63 of 90 cabs and Km today read 0 (the user: "km-today is always zero, why?"; "fix the
issue if we need scheduled syncs for driver attendance (truein) or vehicle master (Intellicar)").

The schedules are in ``vercel.json``; Vercel calls each path with ``Authorization: Bearer <CRON_SECRET>``
when that variable is set on the project, and nothing else may call these. There is no user behind a cron
call, so the router is included without the rights check, like Intellicar's push. Each call is one
function invocation and must finish inside it: every job here has a budget.

* ``/fleet-state`` every 10 minutes: the stalest cabs' positions and charge (20 seconds of Intellicar's
  "latest" calls, about 40 cabs, so each cab every 25 minutes or so), then words on the positions of a few
  standing cabs. Redundant the day Intellicar's push is switched on; harmless then, since a pushed cab is
  never due.
* ``/fleet-days`` every 2 hours: how far each cab has run today, cab by cab (``sync_today``: 12 of a cab's
  24 history calls a day), yesterday's final figure from the fleet-wide call, and the week-old trail pruned.
* ``/truein`` every 15 minutes: today's punches (at most every 10 minutes, as the pages already read them)
  and the driver master (at most every 30 minutes), so the gate, the home and the Day report are right
  before anyone opens them.
"""
import secrets

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import EeeTaxiDriverMaster
from app.services import eee_taxi_fleet as fleet
from app.services.eee_taxi_driver_sync import attendance_today, sync_if_stale

router = APIRouter(prefix="/api/cron", tags=["cron"])
STATE_BUDGET_SECONDS = 20.0
TODAY_BUDGET_SECONDS = 45.0


def _cron(authorization: str = Header(default="")) -> None:
    if not settings.cron_secret:
        raise HTTPException(503, "Cron is not set up on this server (CRON_SECRET).")
    token = authorization[len("Bearer "):] if authorization.startswith("Bearer ") else ""
    if not secrets.compare_digest(token.encode(), settings.cron_secret.encode()):
        raise HTTPException(401, "Wrong secret.")


@router.get("/fleet-state")
def fleet_state(_: None = Depends(_cron), db: Session = Depends(get_db, scope="function")):
    """Where the stalest cabs are, and words on the positions of a few standing ones."""
    refresh = fleet.refresh_state(db, budget_seconds=STATE_BUDGET_SECONDS)
    places = fleet.name_places(db) if not refresh.get("skipped") else {"named": 0, "failed": 0, "waiting": 0}
    return {"refresh": refresh, "places": places}


@router.get("/fleet-days")
def fleet_days(_: None = Depends(_cron), db: Session = Depends(get_db, scope="function")):
    """Today's running cab by cab, yesterday's final figure, the old trail pruned."""
    return {"today": fleet.sync_today(db, budget_seconds=TODAY_BUDGET_SECONDS), "days": fleet.sync_days(db),
            "pruned": fleet.prune(db)}


@router.get("/truein")
def truein(_: None = Depends(_cron), db: Session = Depends(get_db, scope="function")):
    """Today's punches and the driver master, each only when its own interval is up."""
    sync_if_stale(db)
    punched = attendance_today(db)
    stored = db.get(EeeTaxiDriverMaster, 1)
    return {"punched_in": len(punched),
            "attendance_at": stored.attendance_at.isoformat(timespec="seconds") + "Z" if stored and stored.attendance_at else None,
            "master_synced_at": stored.synced_at.isoformat(timespec="seconds") + "Z" if stored and stored.synced_at else None}
