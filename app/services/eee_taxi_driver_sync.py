"""Keep the EEE-Taxi driver master a copy of Truein's staff list, and read today's attendance.

Truein is where a driver is hired and where they are marked inactive, so the
master follows its list. The Truein cron refreshes the copy when the last
attempt is older than ``SYNC_EVERY``. Details Truein does not hold (licence
number and expiry, alternate mobile, availability, branch, emergency contact) are
carried over from the row the driver had before. The licence is ours since 26 Dec
2026 (the user: "DL, DL expiry, emergency contact ... to be under our control"):
Truein keeps ONE government ID a person, so a driver entered there with an Aadhaar
had no licence number here and nowhere to type one. Truein's licence number and
validity now only fill a box that is still empty. Since 15
Dec 2026 everything useful Truein holds is copied (designation, date of birth,
blood group, marital status, qualification, hours category, staff type,
contractor, deactive reason, last working day, the ID's type, Truein's photo link).
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta

from loguru import logger
from sqlalchemy.orm import Session

from app.config import settings
from app.models import EeeTaxiDriverMaster
from app.services.eee_taxi_drivers import DRIVERS, DriverRow, DriverRows, get_driver_rows
from app.services.eee_taxi_mis import id_key, name_key, normalize_phone
from app.services.truein import TrueinError, fetch_punches, fetch_staff, is_configured
from app.utils.clock import utcnow

SYNC_EVERY = timedelta(minutes=settings.truein_sync_minutes)
ATTENDANCE_EVERY = timedelta(minutes=settings.truein_attendance_minutes)   # Truein allows one punches call every 40 seconds, shared with AppSheet
IST_OFFSET = timedelta(minutes=330)
EDITOR = "Truein sync"
LICENCE_ID_TYPES = ("driving license", "driving licence")
KEPT_FIELDS = ("alternate_mobile", "availability", "branch", "dl_number", "dl_expiry", "emergency_contact_name",
               "emergency_contact_number", "emergency_contact_relationship", "part_time_share", "room_charge",
               "uber_name")


def _text(value: object, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _date(value: object) -> str:
    """Truein's '2024-02-05' as the master's '05/02/2024'."""
    try:
        return datetime.strptime(str(value or "")[:10], "%Y-%m-%d").strftime("%d/%m/%Y")
    except ValueError:
        return ""


def _clock(value: object) -> str:
    """'2026-11-26 09:12:33' as '09:12'; '-' (not clocked out) as ''."""
    text = str(value or "")
    return text[11:16] if len(text) >= 16 and text[13] == ":" else ""


def _id_number(truein_id: str) -> str:
    """The running number at the end of a Truein ID ('EEED/VK/NIPS/0506' -> '506')."""
    return (re.findall(r"\d+", truein_id or "") or [""])[-1].lstrip("0")


def _licence_number(person: dict) -> str:
    """Truein keeps one ID per person; it is copied only when that ID is the driving licence."""
    if str(person.get("id_type") or "").strip().lower() not in LICENCE_ID_TYPES:
        return ""
    return re.sub(r"[\s-]+", "", str(person.get("id_number") or "")).upper()[:40]


def rows_from_truein(staff: list[dict], old_rows: list[DriverRow]) -> list[DriverRow]:
    """One master row per person in Truein, with the web app's own details kept from their old row."""
    by_id = {id_key(row.truein_id): row for row in old_rows if id_key(row.truein_id)}
    # A driver whose ID was mistyped in the old master is still the same mobile and name.
    by_person = {(normalize_phone(row.mobile), name_key(row.name)): row for row in old_rows if normalize_phone(row.mobile)}
    # ... or, when the name was spelled differently too, the same mobile and the same number in the ID.
    by_number = {(normalize_phone(row.mobile), _id_number(row.truein_id)): row for row in old_rows
                 if normalize_phone(row.mobile) and _id_number(row.truein_id)}
    rows, seen, used_ids = [], set(), set()
    for person in staff:
        truein_id, name = _text(person.get("empId"), 40), _text(person.get("name"), 120)
        key = id_key(truein_id)
        if not key or not name or key in seen:
            continue
        seen.add(key)
        mobile = normalize_phone(str(person.get("mobile") or ""))[:20]
        old = by_id.get(key) or by_person.get((mobile, name_key(name))) or by_number.get((mobile, _id_number(truein_id)))
        driver_id = old.driver_id if old and old.driver_id not in used_ids else hashlib.sha1(key.encode()).hexdigest()[:8]
        used_ids.add(driver_id)
        kept = {field: getattr(old, field) for field in KEPT_FIELDS} if old else {}
        licence = str(person.get("id_type") or "").strip().lower() in LICENCE_ID_TYPES
        # The licence is kept here: Truein's number and validity only fill a box nobody has filled yet.
        kept["dl_number"] = kept.get("dl_number") or _licence_number(person)
        kept["dl_expiry"] = kept.get("dl_expiry") or (_date(person.get("valid_until_date")) if licence else "")
        rows.append(DriverRow(
            driver_id=driver_id, name=name, truein_id=truein_id, mobile=mobile,
            father_name=_text(person.get("father_name"), 120), email=_text(person.get("email"), 254),
            status="Active" if str(person.get("status") or "").strip().lower() == "active" else "Deactive",
            department=_text(person.get("department"), 80), date_of_joining=_date(person.get("joining_date")),
            gender=_text(person.get("gender"), 10).upper(), shift=_text(person.get("shift_code"), 80),
            designation=_text(person.get("designation"), 80), date_of_birth=_date(person.get("dob")),
            blood_group=_text(person.get("blood_group"), 10).upper(), marital_status=_text(person.get("marital_status"), 20),
            qualification=_text(person.get("qualification"), 80).upper(), category=_text(person.get("category"), 80),
            staff_type=_text(person.get("staff_type"), 40), contractor=_text(person.get("contractor"), 120),
            deactive_reason=_text(person.get("deactive_reason"), 120), last_working_day=_date(person.get("last_working_day")),
            id_type=_text(person.get("id_type"), 40).lower(),
            id_number="" if licence else re.sub(r"\s+", "", str(person.get("id_number") or ""))[:40],
            truein_photo=_text(person.get("staff_pic"), 300) if str(person.get("staff_pic") or "").startswith("https://") else "",
            **kept,
        ))
    return rows


def _stored(db: Session) -> EeeTaxiDriverMaster:
    stored = db.get(EeeTaxiDriverMaster, 1)
    if stored is None:
        stored = EeeTaxiDriverMaster(id=1, rows=[])
        db.add(stored)
    return stored


def sync_drivers(db: Session) -> dict:
    """Bring the master to Truein's list. A failed or empty reply leaves the master as it was.

    Only what Truein changed is written (Q-18): a driver who joined or left, and of the others the columns that differ
    from the list read before Truein was asked. A room charge or a part time share somebody saved while Truein was
    answering is not put back to what it was, which the whole list written at once used to do."""
    stored = _stored(db)
    # The attempt is recorded first, so a second request arriving now does not also ask Truein.
    stored.synced_at = utcnow()
    db.commit()
    old = get_driver_rows(db)
    db.commit()   # the read is over: no database session is held through the call to Truein
    try:
        new = DriverRows(rows=rows_from_truein(fetch_staff(), old)).rows
        if not new:
            raise TrueinError("Truein returned no staff.")
        if len(new) * 2 < len(old):
            raise TrueinError(f"Truein returned only {len(new)} staff against {len(old)} in the master; not replaced.")
    except (TrueinError, ValueError) as exc:
        logger.warning("Truein driver sync failed: {}", exc)
        stored.sync_error = str(exc)[:255]
        db.commit()
        return {"ok": False, "error": stored.sync_error}
    before = {row.driver_id: row for row in old}
    kept = [row for row in new if row.driver_id in before]
    result = {"ok": True, "drivers": len(new), "added": len(new) - len(kept), "removed": len(old) - len(kept),
              "changed": sum(1 for row in kept if row != before[row.driver_id])}
    if result["added"] or result["removed"] or result["changed"]:
        DRIVERS.write(db, old, new, EDITOR)
    stored.sync_error = None
    # A rental driver Truein has deactivated gives his cab back (app.services.eee_taxi_rental).
    from app.services.eee_taxi_rental import release_deactivated
    result["released"] = release_deactivated(db, new, EDITOR)
    db.commit()
    return result


def sync_if_stale(db: Session) -> None:
    """Refresh from Truein when the last attempt is older than ``SYNC_EVERY``; never fails the caller.

    Called by the Truein cron alone since 24 Dec 2026. Until then every list page (challans, entries, the MIS,
    HR, the drivers) called it inside the request, holding its database session through a 20 s Truein call
    whenever the master was stale: under load each such request pinned one of the pooler's few backends. The
    cron runs every 15 minutes, so a page is never more than that behind, and holds nothing anyone is waiting on.
    """
    if not is_configured():
        return
    stored = db.get(EeeTaxiDriverMaster, 1)
    if stored is not None and stored.synced_at and utcnow() - stored.synced_at < SYNC_EVERY:
        return
    sync_drivers(db)


def attendance_today(db: Session, refresh: bool = False) -> dict[str, dict[str, str]]:
    """Who has clocked in today: ``{Truein ID without punctuation: {"in": "09:12", "out": ""}}``.

    The copy kept on the master row. With ``refresh`` (the Truein cron, every 15 minutes) it is read from
    Truein when older than ``ATTENDANCE_EVERY``; a page never asks Truein itself (24 Dec 2026, as sync_if_stale),
    and when Truein refuses the last copy of today is served.
    """
    stored = db.get(EeeTaxiDriverMaster, 1)
    if stored is None:
        return {}
    now = utcnow()
    today = now + IST_OFFSET
    saved = stored.attendance or {}
    fresh = stored.attendance_at and now - stored.attendance_at < ATTENDANCE_EVERY
    if refresh and is_configured() and not (fresh and saved.get("day") == today.date().isoformat()):
        stored.attendance_at = now
        db.commit()
        try:
            punches = sorted(fetch_punches(today.date()), key=lambda punch: str(punch.get("inTime") or ""))
            # A person who clocks in twice keeps the later punch.
            staff = {id_key(str(punch.get("empid") or "")): {"in": _clock(punch.get("inTime")), "out": _clock(punch.get("outTime"))}
                     for punch in punches if id_key(str(punch.get("empid") or ""))}
            saved = {"day": today.date().isoformat(), "staff": staff}
            stored.attendance = saved
            db.commit()
        except TrueinError as exc:
            logger.warning("Truein attendance not refreshed: {}", exc)
    return saved.get("staff", {}) if saved.get("day") == today.date().isoformat() else {}
