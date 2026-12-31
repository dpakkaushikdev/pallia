"""The hub gate: a cab goes OUT with a driver and comes back IN (EEE-Taxi -> Operations -> IN/OUT; the user,
18 Dec 2026, from AppSheet's "Trip Allocation").

The guard's rules, in the user's words: "if the driver has punched IN on attendance he will show up in dropdown
list and vehicle if not already out of the hub on any other trip then will show in dropdown once both are select
then guard will make other entries for out. when vehicle will return the guard will IN that entry again click
pics and make the reading etc entries."

* ``lookups``: the cabs of the vehicle master that are not out, and the drivers who have punched in today on
  Truein (``attendance_today``) and are not out. Without Truein's attendance every Active driver is offered, and
  the page says so: the gate must not stop because Truein is down (my reading).
* ``take_out``: the entry, with the tracker's odometer and charge of the moment from the fleet store
  (``eee_taxi_fleet``, Intellicar) beside what the guard reads, a checklist and the photos (the API keeps those).
* ``bring_in``: the same entry, back; the readings, the checklist and the photos of the way in.
* The page shows the last ``DAYS`` days and whatever is still out (the user: "we dont need the old data here so
  just take last 2 days data only").

Times are India's (``now_ist``), as the guard reads them and as AppSheet kept them.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.models import EeeTaxiGateEntry as Entry
from app.models import EeeTaxiGateFile as Photo
from app.models import EeeTaxiVehicleState as State
from app.services.eee_taxi_cost_centres import normalize_vehicle_no
from app.services.eee_taxi_driver_entries import now_ist
from app.services.eee_taxi_driver_sync import attendance_today
from app.services.eee_taxi_drivers import DriverRow, get_driver_rows
from app.services.eee_taxi_files import thumb_version
from app.services.eee_taxi_hiring import photo_ids
from app.services.eee_taxi_mis import id_key
from app.services.eee_taxi_vehicles import get_vehicle_rows, set_availability
from app.services.truein import is_configured
from app.utils.clock import utcnow

OUT, IN = "out", "in"
PHASES = (OUT, IN)
# AppSheet's checklist, the same on the way out and the way in.
CHECKS = (("documents", "Documents"), ("fastag", "Fastag"), ("wiper_water", "Car wiper / water"),
          ("cleanliness", "Vehicle cleanliness"), ("charger", "Vehicle charger"), ("sanitizer", "Sanitizer"),
          ("water_bottles", "Water bottles"), ("tissue_box", "Tissue box"), ("first_aid", "First aid kit"),
          ("fire_extinguisher", "Fire extinguisher"), ("music_system", "Music system"), ("jack_rod", "Jack rod"),
          ("tyre_pressure", "Tyre pressure"), ("spare_tyre", "Spare tyre"))
CHECK_KEYS = tuple(key for key, _ in CHECKS)
SIDES = (("front", "Front side"), ("left", "Left side"), ("right", "Right side"), ("back", "Back side"),
         ("front_inside", "Front inside"), ("back_inside", "Back inside"))
PHOTOS = {OUT: SIDES + (("dress", "Driver dress"),), IN: SIDES}
DAYS = 2                       # the page's window; what is still out shows whatever its day
FRESH = timedelta(hours=2)     # a tracker reading older than this is not written down as the moment's
MAX_KMS = 2_000_000


class GateOut(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    vehicle_no: str = Field(min_length=1, max_length=20)
    driver_id: str = Field(min_length=1, max_length=40)
    kms_manual: Optional[float] = Field(default=None, ge=0, le=MAX_KMS)
    soc_manual: Optional[int] = Field(default=None, ge=0, le=100)
    checks: dict[str, bool] = Field(default_factory=dict)
    remarks: str = Field(default="", max_length=300)


class GateIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kms_manual: Optional[float] = Field(default=None, ge=0, le=MAX_KMS)
    soc_manual: Optional[int] = Field(default=None, ge=0, le=100)
    checks: dict[str, bool] = Field(default_factory=dict)
    remarks: str = Field(default="", max_length=300)


class GateFix(BaseModel):
    """A correction by someone with Edit on the page: the readings, the checklist and the remarks of either way."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kms_out_manual: Optional[float] = Field(default=None, ge=0, le=MAX_KMS)
    soc_out_manual: Optional[int] = Field(default=None, ge=0, le=100)
    kms_in_manual: Optional[float] = Field(default=None, ge=0, le=MAX_KMS)
    soc_in_manual: Optional[int] = Field(default=None, ge=0, le=100)
    checks_out: Optional[dict[str, bool]] = None
    checks_in: Optional[dict[str, bool]] = None
    remarks_out: Optional[str] = Field(default=None, max_length=300)
    remarks_in: Optional[str] = Field(default=None, max_length=300)


def checklist(given: dict | None) -> dict[str, bool]:
    """Every item of the checklist; one not sent counts as fine (AppSheet's rows are nearly all True)."""
    given = given or {}
    return {key: bool(given.get(key, True)) for key in CHECK_KEYS}


def reading(db: Session, vehicle_no: str, now: datetime | None = None) -> tuple[float | None, int | None]:
    """The tracker's odometer and charge of the moment, from the fleet store; None when it has not reported lately."""
    state = db.get(State, vehicle_no)
    now = now or utcnow()
    if state is None or state.can_at is None or now - state.can_at > FRESH:
        return None, None
    return state.odometer, state.soc


def open_entries(db: Session) -> list[Entry]:
    return db.query(Entry).filter(Entry.status == OUT).order_by(Entry.out_at.desc()).all()


def _drivers(db: Session) -> list[DriverRow]:
    return [driver for driver in get_driver_rows(db) if driver.truein_id]


def lookups(db: Session) -> dict:
    """What the OUT form offers: the cabs not out, and the drivers punched in today and not out."""
    out = open_entries(db)
    out_cabs = {entry.vehicle_no: entry for entry in out}
    out_drivers = {entry.driver_key: entry for entry in out if entry.driver_key}
    punched = attendance_today(db)
    available = is_configured() and bool(punched)
    if available:
        note = ""
    elif is_configured():
        note = "Truein's attendance could not be read, so every active driver is listed."
    else:
        note = "Truein is not connected: every active driver is listed."
    faces = photo_ids(db)
    now = utcnow()
    drivers = []
    for driver in _drivers(db):
        key = id_key(driver.truein_id)
        if driver.status == "Deactive" or key in out_drivers or (available and key not in punched):
            continue
        punch = punched.get(key) or {}
        drivers.append({"name": driver.name, "truein_id": driver.truein_id, "mobile": driver.mobile, "status": driver.status,
                        "photo": faces.get(key), "in": punch.get("in") or "", "out": punch.get("out") or ""})
    cabs = []
    # Every cab's tracker reading in one read: asked cab by cab it was ninety queries each time the form opened.
    fresh = {state.vehicle_no: (state.odometer, state.soc) for state in db.query(State)
             if state.can_at is not None and now - state.can_at <= FRESH}
    for row in sorted(get_vehicle_rows(db), key=lambda row: row.vehicle_no):
        if row.vehicle_no in out_cabs:
            continue
        kms, soc = fresh.get(row.vehicle_no, (None, None))
        cabs.append({"vehicle_no": row.vehicle_no, "make": row.make, "availability": row.availability, "kms": kms, "soc": soc})
    return {"attendance": {"available": available, "note": note, "punched_in": len(punched)},
            "drivers": drivers, "cabs": cabs, "out": len(out), "checks": CHECKS, "photos": PHOTOS}


def _time(at: datetime) -> str:
    return at.strftime("%H:%M")


def take_out(db: Session, data: GateOut, editor: str) -> Entry:
    plate = normalize_vehicle_no(data.vehicle_no)
    if plate not in {row.vehicle_no for row in get_vehicle_rows(db)}:
        raise ValueError(f"{plate or 'The cab'} is not in the vehicle master.")
    out = open_entries(db)
    busy = next((entry for entry in out if entry.vehicle_no == plate), None)
    if busy is not None:
        raise ValueError(f"{plate} is already out, with {busy.driver_name} since {_time(busy.out_at)}. Bring it in first.")
    key = id_key(data.driver_id)
    driver = next((row for row in _drivers(db) if id_key(row.truein_id) == key), None)
    if driver is None:
        raise ValueError("Choose the driver from the list.")
    if driver.status == "Deactive":
        raise ValueError(f"{driver.name} is Deactive in Truein.")
    gone = next((entry for entry in out if entry.driver_key == key), None)
    if gone is not None:
        raise ValueError(f"{driver.name} is already out with {gone.vehicle_no} since {_time(gone.out_at)}.")
    if data.kms_manual is None:
        raise ValueError("Read the odometer: Kms out is needed.")
    kms, soc = reading(db, plate)
    entry = Entry(vehicle_no=plate, driver_key=key, driver_id=driver.truein_id, driver_name=driver.name, status=OUT,
                  out_at=now_ist(), out_by=editor, kms_out=kms, kms_out_manual=data.kms_manual, soc_out=soc,
                  soc_out_manual=data.soc_manual, checks_out=checklist(data.checks), checks_in={}, remarks_out=data.remarks)
    db.add(entry)
    db.flush()
    set_availability(db, plate, False, f"gate out by {editor}"[:255], commit=False)
    return entry


def bring_in(db: Session, entry: Entry, data: GateIn, editor: str) -> Entry:
    if entry.status != OUT:
        raise ValueError("This entry is already in.")
    if data.kms_manual is None:
        raise ValueError("Read the odometer: Kms in is needed.")
    if entry.kms_out_manual is not None and data.kms_manual < entry.kms_out_manual:
        raise ValueError(f"Kms in ({data.kms_manual:g}) is below Kms out ({entry.kms_out_manual:g}). Check the reading.")
    kms, soc = reading(db, entry.vehicle_no)
    entry.status, entry.in_at, entry.in_by = IN, now_ist(), editor
    entry.kms_in, entry.kms_in_manual, entry.soc_in, entry.soc_in_manual = kms, data.kms_manual, soc, data.soc_manual
    entry.checks_in, entry.remarks_in = checklist(data.checks), data.remarks
    set_availability(db, entry.vehicle_no, True, f"gate in by {editor}"[:255], commit=False)
    return entry


def correct(db: Session, entry: Entry, data: GateFix, editor: str) -> Entry:
    for field, value in data.model_dump(exclude_none=True).items():
        setattr(entry, field, checklist(value) if field.startswith("checks_") else value)
    if entry.kms_out_manual is not None and entry.kms_in_manual is not None and entry.kms_in_manual < entry.kms_out_manual:
        raise ValueError("Kms in is below Kms out. Check the readings.")
    entry.updated_by = editor
    return entry


def photos_of(db: Session, ids: list[str]) -> dict[str, list[Photo]]:
    found: dict[str, list[Photo]] = {}
    if ids:
        for photo in db.query(Photo).filter(Photo.entry_id.in_(ids)).all():
            found.setdefault(photo.entry_id, []).append(photo)
    return found


def entry_response(entry: Entry, photos: list[Photo] | None = None, faces: dict[str, str] | None = None) -> dict:
    hours = None
    if entry.in_at:
        hours = round((entry.in_at - entry.out_at).total_seconds() / 3600, 2)
    run = (None if entry.kms_in_manual is None or entry.kms_out_manual is None
           else round(entry.kms_in_manual - entry.kms_out_manual, 1))
    pics: dict[str, dict] = {OUT: {}, IN: {}}
    for photo in photos or []:
        pics.setdefault(photo.phase, {})[photo.kind] = {"id": photo.id, "v": thumb_version(photo)}
    return {
        "id": entry.id, "vehicle_no": entry.vehicle_no, "driver_id": entry.driver_id, "driver_name": entry.driver_name,
        "driver_photo": (faces or {}).get(entry.driver_key), "status": entry.status,
        "out_at": entry.out_at.isoformat(timespec="minutes"), "out_by": entry.out_by,
        "in_at": entry.in_at.isoformat(timespec="minutes") if entry.in_at else None, "in_by": entry.in_by,
        "kms_out": entry.kms_out, "kms_out_manual": entry.kms_out_manual, "soc_out": entry.soc_out, "soc_out_manual": entry.soc_out_manual,
        "kms_in": entry.kms_in, "kms_in_manual": entry.kms_in_manual, "soc_in": entry.soc_in, "soc_in_manual": entry.soc_in_manual,
        "run_kms": run, "hours": hours,
        "checks_out": entry.checks_out or {}, "checks_in": entry.checks_in or {},
        "missing_out": [label for key, label in CHECKS if (entry.checks_out or {}).get(key) is False],
        "missing_in": [label for key, label in CHECKS if (entry.checks_in or {}).get(key) is False],
        "remarks_out": entry.remarks_out, "remarks_in": entry.remarks_in,
        "photos": pics, "appsheet_photos": bool(entry.appsheet_photos), "source": entry.source,
    }


HISTORY = 15                    # trips back shown on Trip history until dates are asked for (the user, 30 Dec 2026)
HISTORY_MAX_DAYS = 93


def page(db: Session, days: int = DAYS) -> dict:
    """What is out now, newest first, and the latest ``HISTORY`` trips back (Trip history, until dates are asked for), with
    the day's figures. Older trips are read only by ``history`` when somebody asks for their dates: the user, 30 Dec 2026,
    "60 days passed and on an avg 40 vehicle moved out IN everyday 2400 records so i dont want to populate my in page".
    ``days`` is kept for a page left open from before; it is no longer read."""
    now = now_ist()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    out = db.query(Entry).filter(Entry.status == OUT).order_by(Entry.out_at.desc()).all()
    back = db.query(Entry).filter(Entry.status != OUT).order_by(Entry.in_at.desc(), Entry.out_at.desc()).limit(HISTORY).all()
    out_today = db.query(Entry).filter(Entry.out_at >= today).count()
    done_today = db.query(Entry).filter(Entry.status != OUT, Entry.in_at >= today).all()
    cards = {
        "out_now": len(out),
        "out_today": out_today,
        "in_today": len(done_today),
        "avg_hours": round(sum((row.in_at - row.out_at).total_seconds() for row in done_today) / 3600 / len(done_today), 1) if done_today else None,
        "run_today": round(sum((row.kms_in_manual or 0) - (row.kms_out_manual or 0) for row in done_today
                               if row.kms_in_manual is not None and row.kms_out_manual is not None), 1),
    }
    rows = out + back
    photos, faces = photos_of(db, [row.id for row in rows]), photo_ids(db)
    return {"day": now.date().isoformat(), "days": days, "history_latest": HISTORY, "cards": cards, "checks": CHECKS, "photos": PHOTOS,
            "entries": [entry_response(row, photos.get(row.id, []), faces) for row in rows]}


def history(db: Session, start: date, end: date) -> dict:
    """The trips that came back between two days (by the day they came in, both included), newest first."""
    if end < start:
        raise ValueError("The To date is before the From date.")
    if (end - start).days + 1 > HISTORY_MAX_DAYS:
        raise ValueError(f"Ask for {HISTORY_MAX_DAYS} days at most.")
    lo, hi = datetime.combine(start, datetime.min.time()), datetime.combine(end + timedelta(days=1), datetime.min.time())
    rows = db.query(Entry).filter(Entry.status != OUT, Entry.in_at >= lo, Entry.in_at < hi).order_by(Entry.in_at.desc()).all()
    photos, faces = photos_of(db, [row.id for row in rows]), photo_ids(db)
    return {"date_from": start.isoformat(), "date_to": end.isoformat(),
            "entries": [entry_response(row, photos.get(row.id, []), faces) for row in rows]}


# -- AppSheet's "Trip Allocation" (scripts/load_trip_allocation.py) --------------------------------------------------
def import_rows(db: Session, rows: list[dict]) -> dict:
    """Rows read from the sheet, each with the fields of ``Entry`` and a ``source_id``. Known by the Trip ID:
    a row already here is brought up to date (an OUT since brought IN in AppSheet), unless it was changed in the
    web app; nothing is ever removed. The caller commits."""
    known = {entry.source_id: entry for entry in db.query(Entry).filter(Entry.source == "appsheet").all()}
    report = {"added": 0, "updated": 0, "same": 0, "left_alone": 0}
    for row in rows:
        entry = known.get(row["source_id"])
        if entry is None:
            db.add(Entry(source="appsheet", appsheet_photos=True, **row))
            report["added"] += 1
            continue
        if entry.updated_by:
            report["left_alone"] += 1
            continue
        changed = False
        for field, value in row.items():
            if getattr(entry, field) != value:
                setattr(entry, field, value)
                changed = True
        report["updated" if changed else "same"] += 1
    db.flush()
    return report
