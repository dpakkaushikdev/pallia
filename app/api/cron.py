"""Scheduled work, called by Vercel's cron (23 Dec 2026): the store stays fresh with nobody on a page.

Until this day every sync ran only when someone had a page open -- the Fleet page polled the trackers while
it was in front of someone, Truein's punches were read when a page asked for them -- so at 08:00 the fleet
read "No signal" on 63 of 90 cabs and Km today read 0 (the user: "km-today is always zero, why?"; "fix the
issue if we need scheduled syncs for driver attendance (truein) or vehicle master (Intellicar)").

The schedules are in ``vercel.json``; Vercel calls each path with ``Authorization: Bearer <CRON_SECRET>``
when that variable is set on the project, and nothing else may call these. There is no user behind a cron
call, so the router is included without the rights check, like Intellicar's push. Each call is one
function invocation and must finish inside it: every job here has a budget. **One run of a job at a time**
(``eee_taxi_jobs``): the schedule's run and one started by hand overlapped on the first morning, asked
Intellicar for the same cabs twice and collided on the same rows.

* ``/fleet-state`` every 10 minutes: the stalest cabs' positions and charge (50 seconds of Intellicar's
  "latest" calls, about 40 cabs, so each cab every 20 minutes or so), then words on the positions of a few
  standing cabs. Redundant the day Intellicar's push is switched on; harmless then, since a pushed cab is
  never due.
* ``/fleet-days`` every 2 hours: how far each cab has run today, cab by cab (``sync_today``: 12 of a cab's
  24 history calls a day), yesterday's final figure from the fleet-wide call, and the week-old trail pruned.
* ``/truein`` every 15 minutes: today's punches (at most every 10 minutes, as the pages already read them)
  and the driver master (at most every 30 minutes), so the gate, the home and the Day report are right
  before anyone opens them.
* ``/status``: when each job last ran and what it did, for whoever holds the secret.
"""
import secrets
from datetime import timedelta
from typing import Callable

from fastapi import APIRouter, Depends, Header, HTTPException
from loguru import logger
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import EeeTaxiDriverMaster
from app.services import eee_taxi_fleet as fleet
from app.services import eee_taxi_health as health
from app.services import eee_taxi_jobs as jobs
from app.services.eee_taxi_driver_sync import attendance_today, sync_if_stale

router = APIRouter(prefix="/api/cron", tags=["cron"])
# Measured on live, 23 Dec 2026: a cab costs about 1.2 s (its position and, every ten minutes, its charge),
# so 20 s reached 16 cabs and the fleet took an hour; 50 s reaches about 40, the fleet in twenty minutes.
# 29 Dec 2026 (the user: positions fresher than 20 to 25 minutes): three cabs asked at once, every 5 minutes,
# reach the whole fleet in about 40 s (90 positions and half the batteries at Intellicar's 2.5 calls a second).
STATE_BUDGET_SECONDS = 55.0
STATE_WORKERS = 3
PLACES_BUDGET_SECONDS = 55.0   # a run of words, its own job: at a second apart, about 40 cabs
PLACES_A_RUN = 45
TODAY_BUDGET_SECONDS = 45.0
LEASE = timedelta(minutes=8)   # longer than any job's budget: a run that died keeps the next out this long, no longer


def _cron(authorization: str = Header(default="")) -> None:
    if not settings.cron_secret:
        raise HTTPException(503, "Cron is not set up on this server (CRON_SECRET).")
    token = authorization[len("Bearer "):] if authorization.startswith("Bearer ") else ""
    if not secrets.compare_digest(token.encode(), settings.cron_secret.encode()):
        raise HTTPException(401, "Wrong secret.")


def _run(db: Session, name: str, work: Callable[[], dict]) -> dict:
    """One run of the job at a time; a failure is released with its reason and answered with it."""
    if not jobs.take(db, name, LEASE):
        return {"skipped": "another run of this job is in progress"}
    try:
        out = work()
    except Exception as exc:
        db.rollback()
        logger.exception("cron {} failed", name)
        jobs.release(db, name, f"failed: {exc}"[:255])
        raise HTTPException(500, f"{name} failed: {str(exc)[:160]}") from exc
    jobs.release(db, name, out)
    return out


@router.get("/fleet-state")
def fleet_state(_: None = Depends(_cron), db: Session = Depends(get_db, scope="function")):
    """Where every cab is, the stalest first (every 5 minutes; its words are the fleet-places job's)."""
    return _run(db, "fleet-state", lambda: {"refresh": fleet.refresh_state(db, budget_seconds=STATE_BUDGET_SECONDS, workers=STATE_WORKERS)})


@router.get("/fleet-places")
def fleet_places(_: None = Depends(_cron), db: Session = Depends(get_db, scope="function")):
    """Words on the positions that have none (every 5 minutes, about 40 a run, a second apart as Nominatim asks)."""
    return _run(db, "fleet-places", lambda: {"places": fleet.name_places(db, most=PLACES_A_RUN, budget_seconds=PLACES_BUDGET_SECONDS)})


@router.get("/fleet-days")
def fleet_days(_: None = Depends(_cron), db: Session = Depends(get_db, scope="function")):
    """Today's running cab by cab, yesterday's final figure, the old trail pruned."""
    return _run(db, "fleet-days", lambda: {"today": fleet.sync_today(db, budget_seconds=TODAY_BUDGET_SECONDS),
                                           "days": fleet.sync_days(db), "pruned": fleet.prune(db)})


@router.get("/truein")
def truein(_: None = Depends(_cron), db: Session = Depends(get_db, scope="function")):
    """Today's punches and the driver master, each only when its own interval is up."""
    def work():
        sync_if_stale(db)
        punched = attendance_today(db, refresh=True)   # the one caller that asks Truein; every page reads the copy
        stored = db.get(EeeTaxiDriverMaster, 1)
        return {"punched_in": len(punched),
                "attendance_at": stored.attendance_at.isoformat(timespec="seconds") + "Z" if stored and stored.attendance_at else None,
                "master_synced_at": stored.synced_at.isoformat(timespec="seconds") + "Z" if stored and stored.synced_at else None}
    return _run(db, "truein", work)


@router.get("/health")
def health_check(_: None = Depends(_cron), db: Session = Depends(get_db, scope="function")):
    """Every 5 minutes: stuck database sessions, one account flooding, server errors -- each told to the admins
    through the bell the first time it is seen; and the request log pruned (app/services/eee_taxi_health.py)."""
    return _run(db, "health", lambda: health.check(db))


@router.get("/status")
def status(_: None = Depends(_cron), db: Session = Depends(get_db, scope="function")):
    """When each job last ran and what it did."""
    return {"runs": jobs.last_runs(db)}
