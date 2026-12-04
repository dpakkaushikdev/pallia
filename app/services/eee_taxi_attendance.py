"""HR attendance register: each person's status for every day of a month, as Truein counts it.

The status of a day is Truein's own count for that day (its summary asked for the single day: 1 present,
0.5 half day, 0 absent), so the register always adds up to the salary sheet. The punch log then says why a
day went wrong: an In with no Out (Truein counts the day absent until HR corrects the punch), an Out with no
In, or a day punched in and out and still counted absent or half.

Truein has no weekly offs marked for these drivers, so a day off and a day absent look the same here.
"""
from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta

from app.services.eee_taxi_drivers import DriverRow
from app.services.eee_taxi_mis import id_key
from app.services.eee_taxi_punches import MISSED, OPEN, PAIRED, punch_days
from app.services.eee_taxi_salary import _number, group_of

PRESENT, HALF, ABSENT, MISSED_OUT, ON_DUTY = "P", "H", "A", "M", "D"
WEEKLY_OFF, LEAVE, HOLIDAY, NOT_ON_ROLLS, NOT_IN_YET, NOT_YET = "O", "L", "PH", "N", "Y", ""
FIX, CHECK = "fix", "check"   # fix: a punch to correct in Truein. check: counted as it stands, worth a look.
_DAYS_OFF = (("weekly_off_days", WEEKLY_OFF), ("leave_days", LEAVE), ("holiday_days", HOLIDAY))


def _date(text: object) -> date | None:
    """A date as the driver master ('05/02/2024') or Truein ('2024-02-05') writes it; None for '0000-00-00'."""
    for layout in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(text or "").strip()[:10], layout).date()
        except ValueError:
            continue
    return None


def _hours(row: dict) -> str:
    hours = str(row.get("worked_hours") or "").strip()
    return "" if hours in ("", "0", "0:00", "00:00") else hours


def _absent_day(row: dict, punch: dict, is_today: bool) -> tuple[str, str, str, str]:
    """(code, flag, kind, note) for a day Truein counts as 0."""
    for field, code in _DAYS_OFF:
        if _number(row.get(field)) > 0:
            return code, "", "", ""
    if punch.get("state") == MISSED:
        return (MISSED_OUT, FIX, "No punch-out",
                f"In at {punch['in']} and no punch-out. Truein counts the day absent until the Out is added.")
    if punch.get("state") == OPEN:
        return ON_DUTY, "", "", f"On duty since {punch['in']}."
    if punch.get("orphan_out") and not punch.get("state"):
        return ABSENT, FIX, "Out with no In", f"Out at {punch['orphan_out']} with no In before it. Truein counts the day absent."
    if punch.get("state") == PAIRED and is_today:
        return ABSENT, "", "", f"In at {punch['in']}, out at {punch['out']}. Truein has not counted today yet."
    if punch.get("state") == PAIRED:
        return (ABSENT, CHECK, "Punched but absent",
                f"In at {punch['in']}, out at {punch['out']}, {_hours(row) or 'no'} hours worked, and still counted absent.")
    return (NOT_IN_YET if is_today else ABSENT), "", "", ""


def _cell(row: dict | None, punch: dict, day: date, today: date, joined: date | None) -> tuple[str, dict]:
    """A day's code and what is known about it (``in``, ``out``, ``hours``, and ``flag`` + ``note`` when it needs a look)."""
    if row is None and not punch:
        return NOT_ON_ROLLS, {}
    row = row or {}   # punched on a day Truein's summary does not list the person: the punch must still be seen
    present, left = _number(row.get("present_days")), _date(row.get("last_working_day"))
    # A day outside the joining and leaving dates is blank only when nothing happened on it: a punch on such
    # a day (the dates in Truein can be wrong) must still be seen.
    if present <= 0 and not punch and ((joined and day < joined) or (left and day > left)):
        return NOT_ON_ROLLS, {}
    code, flag, note = PRESENT, "", ""
    if present <= 0:
        code, flag, _, note = _absent_day(row, punch, day == today)
    elif present < 1 and day == today:
        code, note = HALF, "Half a day so far: today is still running."
    elif present < 1:
        code, flag, note = HALF, CHECK, f"Half day: {_hours(row) or 'no'} hours worked."
    known = {"in": punch.get("in", ""), "out": punch.get("out", ""), "hours": _hours(row), "flag": flag, "note": note}
    return code, {key: value for key, value in known.items() if value}


def _kind(code: str, info: dict) -> str:
    if code == MISSED_OUT:
        return "No punch-out"
    if code == HALF:
        return "Half day"
    return "Out with no In" if info.get("flag") == FIX else "Punched but absent"


def _best_rows(rows: list[dict]) -> dict[str, dict]:
    """One row a person: someone listed under two sites keeps the row with more of the day present."""
    best: dict[str, dict] = {}
    for row in rows:
        key = id_key(str(row.get("emp_id") or ""))
        if key and (key not in best or _number(row.get("present_days")) > _number(best[key].get("present_days"))):
            best[key] = row
    return best


def _person(key: str, daily: dict[date, dict[str, dict]], punches: dict[date, dict], driver: DriverRow | None,
            days: list[date], read_to: date, today: date) -> dict:
    first = next(rows[key] for rows in daily.values() if key in rows)
    truein_id = str(first.get("emp_id") or "").strip()
    joined = _date(driver.date_of_joining) if driver else None
    codes, info = [], {}
    for day in days:
        if day > read_to:
            codes.append(NOT_YET)
            continue
        code, known = _cell(daily.get(day, {}).get(key), punches.get(day, {}), day, today, joined)
        codes.append(code)
        if known:
            info[str(day.day)] = known
    present = sum(_number(daily.get(day, {}).get(key, {}).get("present_days"))
                  for day, code in zip(days, codes) if code in (PRESENT, HALF))
    return {
        "truein_id": truein_id, "name": driver.name if driver else str(first.get("name") or ""),
        "group": group_of(truein_id, str(first.get("department") or "").strip() or (driver.department if driver else "")), "category": str(first.get("category") or ""),
        "left": bool(driver and driver.status == "Deactive"), "codes": codes, "info": info,
        "present": int(present) if float(present).is_integer() else present,
        "half_days": codes.count(HALF), "absent": codes.count(ABSENT) + codes.count(MISSED_OUT),
        "fix": sum(1 for known in info.values() if known.get("flag") == FIX),
        "check": sum(1 for known in info.values() if known.get("flag") == CHECK),
    }


def _corrections(rows: list[dict], start: date) -> list[dict]:
    found = [{"truein_id": row["truein_id"], "name": row["name"], "date": start.replace(day=int(day)).isoformat(),
              "day": int(day), "flag": known["flag"], "kind": _kind(row["codes"][int(day) - 1], known), "text": known["note"]}
             for row in rows for day, known in row["info"].items() if known.get("flag")]
    # What must be fixed first, then the newest day first.
    return sorted(found, key=lambda item: (item["flag"] != FIX, -item["day"], item["name"].lower()))


def attendance_register(daily: dict[date, list[dict]], punches: list[dict] | None, drivers: list[DriverRow],
                        start: date, today: date, now: datetime) -> dict:
    """The register for the month beginning ``start``.

    ``daily`` is Truein's summary of each single day read so far (``truein.fetch_daily_summaries``); ``punches``
    is the punch log from the day before ``start`` to the day after the last day read, or None when it could not
    be read (the days still show, without the reasons). ``now`` is the time in India, as the punch times are.
    """
    month_days = calendar.monthrange(start.year, start.month)[1]
    days = [start + timedelta(days=number) for number in range(month_days)]
    read_to = min(days[-1], today)
    by_day = {day: _best_rows(rows) for day, rows in daily.items()}
    by_punch = punch_days(punches or [], start, read_to, now)
    by_driver = {id_key(driver.truein_id): driver for driver in drivers if id_key(driver.truein_id)}
    keys = {key for rows in by_day.values() for key in rows}
    rows = sorted((_person(key, by_day, by_punch.get(key, {}), by_driver.get(key), days, read_to, today) for key in keys),
                  key=lambda row: (row["name"].lower(), row["truein_id"]))
    corrections = _corrections(rows, start)
    in_today = None
    if start <= today <= days[-1]:
        in_today = sum(1 for row in rows if row["codes"][today.day - 1] in (PRESENT, HALF, ON_DUTY))
    return {
        "month": f"{start:%Y-%m}", "from": start.isoformat(), "to": days[-1].isoformat(), "read_to": read_to.isoformat(),
        "today": today.isoformat() if in_today is not None else "",
        "days": [{"date": day.isoformat(), "day": day.day, "weekday": f"{day:%a}"} for day in days],
        "punches_read": punches is not None, "rows": rows, "corrections": corrections,
        "totals": {"people": len(rows), "fix": sum(row["fix"] for row in rows),
                   "fix_people": sum(1 for row in rows if row["fix"]), "check": sum(row["check"] for row in rows),
                   "in_today": in_today},
    }
