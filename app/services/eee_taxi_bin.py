"""The recycle bin: a deleted row is kept whole for thirty days and can be put back (22 Dec 2026).

A dispatcher deleted two MIS trips by mistake on 22 Dec 2026 and there was no way to get them back: the
delete was a hard ``DELETE`` and nothing anywhere held the row. The request log said who and when and not
one field of what. This is the fix.

**Why a bin table and not a ``deleted_at`` flag on the row.** A flag is the usual answer and it is the
wrong one here: every read of ``eee_taxi_mis_trips`` would have to learn to say ``AND deleted_at IS
NULL`` -- the MIS list, the summary and the column values, the Day report, Driver Revenue, the home
dashboard, ``fare_by_driver`` behind the salary sheet, cash pending, the duplicate check. One query that
forgot would quietly put a deleted trip back into somebody's pay. A bin table is strictly additive:
nothing that reads trips today changes at all, and a row in the bin is a row that is really gone.

The payload is the whole database row as JSON, so a restore is exact -- the same id, the same
``created_at``, the same ``created_by``. Restoring with the original id also makes a restore idempotent:
a row that is already back is skipped, not doubled.

``kind`` is here so the next page that needs a bin (a cash collection, a debit credit entry) uses this one
rather than growing a second.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from loguru import logger
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import EeeTaxiDeletedRow, EeeTaxiMisTrip
from app.utils.clock import utcnow

MIS_TRIP = "mis_trip"
KEEP_DAYS = 30          # how long a deleted row stays recoverable
# The day the bin was built. Nothing before it was kept, and the pop-up says so rather than letting
# "nothing has been deleted in the last 30 days" read as "nothing was ever deleted" (the user, 22 Dec
# 2026). The sentence drops itself once the bin is older than it keeps.
STARTED_ON = date(2026, 12, 22)
LIST_DAYS = 30
MOST = 100              # the bin never lists more than this
# What the bin's table shows of a trip. The whole row is kept for the restore; these are the fields
# a person needs to recognise the booking and pick the right one.
SHOWN = ("date", "pickup_time", "company_name", "route_no", "guest_name", "cab_no", "driver_name",
         "driver_id", "pickup_zone", "pickup_address", "drop_zone", "drop_location", "total_kms",
         "trip_fare", "trip_duration", "remarks")


def _plain(value):
    """A column as JSON keeps: dates and times as text, everything else as it is."""
    return value.isoformat() if isinstance(value, (datetime, date)) else value


def _trip_payload(row: EeeTaxiMisTrip) -> dict:
    return {column.name: _plain(getattr(row, column.name)) for column in EeeTaxiMisTrip.__table__.columns}


def _trip_label(row: EeeTaxiMisTrip) -> str:
    """One line a person recognises: the day, the client, the pick-up and the guest."""
    data = row.data or {}
    parts = [str(row.trip_date), row.company_name or "(no client)"]
    for key in ("pickup_time", "guest_name", "cab_no", "driver_name"):
        if data.get(key):
            parts.append(str(data[key]))
    return " · ".join(parts)[:240]


def put_trips(db: Session, rows: list[EeeTaxiMisTrip], who: str, commit: bool = False) -> int:
    """Copy these trips into the bin before they are deleted. Called inside the delete's own transaction,
    so a trip is never deleted without its copy: if this raises, the delete rolls back with it."""
    for row in rows:
        db.add(EeeTaxiDeletedRow(kind=MIS_TRIP, row_id=row.id, label=_trip_label(row),
                                 payload=_trip_payload(row), deleted_by=who))
    if commit:
        db.commit()
    return len(rows)


def listing(db: Session, kind: str = MIS_TRIP, days: int = LIST_DAYS) -> list[dict]:
    """What is still in the bin: newest first, **a trip that has been put back is not in it** (the user,
    22 Dec 2026: "make sure once restored this wont show in bin again"). The row stays in the table as the
    record of what happened; it simply leaves the bin. A row whose trip is live again for any other
    reason is left out too, so the bin only ever offers what is really missing.

    Each row carries the trip's own fields, because the bin is a table a person reads and picks from, not
    a list of labels."""
    since = utcnow() - timedelta(days=days)
    rows = (db.query(EeeTaxiDeletedRow)
            .filter(EeeTaxiDeletedRow.kind == kind, EeeTaxiDeletedRow.deleted_at >= since,
                    EeeTaxiDeletedRow.restored_at.is_(None))
            .order_by(EeeTaxiDeletedRow.deleted_at.desc()).limit(MOST).all())
    live = set()
    ids = [row.row_id for row in rows]
    if ids:
        live = {one for (one,) in db.query(EeeTaxiMisTrip.id).filter(EeeTaxiMisTrip.id.in_(ids))}
    out = []
    for row in rows:
        if row.row_id in live:
            continue
        data = (row.payload or {}).get("data") or {}
        out.append({"id": row.id, "row_id": row.row_id, "label": row.label,
                    "deleted_by": row.deleted_by, "deleted_at": row.deleted_at.isoformat() + "Z",
                    "trip": {key: data.get(key, "") for key in SHOWN}})
    return out


def waiting(db: Session, kind: str = MIS_TRIP, days: int = LIST_DAYS) -> int:
    """How many rows the bin is holding. One indexed count on a small table, so it rides with the trip
    list rather than costing a request of its own, and is right again the moment the list reloads."""
    since = utcnow() - timedelta(days=days)
    # A trip that is live again for any other reason is not in the list, so it is not in the count either.
    back = db.query(EeeTaxiMisTrip.id).filter(EeeTaxiMisTrip.id == EeeTaxiDeletedRow.row_id).exists()
    return (db.query(func.count(EeeTaxiDeletedRow.id))
            .filter(EeeTaxiDeletedRow.kind == kind, EeeTaxiDeletedRow.deleted_at >= since,
                    EeeTaxiDeletedRow.restored_at.is_(None), ~back).scalar() or 0)


def restore_trips(db: Session, bin_ids: list[str], who: str) -> dict:
    """Put these trips back, with their own ids, so nothing that pointed at them is confused and a second
    restore of the same row does nothing. Returns what happened, row by row."""
    rows = db.query(EeeTaxiDeletedRow).filter(EeeTaxiDeletedRow.id.in_(bin_ids),
                                              EeeTaxiDeletedRow.kind == MIS_TRIP).all()
    from app.services.eee_taxi_mis import MisTrip
    from app.services.eee_taxi_mis_platforms import find_platform_day

    back, already, failed, taken = 0, 0, [], []
    live = {one for (one,) in db.query(EeeTaxiMisTrip.id).filter(
        EeeTaxiMisTrip.id.in_([row.row_id for row in rows]))} if rows else set()
    for row in rows:
        if row.row_id in live:
            already += 1
            continue
        try:
            values = _trip_from(row.payload or {})
            # Uber and Rapido are one row a driver a day: a day uploaded or typed again since the delete stands,
            # and the old row stays in the bin, or the driver's revenue of that day would count twice.
            if find_platform_day(db, MisTrip(**(values.get("data") or {}))):
                taken.append(row.label or row.row_id)
                continue
            db.add(EeeTaxiMisTrip(**values))
            row.restored_at, row.restored_by = utcnow(), who
            db.flush()                  # the next row of the same driver and day must see this one
            back += 1
        except Exception as error:      # noqa: BLE001 - one row that cannot be read must not stop the rest
            logger.warning(f"bin: {row.row_id} could not be restored ({error})")
            failed.append(row.label or row.row_id)
    db.commit()
    return {"restored": back, "already_there": already, "failed": failed, "taken": taken}


def _trip_from(payload: dict) -> dict:
    """A payload back into the trip's own columns. Dates and times come back from their text."""
    out: dict = {}
    for column in EeeTaxiMisTrip.__table__.columns:
        if column.name not in payload:
            continue
        value = payload[column.name]
        kind = column.type.__class__.__name__
        if isinstance(value, str) and kind == "Date":
            value = date.fromisoformat(value)
        elif isinstance(value, str) and kind == "DateTime":
            value = datetime.fromisoformat(value)
        out[column.name] = value
    return out


def prune(db: Session, commit: bool = True) -> int:
    """Thirty days is the promise; older rows go. Called when the bin is opened, so nothing schedules it."""
    gone = (db.query(EeeTaxiDeletedRow)
            .filter(EeeTaxiDeletedRow.deleted_at < utcnow() - timedelta(days=KEEP_DAYS))
            .delete(synchronize_session=False))
    if commit and gone:
        db.commit()
    return gone
