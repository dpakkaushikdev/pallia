"""The Fleet page's store: where every cab is, how far each ran today, and a day's trail (the user, 16 Dec 2026:
"make the best use of this api ... all operations at one place").

The screens never call Intellicar themselves. What they read is kept here, the way fleet operators do it:

* ``EeeTaxiVehicleState``: one row a cab, where it is now and its battery. Written by Intellicar's **push**
  (``push``, every 10 to 60 seconds once Intellicar has our URL) or, until then, by the **budgeted poll**
  (``refresh_state``: the stalest cabs first, as many as fit in a few seconds, each at most every 2 minutes).
* ``EeeTaxiVehicleDay``: how far each cab ran on a day, from **one** fleet-wide call (``sync_days``), asked at
  most every 2 hours for today and once for yesterday. Intellicar allows 24 history calls a cab a day, so a
  day is never asked cab by cab.
* ``EeeTaxiVehiclePoint``: a thinned trail, from the push or from the first look at a day (``trail``), kept a
  week. Intellicar keeps a year, so an older day is read from it once when someone wants it.

Every time here is UTC, as the rest of the app keeps its times; "today" is India's day.
"""
from __future__ import annotations

import json
import math
import time
from datetime import date, datetime, timedelta

from loguru import logger
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.models import EeeTaxiMisTrip, EeeTaxiVehicleDay, EeeTaxiVehiclePoint, EeeTaxiVehicleState
from app.services import eee_taxi_app_attendance as attendance, intellicar
from app.services.eee_taxi_cost_centres import normalize_vehicle_no
from app.services.eee_taxi_mis_query import IST_OFFSET
from app.services.eee_taxi_vehicles import VehicleRow, get_vehicle_rows
from app.utils.clock import utcnow

STATE_EVERY = timedelta(minutes=2)        # a cab's position is asked of Intellicar at most this often
CAN_EVERY = timedelta(minutes=10)         # its battery figures, which change slowly
SYNC_EVERY = timedelta(hours=settings.fleet_day_sync_hours)           # a cab's running today, one of its 24 history calls (12 a day)
PLACES_A_RUN = 8                          # positions put into words a run: Nominatim asks for a request a second, no more
PLACE_GAP_SECONDS = 1.1
TRAIL_KEEP = timedelta(days=7)
NO_SIGNAL_AFTER = timedelta(hours=6)      # a tracker quiet this long is "no signal"
SYNC_SLACK = timedelta(minutes=10)         # a run that starts a little before the last one's hour still asks
MOVE_METRES = 30                          # a trail keeps a point when the cab moved this far,
POINT_EVERY = timedelta(seconds=60)       # or this much time passed, or the ignition changed
MOVING_SPEED = 3.0                        # km/h: below it an ignition-on cab is idling, not moving
LOW_CHARGE = 20                           # per cent


# ---- small helpers ----

def plate(text: object) -> str:
    return normalize_vehicle_no(str(text or ""))


def day_bounds(day: date) -> tuple[datetime, datetime]:
    """India's day as UTC: 00:00 to 24:00 IST."""
    start = datetime(day.year, day.month, day.day) - IST_OFFSET
    return start, start + timedelta(days=1)


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _num(value: object) -> float | None:
    """A number out of what Intellicar sends: a plain number, a numeric string, or ``{"value": x}``."""
    if isinstance(value, dict):
        value = value.get("value")
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _when(record: dict, *keys: str) -> datetime | None:
    """The time of a record: the first of ``keys`` present, as Intellicar's epoch milliseconds."""
    for key in keys:
        value = record.get(key)
        if isinstance(value, dict):
            value = value.get("timestamp") or value.get("time")
        found = intellicar.from_epoch_ms(value)
        if found:
            return found
    return None


def _flag(value: object) -> bool | None:
    if isinstance(value, dict):
        value = value.get("value")
    if value is None or value == "":
        return None
    text = str(value).strip().lower()
    if text in ("1", "1.0", "true", "on", "yes", "charging"):
        return True
    if text in ("0", "0.0", "false", "off", "no", "not charging"):
        return False
    return None


def master_plates(db: Session) -> dict[str, VehicleRow]:
    return {plate(row.vehicle_no): row for row in get_vehicle_rows(db) if plate(row.vehicle_no)}


def _state(db: Session, cab: str) -> EeeTaxiVehicleState:
    row = db.get(EeeTaxiVehicleState, cab)
    if row is None:
        row = EeeTaxiVehicleState(vehicle_no=cab)
        db.add(row)
        db.flush()   # so the next record of the same cab in one push finds this row and not a second one
    return row


# ---- what Intellicar says, into the state row ----

def _apply_gps(row: EeeTaxiVehicleState, data: dict, source: str) -> bool:
    """A position into the state row, unless it is older than the one there. True when it was taken."""
    seen = _when(data, "commtime", "time", "timestamp")
    lat, lng = _num(data.get("lat")), _num(data.get("lng"))
    if lat is None or lng is None or (lat == 0 and lng == 0):
        return False
    if row.seen_at and seen and seen < row.seen_at:
        return False
    row.lat, row.lng = lat, lng
    row.speed = _num(data.get("speed"))
    row.heading = _num(data.get("heading"))
    row.ignition = _flag(data.get("ignstatus", data.get("ignition")))
    row.seen_at = seen or row.seen_at or utcnow()
    if (found := _num(data.get("devbattery"))) is not None:
        row.dev_battery = found
    if (found := _num(data.get("vehbattery"))) is not None:
        row.veh_battery = found
    row.source, row.updated_at = source, utcnow()
    return True


def _apply_can(row: EeeTaxiVehicleState, data: dict, source: str) -> bool:
    """The battery figures into the state row. ``getlatestcan`` wraps each as ``{"value", "timestamp"}``;
    the push sends them flat. Only what is present is written."""
    taken = False
    soc = _num(data.get("soc"))
    if soc is not None:
        row.soc, taken = int(round(soc)), True
    if (found := _num(data.get("odometer"))) is not None:
        row.odometer, taken = found, True
    if (found := _num(data.get("dte"))) is not None:
        row.dte, taken = int(round(found)), True
    charging = _flag(data.get("charging_status", data.get("charging")))
    if charging is not None:
        row.charging, taken = charging, True
    fast = _flag(data.get("fast_charge_indicator"))
    if fast is not None:
        row.fast_charge = fast
    hours, minutes = _num(data.get("ttc_hour_info")), _num(data.get("ttc_min_info"))
    if hours is not None or minutes is not None:
        row.ttc_minutes = int(round((hours or 0) * 60 + (minutes or 0)))
    if (found := _num(data.get("battery_temp"))) is not None:
        row.battery_temp = found
    if taken:
        row.can_at = _when(data, "soc", "time", "timestamp") or utcnow()
        row.source, row.updated_at = source, utcnow()
    return taken


# ---- the poll, until Intellicar pushes ----

def refresh_state(db: Session, budget_seconds: float = 8.0, now: datetime | None = None, workers: int = 1) -> dict:
    """Ask Intellicar where the stalest cabs are, as many as fit in ``budget_seconds``. A cab is asked at most
    every STATE_EVERY, its battery every CAN_EVERY. Cabs Intellicar pushes are fresh and are left alone.
    ``workers`` above 1 asks that many cabs at once (the cron, 29 Dec 2026: the whole fleet every 5 minutes);
    the client keeps its own 400 ms between calls, so it is the waits on Intellicar that overlap, never more than
    its 3 calls a second. The answers are applied here, on this thread, so the session is touched by one thread."""
    if workers > 1:
        return _refresh_parallel(db, budget_seconds, now or utcnow(), workers)
    now = now or utcnow()
    result = {"asked": 0, "updated": 0, "failed": 0, "remaining": 0, "skipped": "not configured"}
    if not intellicar.is_configured():
        return result
    result["skipped"] = ""
    cabs = master_plates(db)
    states = {row.vehicle_no: row for row in db.query(EeeTaxiVehicleState).filter(EeeTaxiVehicleState.vehicle_no.in_(list(cabs) or [""]))}
    due = [cab for cab in cabs if cab not in states or states[cab].updated_at is None or now - states[cab].updated_at >= STATE_EVERY]
    due.sort(key=lambda cab: states[cab].updated_at if cab in states and states[cab].updated_at else datetime.min)
    db.commit()   # the reads are done: nothing holds a pooled backend through the seconds of Intellicar calls below
    started = time.monotonic()
    for cab in due:
        if time.monotonic() - started > budget_seconds:
            break
        row = states.get(cab) or _state(db, cab)
        states[cab] = row
        result["asked"] += 1
        row.updated_at = now   # even when it fails, so one dead tracker does not starve the rest
        try:
            if _apply_gps(row, intellicar.last_location(cabs[cab].vehicle_no), "poll"):
                result["updated"] += 1
            if row.can_at is None or now - row.can_at >= CAN_EVERY:
                if time.monotonic() - started > budget_seconds:
                    continue
                _apply_can(row, intellicar.latest_can(cabs[cab].vehicle_no), "poll")
        except intellicar.IntellicarError as exc:
            result["failed"] += 1
            logger.info("Intellicar gave nothing for {}: {}", cab, str(exc)[:120])
    result["remaining"] = max(0, len(due) - result["asked"])
    db.commit()
    return result


def _refresh_parallel(db: Session, budget_seconds: float, now: datetime, workers: int) -> dict:
    from concurrent.futures import ThreadPoolExecutor
    result = {"asked": 0, "updated": 0, "failed": 0, "remaining": 0, "skipped": "not configured"}
    if not intellicar.is_configured():
        return result
    result["skipped"] = ""
    cabs = master_plates(db)
    states = {row.vehicle_no: row for row in db.query(EeeTaxiVehicleState).filter(EeeTaxiVehicleState.vehicle_no.in_(list(cabs) or [""]))}
    due = [cab for cab in cabs if cab not in states or states[cab].updated_at is None or now - states[cab].updated_at >= STATE_EVERY]
    due.sort(key=lambda cab: states[cab].updated_at if cab in states and states[cab].updated_at else datetime.min)
    wants_can = {cab for cab in due if cab not in states or states[cab].can_at is None or now - states[cab].can_at >= CAN_EVERY}
    db.commit()   # nothing holds a pooled backend through the Intellicar calls below
    started = time.monotonic()

    def ask(cab: str):   # Intellicar alone: no database in here
        if time.monotonic() - started > budget_seconds:
            return cab, None, None, "late"
        try:
            gps = intellicar.last_location(cabs[cab].vehicle_no)
        except intellicar.IntellicarError as exc:
            return cab, None, None, str(exc)[:120]
        can = None
        if cab in wants_can and time.monotonic() - started <= budget_seconds:
            # A tracker that gives a position and no battery reading keeps its position: asked together, one refusal
            # of the battery threw the position away, and such a cab drifted to No signal on every run of the cron.
            try:
                can = intellicar.latest_can(cabs[cab].vehicle_no)
            except intellicar.IntellicarError as exc:
                logger.info("Intellicar gave no battery reading for {}: {}", cab, str(exc)[:120])
        return cab, gps, can, ""

    with ThreadPoolExecutor(max_workers=workers) as pool:
        answers = list(pool.map(ask, due))
    for cab, gps, can, error in answers:
        if error == "late":
            result["remaining"] += 1
            continue
        row = states.get(cab) or _state(db, cab)
        states[cab] = row
        result["asked"] += 1
        row.updated_at = now   # even when it fails, so one dead tracker does not starve the rest
        if error:
            result["failed"] += 1
            logger.info("Intellicar gave nothing for {}: {}", cab, error)
            continue
        if _apply_gps(row, gps, "poll"):
            result["updated"] += 1
        if can is not None:
            _apply_can(row, can, "poll")
    db.commit()
    return result


# ---- the push: Intellicar sends, we keep ----

def _records(payload: object) -> list[dict]:
    if isinstance(payload, dict) and isinstance(payload.get("bulkData"), list):
        return [r for r in payload["bulkData"] if isinstance(r, dict)]
    if isinstance(payload, list):
        return [r for r in payload if isinstance(r, dict)]
    if isinstance(payload, dict) and payload.get("vehicleno"):
        return [payload]
    return []


def _last_point(db: Session, cab: str) -> EeeTaxiVehiclePoint | None:
    return db.query(EeeTaxiVehiclePoint).filter(EeeTaxiVehiclePoint.vehicle_no == cab).order_by(EeeTaxiVehiclePoint.at.desc()).first()


def _worth_keeping(last: EeeTaxiVehiclePoint | None, at: datetime, lat: float, lng: float, ignition: bool | None) -> bool:
    if last is None:
        return True
    if ignition is not None and last.ignition is not None and ignition != last.ignition:
        return True
    if at - last.at >= POINT_EVERY:
        return True
    return haversine_m(last.lat, last.lng, lat, lng) >= MOVE_METRES


def push(db: Session, payload: object) -> dict:
    """Intellicar's data push into the store: a GPS record moves the cab's state and may add a trail point, a
    CAN record updates its battery. Plates not in the vehicle master are counted and ignored."""
    cabs = master_plates(db)
    result = {"gps": 0, "can": 0, "points": 0, "ignored": 0, "records": 0}
    last_points: dict[str, EeeTaxiVehiclePoint | None] = {}
    for record in _records(payload):
        result["records"] += 1
        cab, kind, data = plate(record.get("vehicleno")), str(record.get("type") or "").lower(), record.get("data")
        if cab not in cabs or not isinstance(data, dict):
            result["ignored"] += 1
            continue
        row = _state(db, cab)
        if kind == "gps":
            lat, lng = _num(data.get("lat")), _num(data.get("lng"))
            at = _when(data, "time", "commtime", "timestamp") or utcnow()
            ignition = _flag(data.get("ignstatus", data.get("ignition")))
            if _apply_gps(row, data, "push"):
                result["gps"] += 1
            if lat is not None and lng is not None and not (lat == 0 and lng == 0):
                if cab not in last_points:
                    last_points[cab] = _last_point(db, cab)
                if _worth_keeping(last_points[cab], at, lat, lng, ignition):
                    point = EeeTaxiVehiclePoint(vehicle_no=cab, at=at, lat=lat, lng=lng, speed=_num(data.get("speed")), ignition=ignition)
                    db.add(point)
                    last_points[cab] = point
                    result["points"] += 1
        elif kind == "can":
            if _apply_can(row, data, "push"):
                result["can"] += 1
        else:
            result["ignored"] += 1
    db.commit()
    return result


# ---- a day's running: one call for the fleet ----

def sync_days(db: Session, now: datetime | None = None, force: bool = False) -> dict:
    """Yesterday's distance for every cab, final, from Intellicar's fleet-wide call, read once after the day is
    over. **Only finished days**: for the day in progress that call answers 0 for every vehicle (checked
    23 Dec 2026, 08:45 IST: 182 vehicles, all 0.0, while yesterday's gave 87 cabs and 14,062 km), which is
    why Km today read 0 all day and stayed 0 for a day nobody opened Fleet on. Today is ``sync_today``'s."""
    now = now or utcnow()
    today = (now + IST_OFFSET).date()
    cabs = master_plates(db)
    synced: list[str] = []
    if not intellicar.is_configured() or not cabs:
        return {"synced": synced, "cabs": len(cabs)}
    day = today - timedelta(days=1)
    start, end = day_bounds(day)
    newest = db.query(func.max(EeeTaxiVehicleDay.updated_at)).filter(EeeTaxiVehicleDay.day == day,
                                                                       EeeTaxiVehicleDay.source == "bulk").scalar()
    if force or newest is None or newest < end + timedelta(hours=1):   # not yet read after the day was over
        db.commit()   # no pooled connection is held while Intellicar is asked, as everywhere else in this file
        try:
            ran = intellicar.distance_bulk(start, end)
        except intellicar.IntellicarError as exc:
            logger.warning("Intellicar fleet distance not read for {}: {}", day, exc)
            ran = None
        if ran is not None:
            found = {plate(cab): km for cab, km in ran.items()}
            for cab in cabs:
                row = db.get(EeeTaxiVehicleDay, (cab, day))
                if row is None:
                    row = EeeTaxiVehicleDay(vehicle_no=cab, day=day)
                    db.add(row)
                row.distance_km = round(found.get(cab, 0.0), 2)
                row.source, row.updated_at = "bulk", now
            synced.append(day.isoformat())
    db.commit()
    return {"synced": synced, "cabs": len(cabs)}


def sync_today(db: Session, budget_seconds: float = 45.0, now: datetime | None = None) -> dict:
    """How far each cab has run today, cab by cab (the user, 23 Dec 2026: "km-today is always zero, why?").

    Intellicar's fleet-wide call cannot answer for the day in progress (see ``sync_days``), so today is asked
    with ``getdistancetravelled``, one cab at a time, the stalest first, as many as fit in the budget, and a
    cab at most every SYNC_EVERY: 12 of its 24 history calls a day, leaving 12 for its trails. The figure
    is Intellicar's own, with the odometer it started and ended on.
    """
    now = now or utcnow()
    today = (now + IST_OFFSET).date()
    start, end = day_bounds(today)
    result = {"asked": 0, "updated": 0, "failed": 0, "remaining": 0, "skipped": "not configured"}
    if not intellicar.is_configured():
        return result
    result["skipped"] = ""
    cabs = master_plates(db)
    rows = {row.vehicle_no: row for row in db.query(EeeTaxiVehicleDay).filter(
        EeeTaxiVehicleDay.day == today, EeeTaxiVehicleDay.vehicle_no.in_(list(cabs) or [""]))}

    def asked_at(cab: str) -> datetime:
        row = rows.get(cab)
        return row.updated_at if row is not None and row.source == "each" and row.updated_at else datetime.min

    # The cron comes round every SYNC_EVERY to the second, a little early as often as late: without the slack a cab
    # asked 1 h 59 m 53 s ago was "not due" and waited two hours more.
    due = sorted((cab for cab in cabs if now - asked_at(cab) >= SYNC_EVERY - SYNC_SLACK), key=asked_at)
    db.commit()   # the reads are done; each cab below is its own short transaction
    started = time.monotonic()
    for cab in due:
        if time.monotonic() - started > budget_seconds:
            break
        result["asked"] += 1
        row = rows.get(cab)
        if row is None:
            row = EeeTaxiVehicleDay(vehicle_no=cab, day=today)
            db.add(row)
            rows[cab] = row
        row.source, row.updated_at = "each", now   # stamped even when it fails, so one dead tracker is not asked every run
        found = None
        try:
            found = intellicar.distance_travelled(cabs[cab].vehicle_no, start, min(end, now))
        except intellicar.IntellicarError as exc:
            result["failed"] += 1
            logger.info("Intellicar gave no distance for {}: {}", cab, str(exc)[:120])
        if found is not None:
            row.distance_km = round(_num(found.get("distance")) or 0.0, 2)
            row.start_odo, row.end_odo = _num(found.get("startodo")), _num(found.get("endodo"))
        # A cab at a time, so a run cut short keeps what it has, and so two runs that overlap (the schedule's
        # and one by hand, 23 Dec 2026) cannot both insert the same row at the end: whoever got there first
        # stands, and this run simply goes on to the next cab.
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            rows.pop(cab, None)
            continue
        if found is not None:
            result["updated"] += 1
    result["remaining"] = max(0, len(due) - result["asked"])
    return result


def prune(db: Session, now: datetime | None = None) -> int:
    """Trail points older than a week go; Intellicar keeps the year."""
    cutoff = (now or utcnow()) - TRAIL_KEEP
    gone = db.query(EeeTaxiVehiclePoint).filter(EeeTaxiVehiclePoint.at < cutoff).delete(synchronize_session=False)
    db.commit()
    return gone


# ---- a day's trail, from the store or once from Intellicar ----

def thin(points: list[dict]) -> list[dict]:
    """Keep a point when the cab moved MOVE_METRES, the ignition changed, or POINT_EVERY passed."""
    kept: list[dict] = []
    last: dict | None = None
    for point in sorted(points, key=lambda p: p["at"]):
        if last is None or (point["ignition"] is not None and last["ignition"] is not None and point["ignition"] != last["ignition"]) \
                or point["at"] - last["at"] >= POINT_EVERY or haversine_m(last["lat"], last["lng"], point["lat"], point["lng"]) >= MOVE_METRES:
            kept.append(point)
            last = point
    return kept


def _point_out(at: datetime, lat: float, lng: float, speed: float | None, ignition: bool | None) -> dict:
    return {"at": at.isoformat(timespec="seconds") + "Z", "lat": lat, "lng": lng, "speed": speed, "ignition": ignition}


TRAIL_AGAIN = timedelta(minutes=20)       # a day still running is read on from where its trail stopped, at most this often
_trail_asked: dict[tuple[str, date], datetime] = {}   # when this instance last asked, for a cab that has stood still since


def trail(db: Session, vehicle_no: str, day: date) -> dict:
    """A cab's trail on a day: from the store when it has the day, else read from Intellicar once (one of the
    24 history calls a cab a day), thinned, kept, and returned. Today's is read on from its last point, or the first
    look of the morning stood for the whole day."""
    cab = plate(vehicle_no)
    start, end = day_bounds(day)
    now = utcnow()
    stored = (db.query(EeeTaxiVehiclePoint).filter(EeeTaxiVehiclePoint.vehicle_no == cab, EeeTaxiVehiclePoint.at >= start,
                                                   EeeTaxiVehiclePoint.at < end).order_by(EeeTaxiVehiclePoint.at).all())
    ran = db.get(EeeTaxiVehicleDay, (cab, day))
    out = {"vehicle_no": cab, "day": day.isoformat(), "distance_km": ran.distance_km if ran else None, "from_store": True, "points": []}
    have = [_point_out(p.at, p.lat, p.lng, p.speed, p.ignition) for p in stored]
    since = stored[-1].at if stored else None
    stale = end > now and now - max(since or datetime.min, _trail_asked.get((cab, day), datetime.min)) >= TRAIL_AGAIN
    if stored and not stale:
        out["points"] = have
        return out
    out["from_store"] = False
    raw = []
    db.commit()   # the reads are done: no backend is held through the history call
    for record in intellicar.gps_history(cab, since or start, min(end, now)):
        lat, lng, at = _num(record.get("lat")), _num(record.get("lng")), _when(record, "commtime", "time", "timestamp")
        if lat is None or lng is None or at is None or (lat == 0 and lng == 0) or (since and at <= since):
            continue
        raw.append({"at": at, "lat": lat, "lng": lng, "speed": _num(record.get("speed")), "ignition": _flag(record.get("ignstatus"))})
    _trail_asked[(cab, day)] = now
    kept = thin(raw)
    for point in kept:
        db.add(EeeTaxiVehiclePoint(vehicle_no=cab, **point))
    if ran is None and raw:
        # Not synced yet for that day: the trail is in hand, so note how many points it had.
        db.add(EeeTaxiVehicleDay(vehicle_no=cab, day=day, distance_km=0.0, points=len(raw), source="trail"))
    elif ran is not None:
        ran.points = (ran.points or 0) + len(raw) if since else len(raw)
    db.commit()
    out["points"] = have + [_point_out(p["at"], p["lat"], p["lng"], p["speed"], p["ignition"]) for p in kept]
    return out


# ---- the page ----

# ---- the place of a position, in words (the vehicle master, 18 Dec 2026) ----
# Nominatim (OpenStreetMap) answers one position at a time and asks for a named user agent and no more than a request
# a second. It is asked only when a cab's details are opened, and the answer is kept with the position it was for.
GEOCODE_URL = "https://nominatim.openstreetmap.org/reverse"
GEOCODE_AGENT = "pallia-eee-billing/1.0 (fleet page)"
PLACE_WITHIN_M = 150      # a cab this near the spot its place was found for keeps that place
_PLACE_PARTS = (("road", "pedestrian", "footway"), ("neighbourhood", "suburb", "residential", "quarter", "industrial"),
                ("city", "town", "village", "city_district", "county"))


def _geocode(lat: float, lng: float, zoom: int = 16) -> str:
    """The place at a position as Nominatim names it: road, locality, city (``zoom`` 14 gives the locality and
    city alone, for a moving cab). Empty when it cannot be read."""
    import urllib.parse
    import urllib.request
    query = urllib.parse.urlencode({"format": "jsonv2", "lat": f"{lat:.6f}", "lon": f"{lng:.6f}", "zoom": zoom, "accept-language": "en"})
    request = urllib.request.Request(f"{GEOCODE_URL}?{query}", headers={"User-Agent": GEOCODE_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=6) as reply:
            body = json.loads(reply.read().decode("utf-8"))
    except Exception as exc:   # the map link still works without the words
        logger.warning("Reverse geocoding failed for {},{}: {}", lat, lng, exc)
        return ""
    address = body.get("address") or {}
    parts = []
    for keys in _PLACE_PARTS:
        for key in keys:
            if address.get(key) and address[key] not in parts:
                parts.append(str(address[key]))
                break
    text = ", ".join(parts) or ", ".join(str(body.get("display_name") or "").split(", ")[:3])
    return text[:200]


def place_known(row: EeeTaxiVehicleState | None) -> str | None:
    """The place kept for the row's position, if the cab is still at that spot."""
    if row is None or row.lat is None or not row.place or row.place_lat is None:
        return None
    return row.place if haversine_m(row.lat, row.lng, row.place_lat, row.place_lng) <= PLACE_WITHIN_M else None


def fence_place(spots: list, row: EeeTaxiVehicleState | None) -> str | None:
    """The branch spot the cab stands in ("Vasant Kunj Hub"), by the same geofence as a driver's punch
    (``eee_taxi_app_attendance.fence_at``); None outside every spot. It goes before OpenStreetMap's words."""
    if row is None or row.lat is None or row.lng is None or not spots:
        return None
    found = attendance.fence_at(spots, row.lat, row.lng)
    return attendance.spot_name(found[0], found[1]) if found else None


# A moving cab reads "Near <locality>" (the user, 29 Dec 2026, on a column of lat, lng for the cabs on the road):
# the words found nearest its position, its own or another cab's or a branch spot's, within this far. A road
# would be wrong within a minute; a locality stays true for a couple of kilometres.
NEAR_WITHIN_M = 2000
MOVING_ZOOM = 14


def _locality(text: str) -> str:
    """ "Road, Locality, City" without the road; shorter words as they are."""
    parts = [part for part in str(text or "").split(", ") if part]
    return ", ".join(parts[-2:]) if len(parts) >= 3 else ", ".join(parts)


def named_spots(db: Session, spots: list) -> list[tuple[float, float, str]]:
    """Every position that has words: the places kept on the cabs' rows and the branch spots."""
    found = [(row.place_lat, row.place_lng, _locality(row.place)) for row in
             db.query(EeeTaxiVehicleState).filter(EeeTaxiVehicleState.place.isnot(None), EeeTaxiVehicleState.place_lat.isnot(None))
             if row.place]
    found += [(spot.lat, spot.lng, attendance.spot_name(branch, spot)) for branch, spot in spots
              if spot.lat is not None and spot.lng is not None]
    return found


def near_place(named: list[tuple[float, float, str]], row: EeeTaxiVehicleState | None) -> str | None:
    """ "Near <the closest words>" within NEAR_WITHIN_M of the cab, else None."""
    if row is None or row.lat is None or row.lng is None:
        return None
    best = None
    for lat, lng, text in named:
        if not text:
            continue
        far = haversine_m(row.lat, row.lng, lat, lng)
        if far <= NEAR_WITHIN_M and (best is None or far < best[0]):
            best = (far, text)
    return f"Near {best[1]}" if best else None


def place_of(db: Session, row: EeeTaxiVehicleState) -> str:
    """The place of the cab's position in words: the branch spot it stands in, else the row's kept words for
    that spot, else looked up once and kept. Empty when there is no position or the lookup fails (nothing is
    kept then, so it is tried again)."""
    known = fence_place(attendance.active_spots(db), row) or place_known(row)
    if known:
        return known
    if row.lat is None or row.lng is None:
        return ""
    db.commit()   # no backend is held through the lookup
    text = _geocode(row.lat, row.lng)
    if text:
        row.place, row.place_lat, row.place_lng = text, row.lat, row.lng
        db.commit()
    return text


def status_of(row: EeeTaxiVehicleState | None, now: datetime) -> str:
    if row is None or row.seen_at is None or now - row.seen_at > NO_SIGNAL_AFTER:
        return "no_signal"
    if row.ignition:
        return "moving" if (row.speed or 0) >= MOVING_SPEED else "idling"
    return "parked"


# The cabs whose position is put into words, in this order; a moving cab last, by its locality alone, and only
# when no words are known near it.
STANDING = ("parked", "idling", "no_signal")
NAMED_ORDER = STANDING + ("moving",)


def name_places(db: Session, most: int = PLACES_A_RUN, now: datetime | None = None, budget_seconds: float | None = None) -> dict:
    """Put words on the positions of the cabs that are standing still (the user, 23 Dec 2026: "location shows
    text at some places and at other places just lat long why?" -- a place was looked up only when someone
    opened that cab's details, and on live one cab had ever been). A parked cab first, then one standing with
    its engine on (waiting for a guest: the user, 29 Dec 2026, "why so many lat longs giving no location"),
    then one with no signal at its last position; last a moving cab with no words known within NEAR_WITHIN_M,
    by its locality alone (the user, 29 Dec 2026, on the cabs on the road still reading lat, lng).
    At most ``most`` a run, a second apart, as Nominatim's policy asks; the cron calls this every few minutes,
    so the fleet is named within the hour and a cab newly parked within minutes."""
    now = now or utcnow()
    rows = db.query(EeeTaxiVehicleState).filter(EeeTaxiVehicleState.lat.isnot(None), EeeTaxiVehicleState.lng.isnot(None)).all()
    spots = attendance.active_spots(db)   # a cab inside a branch spot reads its name and needs no lookup
    known = named_spots(db, spots)
    waiting = [row for row in rows if place_known(row) is None and fence_place(spots, row) is None
               and (status_of(row, now) in STANDING or (status_of(row, now) == "moving" and near_place(known, row) is None))]
    waiting.sort(key=lambda row: (NAMED_ORDER.index(status_of(row, now)), -(row.seen_at or datetime.min).timestamp()))
    db.commit()   # the reads are done: the seconds of lookups below hold no backend
    named = failed = asked = 0
    started = time.monotonic()
    for n, row in enumerate(waiting[:most]):
        if budget_seconds is not None and time.monotonic() - started > budget_seconds:
            break
        asked += 1
        if n:
            time.sleep(PLACE_GAP_SECONDS)
        text = _geocode(row.lat, row.lng, MOVING_ZOOM if status_of(row, now) == "moving" else 16)
        if text:
            row.place, row.place_lat, row.place_lng = text, row.lat, row.lng
            named += 1
        else:
            failed += 1
    db.commit()
    return {"named": named, "failed": failed, "waiting": max(0, len(waiting) - asked)}


def drivers_today(db: Session, today: date) -> dict[str, dict]:
    """Who is on each cab today, from the MIS: an open trip first, else the latest one of the day."""
    found: dict[str, dict] = {}
    for trip in db.query(EeeTaxiMisTrip).filter(EeeTaxiMisTrip.trip_date == today):
        data = trip.data or {}
        cab = plate(data.get("cab_no"))
        if not cab or not (data.get("driver_name") or data.get("driver_id")):
            continue
        here = {"name": str(data.get("driver_name") or ""), "truein_id": str(data.get("driver_id") or ""),
                "company": str(data.get("company_name") or trip.company_name or ""), "pickup_time": str(data.get("pickup_time") or ""),
                "open": not data.get("drop_time")}
        there = found.get(cab)
        if there is None or (here["open"] and not there["open"]) or (here["open"] == there["open"] and here["pickup_time"] > there["pickup_time"]):
            found[cab] = here
    return found


def page(db: Session, now: datetime | None = None) -> dict:
    now = now or utcnow()
    today = (now + IST_OFFSET).date()
    cabs = master_plates(db)
    states = {row.vehicle_no: row for row in db.query(EeeTaxiVehicleState).filter(EeeTaxiVehicleState.vehicle_no.in_(list(cabs) or [""]))}
    ran = {row.vehicle_no: row.distance_km for row in db.query(EeeTaxiVehicleDay).filter(EeeTaxiVehicleDay.day == today)}
    drivers = drivers_today(db, today)
    spots = attendance.active_spots(db)
    named = named_spots(db, spots)
    out = []
    totals = {"cabs": len(cabs), "moving": 0, "idling": 0, "parked": 0, "no_signal": 0, "km_today": 0.0, "ev": 0, "charging": 0, "low_charge": 0}
    newest: datetime | None = None
    for cab in sorted(cabs):
        row, vehicle = states.get(cab), cabs[cab]
        status = status_of(row, now)
        totals[status] += 1
        km = ran.get(cab)
        if km:
            totals["km_today"] += km
        if row and row.soc is not None:
            totals["ev"] += 1
            if row.charging:
                totals["charging"] += 1
            if row.soc < LOW_CHARGE:
                totals["low_charge"] += 1
        if row and row.seen_at and (newest is None or row.seen_at > newest):
            newest = row.seen_at
        out.append({
            "vehicle_no": vehicle.vehicle_no, "make": vehicle.make or "", "status": status,
            "lat": row.lat if row else None, "lng": row.lng if row else None, "speed": row.speed if row else None,
            "heading": row.heading if row else None, "ignition": row.ignition if row else None,
            "seen_at": row.seen_at.isoformat(timespec="seconds") + "Z" if row and row.seen_at else None,
            "soc": row.soc if row else None, "dte": row.dte if row else None, "charging": row.charging if row else None,
            "fast_charge": row.fast_charge if row else None, "ttc_minutes": row.ttc_minutes if row else None,
            "odometer": row.odometer if row else None, "battery_temp": row.battery_temp if row else None,
            "can_at": row.can_at.isoformat(timespec="seconds") + "Z" if row and row.can_at else None,
            "veh_battery": row.veh_battery if row else None, "source": row.source if row else None,
            "place": fence_place(spots, row) or place_known(row) or (near_place(named, row) if status == "moving" else None),
            "at_spot": fence_place(spots, row),
            "km_today": round(km, 1) if km is not None else None, "driver": drivers.get(cab),
        })
    totals["km_today"] = round(totals["km_today"], 1)
    return {"cabs": out, "totals": totals, "today": today.isoformat(),
            "as_of": newest.isoformat(timespec="seconds") + "Z" if newest else None,
            "configured": intellicar.is_configured(), "push_ready": bool(settings.intellicar_push_secret)}
