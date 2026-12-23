"""One run of a scheduled job at a time (23 Dec 2026).

Why: the km job's first scheduled run (09:37 IST) and a run started by hand a minute earlier overlapped.
Both asked Intellicar for the same cabs -- double spending of a budgeted API -- and both tried to insert the
same (cab, day) rows; the second commit hit the primary key and the job answered 500.

How: a row a job in ``eee_taxi_job_runs``. Whoever claims it with one UPDATE runs; the claim lapses after
``lease`` so a run that died mid-way does not keep the next one out for ever. Every statement here is its
own short transaction, which is what makes it safe through Supavisor's transaction pooling, where a
session-level advisory lock would not be (the backend behind a session can change between transactions).
"""
from __future__ import annotations

import json
from datetime import timedelta

from sqlalchemy import or_, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import EeeTaxiJobRun as Run
from app.utils.clock import utcnow

DEFAULT_LEASE = timedelta(minutes=8)   # longer than any job's budget


def take(db: Session, name: str, lease: timedelta = DEFAULT_LEASE) -> bool:
    """Claim the job. False when another run holds it and its lease has not lapsed."""
    now = utcnow()
    claimed = db.execute(
        update(Run).where(Run.name == name, or_(Run.finished_at.isnot(None), Run.started_at < now - lease))
        .values(started_at=now, finished_at=None, note="")).rowcount
    if claimed:
        db.commit()
        return True
    db.rollback()
    if db.get(Run, name) is not None:
        return False                      # someone else is in the middle of it
    try:
        db.add(Run(name=name, started_at=now, note=""))
        db.commit()
        return True
    except IntegrityError:                # two first runs at once: the other one got there
        db.rollback()
        return False


def release(db: Session, name: str, note: object = "") -> None:
    """The run is over; ``note`` is what it did, or why it failed, kept for the status page."""
    text = note if isinstance(note, str) else json.dumps(note, default=str)
    db.execute(update(Run).where(Run.name == name).values(finished_at=utcnow(), note=text[:255]))
    db.commit()


def last_runs(db: Session) -> list[dict]:
    """Every job: when it last started and finished, and its note. For a status read, never a page."""
    return [{"name": run.name,
             "started_at": run.started_at.isoformat(timespec="seconds") + "Z" if run.started_at else None,
             "finished_at": run.finished_at.isoformat(timespec="seconds") + "Z" if run.finished_at else None,
             "running": run.finished_at is None, "note": run.note}
            for run in db.query(Run).order_by(Run.name)]
