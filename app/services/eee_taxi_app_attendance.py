"""Attendance in this app, run beside Truein (the user, 20 Dec 2026: "in coming days we will make attendance
using this app only"; geofence yes, roster yes, no face recognition for now, two locations a branch).

Three masters and a register:

- **Branches** with their spots: a branch has up to two places a punch counts at (an office and a hub or
  parking: the user's "give two locations for branch"), each a point and a radius. The branch master is what
  the geofence is checked against.
- **Shifts**, the roster: the hours categories (11 / 12 / 15 hours) and shifts that Truein holds today, seeded
  from the driver master so nothing has to be typed twice; the driver's own shift still comes from Truein
  while the two run side by side.
- **App punches**: a driver punches in and out on his own phone through his login, with where he is and a
  selfie HR can look at (no face matching). A punch outside every spot is **recorded and marked**, not
  refused: HR sees it and decides. Nothing here feeds the salary yet -- HR Attendance shows our punches
  beside Truein's and flags the days that differ (``month_rows``), which is the parallel run.

Times: ``punched_at`` is when the server received the punch (UTC), ``device_at`` the phone's own time, so a
punch kept on the phone and sent later is seen as late. ``day`` is India's day the punch belongs to: an Out
after midnight belongs to the In it closes.
"""
from __future__ import annotations

import math
import re
from datetime import date, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session, selectinload

from app.models import EeeTaxiAppPunch as Punch, EeeTaxiBranch as Branch, EeeTaxiBranchSpot as Spot, EeeTaxiShift as Shift
from app.services.eee_taxi_driver_sync import IST_OFFSET
from app.services.eee_taxi_drivers import DriverRow
from app.services.eee_taxi_mis import id_key
from app.utils.clock import utcnow

IN, OUT = "in", "out"
KINDS = (IN, OUT)
SPOTS_A_BRANCH = 2          # "give two locations for branch"
RADIUS_DEFAULT = 150        # metres: a hub's yard, a branch office and its lane
RADIUS_MIN, RADIUS_MAX = 30, 2000
ACCURACY_ALLOWANCE = 100    # a phone that says "within 60 m" may be 60 m off: up to this much is forgiven
LATE_AFTER = timedelta(minutes=10)   # a punch the phone kept and sent later than this is marked late
PAIR_WITHIN = timedelta(hours=20)    # an Out this long after an In closes it, so a night shift pairs across midnight
HOURS_OF = {11: 4, 12: 4, 15: 8}     # weekly offs a month of each hours category, as the salary sheet counts them


# ---- the branch master and its spots ----

def _spot_response(spot: Spot) -> dict:
    return {"id": spot.id, "label": spot.label, "lat": spot.lat, "lng": spot.lng, "radius_m": spot.radius_m}


def branch_response(branch: Branch) -> dict:
    return {"id": branch.id, "name": branch.name, "active": branch.active,
            "spots": [_spot_response(spot) for spot in sorted(branch.spots, key=lambda one: one.order)],
            "updated_by": branch.updated_by, "updated_at": branch.updated_at.isoformat() + "Z" if branch.updated_at else None}


def branches(db: Session) -> list[Branch]:
    return db.query(Branch).options(selectinload(Branch.spots)).order_by(Branch.order, Branch.name).all()


def _check_spot(spot: dict, branch_name: str) -> dict:
    label = str(spot.get("label") or "").strip()[:60]
    try:
        lat, lng = float(spot.get("lat")), float(spot.get("lng"))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{branch_name}: a location needs its latitude and longitude.") from exc
    if not (-90 <= lat <= 90 and -180 <= lng <= 180) or (lat == 0 and lng == 0):
        raise ValueError(f"{branch_name}: that is not a place on the map.")
    try:
        radius = int(spot.get("radius_m") or RADIUS_DEFAULT)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{branch_name}: the radius is in metres.") from exc
    if not RADIUS_MIN <= radius <= RADIUS_MAX:
        raise ValueError(f"{branch_name}: the radius is {RADIUS_MIN} to {RADIUS_MAX} metres.")
    return {"label": label or "Main", "lat": round(lat, 6), "lng": round(lng, 6), "radius_m": radius}


def save_branches(db: Session, items: list[dict], who: str) -> list[Branch]:
    """The whole list, as the page keeps it: a branch by its id when it has one, else new; one left out is removed."""
    seen: set[str] = set()
    cleaned = []
    for order, item in enumerate(items):
        name = str(item.get("name") or "").strip()[:80]
        if not name:
            raise ValueError("A branch needs a name.")
        if name.lower() in seen:
            raise ValueError(f"{name} is listed twice.")
        seen.add(name.lower())
        spots = [_check_spot(spot, name) for spot in (item.get("spots") or [])]
        if len(spots) > SPOTS_A_BRANCH:
            raise ValueError(f"{name}: a branch has up to {SPOTS_A_BRANCH} locations.")
        cleaned.append({"id": str(item.get("id") or ""), "name": name, "active": bool(item.get("active", True)), "order": order,
                        "spots": spots})
    existing = {branch.id: branch for branch in branches(db)}
    kept: list[Branch] = []
    now = utcnow()
    for item in cleaned:
        branch = existing.pop(item["id"], None) if item["id"] else None
        if branch is None:
            branch = Branch(name=item["name"])
            db.add(branch)
        branch.name, branch.active, branch.order, branch.updated_by, branch.updated_at = item["name"], item["active"], item["order"], who, now
        for spot in list(branch.spots):
            db.delete(spot)
        branch.spots = [Spot(order=at, **spot) for at, spot in enumerate(item["spots"])]
        kept.append(branch)
    for gone in existing.values():
        db.delete(gone)
    db.flush()
    return kept


# ---- the roster: shifts and their hours ----

def shift_response(shift: Shift) -> dict:
    return {"id": shift.id, "name": shift.name, "start": shift.start, "end": shift.end, "hours": shift.hours,
            "weekly_offs": shift.weekly_offs, "active": shift.active, "updated_by": shift.updated_by}


def shifts(db: Session) -> list[Shift]:
    return db.query(Shift).order_by(Shift.order, Shift.name).all()


def _hours_of(category: str) -> int | None:
    found = re.search(r"(\d{1,2})\s*h", category or "", re.I)
    return int(found.group(1)) if found else None


def seed_shifts(db: Session, drivers: list[DriverRow]) -> int:
    """The shifts and hours Truein holds, copied once so the roster starts full: one row a shift name the
    driver master carries, its hours from the drivers' category. Nothing is seeded a second time."""
    if db.query(func.count(Shift.id)).scalar():
        return 0
    found: dict[str, dict] = {}
    for driver in drivers:
        name = (driver.shift or "").strip()
        if not name or driver.status == "Deactive":
            continue
        hours = _hours_of(driver.category)
        row = found.setdefault(name, {"hours": {}, "drivers": 0})
        row["drivers"] += 1
        if hours:
            row["hours"][hours] = row["hours"].get(hours, 0) + 1
    for order, (name, row) in enumerate(sorted(found.items(), key=lambda one: -one[1]["drivers"])):
        hours = max(row["hours"], key=row["hours"].get) if row["hours"] else 12
        db.add(Shift(name=name[:80], start="", end="", hours=hours, weekly_offs=HOURS_OF.get(hours, 4), order=order,
                     updated_by="seed from Truein", updated_at=utcnow()))
    db.flush()
    return len(found)


def _clock(text: str, what: str) -> str:
    text = str(text or "").strip()
    if not text:
        return ""
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", text):
        raise ValueError(f"{what} is a time like 08:00.")
    return text


def save_shifts(db: Session, items: list[dict], who: str) -> list[Shift]:
    seen: set[str] = set()
    cleaned = []
    for order, item in enumerate(items):
        name = str(item.get("name") or "").strip()[:80]
        if not name:
            raise ValueError("A shift needs a name.")
        if name.lower() in seen:
            raise ValueError(f"{name} is listed twice.")
        seen.add(name.lower())
        try:
            hours = int(item.get("hours") or 0)
            offs = int(item.get("weekly_offs") if item.get("weekly_offs") not in (None, "") else HOURS_OF.get(hours, 4))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{name}: the hours and the weekly offs are whole numbers.") from exc
        if not 4 <= hours <= 16:
            raise ValueError(f"{name}: the hours a day are 4 to 16.")
        if not 0 <= offs <= 10:
            raise ValueError(f"{name}: the weekly offs a month are 0 to 10.")
        cleaned.append({"id": str(item.get("id") or ""), "name": name, "start": _clock(item.get("start"), f"{name}: the start"),
                        "end": _clock(item.get("end"), f"{name}: the end"), "hours": hours, "weekly_offs": offs,
                        "active": bool(item.get("active", True)), "order": order})
    existing = {shift.id: shift for shift in shifts(db)}
    kept: list[Shift] = []
    now = utcnow()
    for item in cleaned:
        shift = existing.pop(item["id"], None) if item["id"] else None
        if shift is None:
            shift = Shift(name=item["name"])
            db.add(shift)
        for key in ("name", "start", "end", "hours", "weekly_offs", "active", "order"):
            setattr(shift, key, item[key])
        shift.updated_by, shift.updated_at = who, now
        kept.append(shift)
    for gone in existing.values():
        db.delete(gone)
    db.flush()
    return kept


# ---- the geofence ----

def distance_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Metres between two points on the ground (haversine)."""
    radius = 6_371_000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi, d_lambda = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(a))


# ---- the geofence: one rule for a driver's punch and a cab's position ----
# The user, 29 Dec 2026: "Use same geofencin for vehicle that you will use for driver attendance". So the
# spots of the Attendance master, the nearest of them and the test of being inside it are written once, here,
# and the fleet (a cab's Location, "At the hub") calls these and nothing of its own.

def active_spots(db: Session) -> list[tuple[Branch, Spot]]:
    """Every spot of an active branch, read once so a whole fleet can be tested against them."""
    return [(branch, spot) for branch in branches(db) if branch.active for spot in branch.spots]


def nearest_of(spots: list[tuple[Branch, Spot]], lat: float | None, lng: float | None) -> tuple[Branch, Spot, float] | None:
    """The closest of the spots to a position, with the distance; None with no position or no spots."""
    if lat is None or lng is None:
        return None
    best = None
    for branch, spot in spots:
        found = distance_m(lat, lng, spot.lat, spot.lng)
        if best is None or found < best[2]:
            best = (branch, spot, found)
    return best


def nearest_spot(db: Session, lat: float | None, lng: float | None) -> tuple[Branch, Spot, float] | None:
    """The closest spot of an active branch to a position, with the distance; None with no position or no spots."""
    return nearest_of(active_spots(db), lat, lng)


def inside(spot: Spot, found: float, accuracy: float | None = None) -> bool:
    """Within the spot's radius, forgiving a phone's own stated accuracy up to ``ACCURACY_ALLOWANCE``. A tracker
    states none, so a cab is inside when it is within the radius itself."""
    return found <= spot.radius_m + min(accuracy or 0, ACCURACY_ALLOWANCE)


def spot_name(branch: Branch, spot: Spot) -> str:
    """How a spot reads on screen: "Vasant Kunj Hub"; the branch alone when the spot has no name of its own."""
    label = (spot.label or "").strip()
    if not label or label.lower() in ("main", branch.name.strip().lower()):
        return branch.name
    return f"{branch.name} {label}"


def fence_at(spots: list[tuple[Branch, Spot]], lat: float | None, lng: float | None,
             accuracy: float | None = None) -> tuple[Branch, Spot, float] | None:
    """The spot whose geofence the position is inside, by the punch's own rule (the nearest spot, then its
    radius); None outside every one."""
    near = nearest_of(spots, lat, lng)
    return near if near is not None and inside(near[1], near[2], accuracy) else None


def any_spots(db: Session) -> bool:
    return bool(db.query(func.count(Spot.id)).scalar())


# ---- the punches ----

def punch_response(row: Punch) -> dict:
    local = lambda when: (when + IST_OFFSET).strftime("%H:%M") if when else ""
    return {"id": row.id, "kind": row.kind, "day": row.day.isoformat(), "time": local(row.punched_at),
            "device_time": local(row.device_at), "late": row.late, "within": row.within,
            "branch": row.branch_name, "spot": row.spot_label, "distance_m": row.distance_m, "accuracy_m": row.accuracy_m,
            "lat": row.lat, "lng": row.lng, "has_selfie": bool(row.proof_key or row.proof_name),
            "note": row.note, "punched_at": row.punched_at.isoformat() + "Z",
            # HR's hand on it: what it was, who changed it and why; a removed punch is shown struck through.
            "source": row.source or "phone", "original_time": local(row.original_at), "edited_by": row.edited_by,
            "edit_reason": row.edit_reason or "", "removed": bool(row.removed), "removed_by": row.removed_by,
            "remove_reason": row.remove_reason or ""}


def _live(query):
    """Only the punches that stand: a removed one is kept for the audit and counts for nothing."""
    return query.filter(Punch.removed.is_(False))


def last_punch(db: Session, key: str, now: datetime) -> Punch | None:
    """The driver's last punch of the last 20 hours: what an In or an Out is judged against."""
    return (_live(db.query(Punch).filter(Punch.driver_key == key, Punch.punched_at >= now - PAIR_WITHIN))
            .order_by(Punch.punched_at.desc()).first())


def punch(db: Session, driver: DriverRow, kind: str, lat: float | None, lng: float | None, accuracy_m: float | None,
          device_at: datetime | None, now: datetime | None = None) -> Punch:
    """Record an In or an Out. Refused when it makes no sequence (an In on an In, an Out with no In); a punch
    outside every spot is kept and marked, for HR to see. The caller keeps the selfie on the row."""
    if kind not in KINDS:
        raise ValueError("A punch is in or out.")
    now = now or utcnow()
    key = id_key(driver.truein_id)
    last = last_punch(db, key, now)
    if kind == IN and last is not None and last.kind == IN:
        raise ValueError(f"You punched in at {(last.punched_at + IST_OFFSET):%H:%M} already. Punch out first.")
    if kind == OUT and (last is None or last.kind != IN):
        raise ValueError("Punch in first: there is no duty open to punch out of.")
    day = (last.day if kind == OUT else (now + IST_OFFSET).date())
    accuracy = int(min(max(accuracy_m, 0), 100_000)) if accuracy_m is not None else None
    row = Punch(driver_key=key, driver_id=driver.truein_id, driver_name=driver.name, kind=kind, day=day, punched_at=now,
                device_at=device_at, lat=lat, lng=lng, accuracy_m=accuracy, late=bool(device_at and now - device_at > LATE_AFTER))
    near = nearest_spot(db, lat, lng)
    if near is not None:
        branch, spot, found = near
        row.branch_id, row.branch_name, row.spot_label, row.distance_m = branch.id, branch.name, spot.label, int(round(found))
        row.within = inside(spot, found, accuracy)
        row.note = "" if row.within else f"{row.distance_m:,} m from {branch.name} ({spot.label}): outside the geofence."
    elif lat is None or lng is None:
        row.within, row.note = False, "No position came with the punch."
    else:
        row.within, row.note = True, "No branch location is set up yet, so every punch counts."
    db.add(row)
    db.flush()
    return row


def today_of(db: Session, driver: DriverRow, now: datetime | None = None) -> dict:
    """The driver's open duty and his punches of the day, for his home."""
    now = now or utcnow()
    key = id_key(driver.truein_id)
    last = last_punch(db, key, now)
    day = last.day if last is not None else (now + IST_OFFSET).date()
    rows = _live(db.query(Punch).filter(Punch.driver_key == key, Punch.day == day)).order_by(Punch.punched_at).all()
    first_in = next((row for row in rows if row.kind == IN), None)
    last_out = next((row for row in reversed(rows) if row.kind == OUT), None)
    return {"day": day.isoformat(), "open": bool(last is not None and last.kind == IN),
            "in": punch_response(first_in) if first_in else None, "out": punch_response(last_out) if last_out else None,
            "punches": [punch_response(row) for row in rows], "geofence": any_spots(db)}


def month_rows(db: Session, start: date, end: date) -> dict:
    """Every app punch of the days, one entry a driver a day, for HR's side-by-side with Truein."""
    rows = db.query(Punch).filter(Punch.day >= start, Punch.day <= end).order_by(Punch.day, Punch.punched_at).all()
    by_driver: dict[str, dict] = {}
    names: dict[str, str] = {}
    for row in rows:
        names.setdefault(row.driver_key, row.driver_name)
        days = by_driver.setdefault(row.driver_key, {})
        cell = days.setdefault(row.day.isoformat(), {"in": None, "out": None, "extra": 0, "outside": 0, "late": 0, "removed": [],
                                                     "edited": 0})
        shown = punch_response(row)
        if row.removed:
            cell["removed"].append(shown)
            continue
        cell["edited"] += 1 if (row.edited_by or row.source == "hr") else 0
        if cell[row.kind] is None:
            cell[row.kind] = shown
        else:
            cell["extra"] += 1
            if row.kind == OUT:
                cell[row.kind] = shown        # the last Out of the day closes it
        cell["outside"] += 0 if row.within else 1
        cell["late"] += 1 if row.late else 0
    return {"from": start.isoformat(), "to": end.isoformat(), "rows": by_driver, "names": names,
            "punches": sum(1 for row in rows if not row.removed), "geofence": any_spots(db)}


# ---- HR's hand: correct a time, add a punch the driver could not make, remove a wrong one ----
# Every change needs a reason and keeps what was there: the register is going to decide pay one day, and a
# figure that moved with no trace is one nobody can defend to a driver.

def _reason(text: str) -> str:
    reason = " ".join(str(text or "").split())[:200]
    if len(reason) < 3:
        raise ValueError("Say why, in a few words: it is kept with the punch.")
    return reason


def _at_ist(day: date, clock: str) -> datetime:
    """A day and a time as India reads them, as the UTC moment the table keeps."""
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(clock or "").strip()):
        raise ValueError("The time is HH:MM, like 08:30.")
    hours, minutes = (int(part) for part in clock.strip().split(":"))
    return datetime.combine(day, datetime.min.time()).replace(hour=hours, minute=minutes) - IST_OFFSET


def _after_its_in(db: Session, driver_key: str, day: date, kind: str, when: datetime) -> datetime:
    """An Out belongs to its In's day, so a night shift's Out is after midnight: a clock time at or before the day's
    In is the next morning's. Taken as the same day it stood before its own In, and the duty never closed."""
    if kind != "out":
        return when
    came = _live(db.query(Punch).filter(Punch.driver_key == driver_key, Punch.day == day, Punch.kind == "in")).order_by(Punch.punched_at).first()
    if came is None or when > came.punched_at:
        return when
    if when + timedelta(days=1) - came.punched_at > PAIR_WITHIN:
        raise ValueError(f"The Out cannot be before the In at {(came.punched_at + IST_OFFSET):%H:%M}.")
    return when + timedelta(days=1)


def correct(db: Session, row: Punch, clock: str, reason: str, who: str) -> Punch:
    """A new time for a punch; the first correction keeps the original. The day stays the day."""
    if row.removed:
        raise ValueError("That punch was deleted. Add a new one instead.")
    reason = _reason(reason)
    when = _after_its_in(db, row.driver_key, row.day, row.kind, _at_ist(row.day, clock))
    if row.original_at is None:
        row.original_at = row.punched_at
    row.punched_at, row.edited_by, row.edited_at, row.edit_reason = when, who, utcnow(), reason
    db.flush()
    return row


def add_by_hr(db: Session, driver: DriverRow, day: date, kind: str, clock: str, reason: str, who: str) -> Punch:
    """A punch the driver could not make -- a forgotten punch-out, a phone that died. No position and no
    selfie: it says it was HR's, and HR's reason is on it. Counts like any other."""
    if kind not in KINDS:
        raise ValueError("A punch is in or out.")
    reason = _reason(reason)
    when = _after_its_in(db, id_key(driver.truein_id), day, kind, _at_ist(day, clock))
    same = _live(db.query(Punch).filter(Punch.driver_key == id_key(driver.truein_id), Punch.day == day, Punch.kind == kind)).first()
    if same is not None:
        raise ValueError(f"There is already an {kind.capitalize()} on {day:%d %b} at {(same.punched_at + IST_OFFSET):%H:%M}. Correct that one instead.")
    row = Punch(driver_key=id_key(driver.truein_id), driver_id=driver.truein_id, driver_name=driver.name, kind=kind, day=day,
                punched_at=when, device_at=None, within=True, late=False, source="hr",
                note=f"Added by HR: {reason}", edited_by=who, edited_at=utcnow(), edit_reason=reason)
    db.add(row)
    db.flush()
    return row


def remove(db: Session, row: Punch, reason: str, who: str) -> Punch:
    """Marked removed, never deleted: it counts for nothing and the audit still reads."""
    if row.removed:
        raise ValueError("That punch is already deleted.")
    row.removed, row.removed_by, row.removed_at, row.remove_reason = True, who, utcnow(), _reason(reason)
    db.flush()
    return row
