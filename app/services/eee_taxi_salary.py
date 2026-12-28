"""HR salary sheet: what each driver has earned for the hours they worked.

Attendance comes from Truein's summary for the dates asked for (so a punch HR
corrects in Truein shows the next time the sheet is read); the driver's
group and joining date come from the driver master, itself a copy of Truein.
Rules, as HR gave them on 25 Nov 2026:

- Base salary 20,000 a month; 21,000 for NIPS drivers (Truein ID EEED/VK/NIPS/...).
- A 15-hour driver has 8 weekly offs a month, a 12-hour or 11-hour driver has 4.
  The days to work are the days of the month less those offs (22/23 or 26/27;
  20/21 or 24/25 in February). They are worked out in one place, ``_row``, and the
  month's hours, the pay of an hour, the attendance incentive and the driver room
  charge all follow from them (the user, 7 Dec 2026).
  The hours are those of the driver's category in Truein ("12 hours",
  "15 hours"), as HR asked on 2 Dec 2026. The shift is used only when the
  category names no hours ("Other", "Contract"), and the row then says so.
- Pay is by the hour (HR, 2 Dec 2026). The month's hours are the days to work x the category's hours
  (22 x 15 = 330), and an hour is worth base / those hours (20,000 / 330 = 60.61). A driver present 10
  days owes 150 hours: having worked 120 he is paid for 120; having worked 160 he is paid for 150 and
  the other 10 are overtime at 60 an hour. Hours past the month's own hours are overtime as well.
- Attendance incentive (3,000; Tata Play 1,000) on completing the days to work.
- No salary for Daily Rental drivers (HR, 2 Dec 2026): they run our taxi on rent and pay us a fixed rent.
- Part Time drivers are paid 35% of their Trip Fare in the MIS for the dates, and nothing else (HR, 2 Dec 2026):
  no base, no overtime, no incentive. Hired cabs' trips are nobody's.
- Tata Play drivers get 35% of their Trip Fare in the MIS on top of their salary (HR, 3 Dec 2026).
- Quality incentive (2,000; Tata Play 1,000): the attendance incentive must be earned and the driver must have
  no challan with this debit month in the challan register. One kind is let off: a parking challan of up to 500.
  Penalties are to count as well once they are kept in the system.
- Senior driver incentive: 2,000 when the date of joining is a year old and the month's Trip Fare in the MIS is
  65,000 or more; Tata Play 1,000 when the date of joining is a year old and the driver was present at least
  20 days in the month (the user, 4 Dec 2026).
  The three incentives are decided on a whole month only.
- Top revenue incentive (HR, 4 Dec 2026): the three drivers of the ETS and ADHOC departments with the most
  revenue in the month (their Trip Fare in the MIS: corporate, Uber and Rapido) get 3,000, 2,000 and 1,000.
  One list for the two departments; decided on a whole month only.
  Both are known by "Daily Rental" / "Part Time" in the person's department or category in Truein.

A day with an In and no Out is counted absent by Truein until HR corrects the punch; those days are pointed
out on the driver's row (see ``eee_taxi_punches``). Pay stays on Truein's own count.

Debit and Credit (the user, 7 Dec 2026): the entries of Operations -> Driver Debit Credit dated in the month
(penalties, salary advances, credits). Net pay = Total - Challan debit - Debit + Credit. Submitting the
salary marks them Debited or Credited; those of a driver with no pay on the sheet become Recoverable. A debit
under a line of the debit credit master marked "Quality incentive: Yes" costs the month's quality incentive.
"""
from __future__ import annotations

import calendar
import io
import math
import re
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal


from app.config import settings
from app.services.eee_taxi_drivers import PART_TIME_SHARE_DEFAULT, DriverRow
from app.services.eee_taxi_mis import id_key
from app.utils.clock import utcnow

# The amounts are settings (app/config.py, salary_*), so a new rate is a variable on Vercel and not a code change.
BASE_SALARY = settings.salary_base
NIPS_BASE_SALARY = settings.salary_base_nips
WEEKLY_OFFS = settings.salary_weekly_offs
DEFAULT_SHIFT_HOURS = 12
OT_RATE = settings.salary_ot_rate   # rupees for an hour of overtime, the same for everyone
ATTENDANCE_INCENTIVE = settings.salary_attendance_incentive
TATA_PLAY_ATTENDANCE_INCENTIVE = settings.salary_attendance_incentive_tata_play
TATA_PLAY, NIPS, STAFF, DRIVER = "Tata Play", "NIPS", "Staff", "Driver"
PART_TIME = "Part Time"
PART_TIME_SHARE = PART_TIME_SHARE_DEFAULT   # per cent of the Trip Fare in the MIS, when the driver master has none
TATA_PLAY_SHARE = settings.salary_tata_play_share   # per cent of a Tata Play driver's Trip Fare in the MIS, on top of the salary
QUALITY_INCENTIVE, TATA_PLAY_QUALITY_INCENTIVE = settings.salary_quality_incentive, settings.salary_quality_incentive_tata_play
PARKING_CHALLAN_LET_OFF = settings.salary_parking_challan_let_off   # a parking challan of up to this much does not cost the quality incentive
SENIOR_INCENTIVE, TATA_PLAY_SENIOR_INCENTIVE = settings.salary_senior_incentive, settings.salary_senior_incentive_tata_play
TATA_PLAY_SENIOR_DAYS = settings.salary_senior_days_tata_play      # days present in the month a Tata Play driver needs for the senior incentive
SENIOR_TRIP_FARE = settings.salary_senior_trip_fare        # the month's Trip Fare a driver (not Tata Play) needs for the senior incentive
TOP_REVENUE_INCENTIVES = settings.salary_top_revenue_incentives   # the month's 1st, 2nd and 3rd driver by revenue ...
TOP_REVENUE_DEPARTMENTS = {"ETS", "ADHOC"}    # ... among those of these departments in Truein
NO_SALARY = {
    "Staff": "Staff: not on the drivers' salary sheet",
    "Daily Rental": "Daily Rental: runs our taxi on rent and pays us, so no salary",
    PART_TIME: f"Part time: paid a share (usually {PART_TIME_SHARE}%) of Trip Fare, but the MIS could not be read just now",
}
EARNED, NOT_EARNED, ON_TRACK, MISSED, FULL_MONTH_NEEDED = "Earned", "Not earned", "On track", "Missed", "Full month needed"
NOT_KNOWN = "Not known"   # what it rests on (the challan register, the MIS) could not be read
WHOLE_MONTH = (FULL_MONTH_NEEDED, 0, "Decided on the whole month")

EXCEL_COLUMNS = [
    ("name", "Name"), ("truein_id", "Truein ID"), ("mobile", "Mobile"), ("group", "Group"), ("department", "Department"),
    ("gender", "Gender"), ("shift", "Shift"), ("shift_hours", "Hours (Truein category)"), ("date_of_joining", "Date of joining"),
    ("status", "Status"), ("days_in_range", "Days in the dates"), ("present_days", "Days present"),
    ("absent_days", "Days absent"), ("worked_hours", "Hours worked"), ("target_days", "Days to work in the month"),
    ("month_hours", "Hours to work in the month"), ("base_salary", "Monthly salary"), ("hour_rate", "Pay per hour"),
    ("hours_due", "Hours to work for the days present"), ("hours_paid", "Hours paid"), ("hours_short", "Hours short"),
    ("attendance_pay", "Pay for hours"), ("ot_hours", "OT hours"), ("ot_pay", "OT pay"),
    ("mis_trips", "Trips in the MIS"), ("trip_fare", "Trip Fare in the MIS"),
    ("share_percent", "Share %"), ("revenue_share", "Share of Trip Fare"), ("incentive_status", "Attendance incentive"),
    ("incentive", "Attendance incentive amount"), ("incentive_grant_text", "HR grant"), ("challans", "Challans debited in the month"),
    ("penalties", "Penalties against the quality incentive"),
    ("quality_status", "Quality incentive"), ("quality", "Quality incentive amount"),
    ("senior_status", "Senior driver incentive"), ("senior", "Senior driver incentive amount"),
    ("top_status", "Top revenue incentive"), ("top", "Top revenue incentive amount"), ("top_note", "Place by revenue"),
    ("total", "Total"), ("challan_debit", "Challan debit"), ("challan_debit_list", "Challans debited"),
    ("debit", "Debit"), ("debit_penalty", "Debit: penalties"), ("debit_operation_advance", "Debit: operation advance"), ("debit_list", "Debits"),
    ("salary_advance", "Salary advance (HR)"), ("salary_advance_list", "Salary advances"),
    ("maintenance_debit", "Maintenance debit"), ("maintenance_debit_list", "Maintenance debits"),
    ("uniform_debit", "Uniform and kit debit"), ("uniform_debit_list", "Uniform and kit debits"), ("arrear", "Arrear"), ("arrear_list", "Arrears"),
    ("cash_mmt", "MMT cash pending"), ("cash_uber", "Uber cash pending"), ("cash_rapido", "Rapido cash pending"), ("credit", "Credit"), ("credit_list", "Credits"),
    ("room_charge", "Driver room charge"), ("recoverable", "Recoverable"), ("recoverable_list", "Recoverables"), ("adjustment", "Adjustment"), ("adjustment_text", "Adjustment remark"),
    ("net_pay", "Net pay"), ("hold", "Hold amount"), ("hold_text", "Reason for the hold"), ("to_pay", "To pay now"),
    # Empty until the month is submitted: HR fills Salary Paid and Remarks here and gives the sheet back on submitting.
    ("salary_paid", "Salary Paid"), ("paid_later", "Due paid later"), ("salary_due", "Due Amount"), ("paid_remark", "Remarks"),
    ("no_salary", "No salary because"), ("missed_punch_days", "Missed punch-outs"), ("to_check", "To check"),
]
XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _key(text: object) -> str:
    return " ".join(str(text or "").upper().split())


def _number(value: object) -> float:
    try:
        number = float(value or 0)
    except (TypeError, ValueError):
        return 0.0
    return number if math.isfinite(number) else 0.0


def _tidy(value: float) -> int | float:
    """8.0 as 8, 5.5 as 5.5."""
    return int(value) if float(value).is_integer() else round(value, 2)


def _rupees(amount: Decimal) -> int:
    return int(amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


# Tata Play or VK by the driver's department in Truein (the user, 4 Dec 2026): TATA is Tata Play, ETS and ADHOC
# are VK whatever the code says (Akram Ali has a TP code and does ETS and ADHOC duties). NIPS and UDH stay by the
# code. False goes back to the code alone, as before.
GROUP_BY_DEPARTMENT = True


def _department_words(department: object) -> set[str]:
    text = str(department or "").upper().replace("AD HOC", "ADHOC").replace("AD-HOC", "ADHOC")
    return set(re.findall(r"[A-Z]+", text))


def group_of(truein_id: str, department: object = "") -> str:
    """The driver's group: by the code, except Tata Play and VK, which follow the department (TATA, or ETS and
    ADHOC) when ``GROUP_BY_DEPARTMENT`` is on."""
    by_code = group_by_code(truein_id)
    if not GROUP_BY_DEPARTMENT or by_code in (STAFF, NIPS, "UDH"):
        return by_code
    words = _department_words(department)
    if "TATA" in words:
        return TATA_PLAY
    if words & TOP_REVENUE_DEPARTMENTS and by_code == TATA_PLAY:
        return "VK"
    return by_code


def group_by_code(truein_id: str) -> str:
    """'EEED/VK/NIPS/0506' -> NIPS, 'EEED/TP/0012' -> Tata Play, 'EEED/VK/0456' -> VK; anything not EEED is staff."""
    parts = [part for part in str(truein_id or "").upper().split("/") if part]
    if not parts or not parts[0].startswith("EEED"):
        return STAFF
    if len(parts) < 2 or parts[0] != "EEED":
        return DRIVER   # a driver's ID typed without its slashes: still a driver, on the usual rules
    if NIPS in parts:
        return NIPS
    if "UDH" in parts:
        return "UDH"
    return TATA_PLAY if parts[1] == "TP" else parts[1]


def shift_hours_by_name(shifts: list[dict]) -> dict[str, int]:
    """Truein's shifts by code and by name: '12:00' -> 12."""
    found: dict[str, int] = {}
    for shift in shifts:
        match = re.match(r"\s*(\d{1,2})(?::\d{2})?", str(shift.get("duration") or ""))
        if not match:
            continue
        for name in (shift.get("shiftCode"), shift.get("shiftName")):
            if _key(name):
                found[_key(name)] = int(match.group(1))
    return found


def _category_hours(category: object) -> int | None:
    """Truein's staff category ('12 hours', 'Other,12 hours', '15 hours') as a number, when it names one."""
    found = {int(hours) for hours in re.findall(r"(\d{1,2})\s*hours", str(category or "").lower())}
    return found.pop() if len(found) == 1 else None


def _pay_kind(group: str, *places: object) -> str:
    """Who is not on the hourly salary: "Staff", "Daily Rental" or "Part Time" ("" for a salaried driver).
    The last two are as written in the person's department or category in Truein."""
    where = " ".join(" ".join(str(place or "").lower().replace("-", " ").split()) for place in places)
    return "Staff" if group == STAFF else "Daily Rental" if "daily rental" in where else PART_TIME if "part time" in where else ""


def _hours_worked(text: object) -> Decimal:
    """Truein's hours ("371:30") as hours (371.5)."""
    found = re.fullmatch(r"\s*(\d+)(?::(\d{1,2}))?(?::\d{1,2})?\s*", str(text or ""))
    return Decimal(found.group(1)) + Decimal(found.group(2) or 0) / 60 if found else Decimal(0)


def _hours(value: Decimal) -> int | float:
    return _tidy(float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)))


def _day_text(iso_day: str) -> str:
    day = date.fromisoformat(iso_day)
    return f"{day.day} {day:%b}"


def _incentive(present: float, days_over: int, target: int, offs: int, amount: int, start: date,
               full_month: bool) -> tuple[str, int, str]:
    """(status, amount earned, a line of explanation). ``days_over`` leaves out a day still running."""
    if full_month:
        if present >= target:
            return EARNED, amount, f"{_tidy(present)} of {target} days"
        return NOT_EARNED, 0, f"{_tidy(target - present)} days short of {target}"
    if start.day != 1:
        return FULL_MONTH_NEEDED, 0, "Decided on the whole month"
    days_off = max(0.0, days_over - present)
    if days_off <= offs:
        return ON_TRACK, 0, f"{_tidy(days_off)} of {offs} days off used"
    return MISSED, 0, f"{_tidy(days_off)} days off, {offs} allowed"


def _joined(text: object) -> date | None:
    """The date of joining as the driver master ('05/02/2024') or Truein ('2024-02-05') writes it."""
    for layout in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(text or "").strip()[:10], layout).date()
        except ValueError:
            continue
    return None


def _a_year_before(day: date) -> date:
    try:
        return day.replace(year=day.year - 1)
    except ValueError:   # 29 February
        return day.replace(year=day.year - 1, day=28)


def _challan_counts(challan: dict) -> bool:
    """False for the one challan that does not cost the quality incentive: a parking challan of up to 500."""
    parking = "parking" in str(challan.get("offence") or "").lower()
    return not (parking and _number(challan.get("amount")) <= PARKING_CHALLAN_LET_OFF)


def _penalties(entries: list[dict]) -> list[dict]:
    """The driver's penalties of the month that cost the quality incentive: debits under a line of the debit
    credit master marked Yes. A wrong one is removed by an admin; a minus entry does not take it back."""
    return [{"reason": entry["reason"], "amount": entry["amount"]} for entry in entries if entry.get("quality") and entry["amount"] > 0]


def _quality(group: str, attendance: str, challans: list[dict] | None, full_month: bool,
             penalties: list[dict] | tuple = ()) -> tuple[str, int, str]:
    """(status, amount, why) of the quality incentive. ``challans`` are the driver's in the month, None when the
    register could not be read. ``penalties`` are his debits of the month that cost it (``_penalties``)."""
    if not full_month:
        return WHOLE_MONTH
    if attendance != EARNED:
        return NOT_EARNED, 0, "Attendance incentive not earned"
    if challans is None:
        return NOT_KNOWN, 0, "The challan register could not be read"
    counted = [challan for challan in challans if _challan_counts(challan)]
    if counted or penalties:
        why = [f"{len(counted)} challan{'s' if len(counted) > 1 else ''} debited this month"] if counted else []
        if penalties:
            why.append(f"{len(penalties)} penalt{'ies' if len(penalties) > 1 else 'y'} this month: "
                       + ", ".join(f"{penalty['reason']} ({penalty['amount']})" for penalty in penalties))
        return NOT_EARNED, 0, "; ".join(why)
    let_off = len(challans)
    amount = TATA_PLAY_QUALITY_INCENTIVE if group == TATA_PLAY else QUALITY_INCENTIVE
    return EARNED, amount, f"{let_off} parking challan{'s' if let_off > 1 else ''} of up to {PARKING_CHALLAN_LET_OFF} let off" if let_off else "No challans"


def _senior(group: str, joined: date | None, end: date, fare: float | None, full_month: bool,
            present: float) -> tuple[str, int, str]:
    """(status, amount, why) of the senior driver incentive. ``fare`` is the month's Trip Fare in the MIS, None
    when the MIS could not be read; ``present`` the days present in the month."""
    if not full_month:
        return WHOLE_MONTH
    if joined is None:
        return NOT_EARNED, 0, "No date of joining"
    if joined > _a_year_before(end):
        return NOT_EARNED, 0, "Joined less than a year ago"
    if group == TATA_PLAY:
        if present < TATA_PLAY_SENIOR_DAYS:
            return NOT_EARNED, 0, f"{_tidy(present)} of {TATA_PLAY_SENIOR_DAYS} days present"
        return EARNED, TATA_PLAY_SENIOR_INCENTIVE, f"Joined over a year ago, {_tidy(present)} days present"
    if fare is None:
        return NOT_KNOWN, 0, "The MIS could not be read"
    if fare < SENIOR_TRIP_FARE:
        return NOT_EARNED, 0, f"Trip Fare {fare:,.0f} of {SENIOR_TRIP_FARE:,}"
    return EARNED, SENIOR_INCENTIVE, f"Trip Fare {fare:,.0f}"


def _place(rank: int) -> str:
    ending = "th" if 10 <= rank % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(rank % 10, "th")
    return f"{rank}{ending}"


def _in_the_ranking(row: dict) -> bool:
    """A salaried driver of the ETS or ADHOC department. Tata Play drivers are on their own scheme."""
    return row["base_salary"] is not None and row["group"] != TATA_PLAY and bool(_department_words(row["department"]) & TOP_REVENUE_DEPARTMENTS)


def _top_revenue(fare: float, fares: list[float], full_month: bool) -> tuple[str, int, str]:
    """(status, amount, why) of the top revenue incentive. ``fares`` are those of everyone in the ranking, the
    largest first; drivers level on revenue share the place, and the place after them is left empty."""
    rank = fares.index(fare) + 1
    place = f"{_place(rank)} of {len(fares)} by revenue"
    if not full_month:
        return FULL_MONTH_NEEDED, 0, f"Now {place}"
    if not fare:
        return NOT_EARNED, 0, "No revenue in the MIS"
    if rank > len(TOP_REVENUE_INCENTIVES):
        return NOT_EARNED, 0, place
    return EARNED, TOP_REVENUE_INCENTIVES[rank - 1], place


def _with_top_revenue(rows: list[dict], full_month: bool, revenue_read: bool) -> list[dict]:
    """The rows with the top revenue incentive decided for the ETS and ADHOC drivers and added to their total."""
    fares = sorted((row["trip_fare"] for row in rows if _in_the_ranking(row)), reverse=True) if revenue_read else []

    def decided(row: dict) -> dict:
        if not _in_the_ranking(row):
            return row
        status, amount, note = (_top_revenue(row["trip_fare"], fares, full_month) if revenue_read
                                else (NOT_KNOWN, 0, "The MIS could not be read"))
        return {**row, "top_status": status, "top_note": note, "top": amount, "total": row["total"] + amount}

    return [decided(row) for row in rows]


def _entries_listed(entries: list[dict]) -> str:
    return ", ".join(f"{entry['reason']} ({entry['amount']})" for entry in entries)


# What a debit entry is, as eee_taxi_driver_entries.kind_of names it.
PENALTY, SALARY_ADVANCE, OPERATION_ADVANCE, MAINTENANCE, UNIFORM = "penalty", "salary_advance", "operation_advance", "maintenance", "uniform"
CASH_KINDS = ("cash_mmt", "cash_uber", "cash_rapido")   # cash collected on a platform and not handed in
DEBIT_KINDS = (PENALTY, SALARY_ADVANCE, OPERATION_ADVANCE, MAINTENANCE, UNIFORM, *CASH_KINDS)
ARREAR = "arrear"   # a credit under the Arrear line


def _room_charge(month_charge: int, present: float, target: int) -> int:
    """The rent of a driver living in the driver room (the user, 7 Dec 2026): the master's amount a month (1,500)
    for the days to work of his category (26 or 27 for 12 hours), taken for the days present and never more than
    the month's amount."""
    if not month_charge or target <= 0:
        return 0
    return _rupees(Decimal(month_charge) * Decimal(str(min(present, target))) / target)


def _with_debits(row: dict, debits: list[dict], entries: list[dict]) -> dict:
    """What comes off and goes on the driver's pay: the challans whose debit month is this month, the month's
    entries and the driver room charge. The entries are three columns (the user, 7 Dec 2026): Debit (the debits of
    Driver Debit Credit: penalties and operation advances), Salary advance (HR's) and Maintenance debit (those of
    Maintenance -> Maintenance Debit), and a fourth, Uniform and kit debit (those of Operations -> Uniform & Kit).
    Arrears, the credits under the Arrear line, are a column apart from Credit.
    Net pay = Total - Challan debit - Debit - Salary advance - Maintenance debit - Uniform and kit debit + Credit +
    Arrear - Driver room charge - the cash pending of MMT, Uber and Rapido (cash the driver collected on the
    platform and has not handed in; the entries of Operations -> Cash Pending). A driver with no salary from us (Daily Rental, staff) has nothing to take them from."""
    amount = sum(challan["amount"] for challan in debits)
    listed = ", ".join(f"{challan['challan_no']} ({challan['amount']})" for challan in debits)
    taken = [entry for entry in entries if entry["amount_type"] == "Debit"]
    # Cash pending is a column a platform and takes both: a debit is cash owed by the driver, a credit cash owed to him.
    cash_in = [entry for entry in entries if entry.get("kind") in CASH_KINDS]
    taken = [entry for entry in taken if entry.get("kind") not in CASH_KINDS]
    given = [entry for entry in entries if entry["amount_type"] == "Credit" and entry.get("kind") not in CASH_KINDS]
    # Arrears (the credits under the Arrear line) are a column of their own; Credit is the other credits.
    owed = [entry for entry in given if entry.get("kind") == ARREAR]
    given = [entry for entry in given if entry.get("kind") != ARREAR]
    credit, arrear = sum(entry["amount"] for entry in given), sum(entry["amount"] for entry in owed)
    by_kind = {kind: [entry for entry in taken if (entry.get("kind") or PENALTY) == kind] for kind in DEBIT_KINDS}
    amounts = {kind: sum(entry["amount"] for entry in found) for kind, found in by_kind.items()}
    plain = [entry for entry in taken if (entry.get("kind") or PENALTY) in (PENALTY, OPERATION_ADVANCE)]
    debit, advance, upkeep, kit = amounts[PENALTY] + amounts[OPERATION_ADVANCE], amounts[SALARY_ADVANCE], amounts[MAINTENANCE], amounts[UNIFORM]
    kinds = {"debit_penalty": amounts[PENALTY], "debit_operation_advance": amounts[OPERATION_ADVANCE],
             "salary_advance": advance, "salary_advance_list": _entries_listed(by_kind[SALARY_ADVANCE]),
             "maintenance_debit": upkeep, "maintenance_debit_list": _entries_listed(by_kind[MAINTENANCE]),
             "uniform_debit": kit, "uniform_debit_list": _entries_listed(by_kind[UNIFORM]),
             "arrear": arrear, "arrear_list": _entries_listed(owed),
             **{kind: sum(e["amount"] if e["amount_type"] == "Debit" else -e["amount"] for e in cash_in if e["kind"] == kind) for kind in CASH_KINDS}}
    cash = sum(kinds[kind] for kind in CASH_KINDS)
    total = row["total"]
    room = 0 if total is None else _room_charge(row["room_charge_month"], row["present_days"], row["target_days"])
    return {**row, **kinds, "room_charge": room, "challan_debit": amount, "challan_debits": debits, "challan_debit_list": listed,
            "debit": debit, "debit_list": _entries_listed(plain), "credit": credit, "credit_list": _entries_listed(given),
            "driver_entries": entries,
            "net_pay": None if total is None else total - amount - debit - advance - upkeep - kit - cash + credit + arrear - room}


def _row(attendance: dict, driver: DriverRow | None, hours_by_shift: dict[str, int], start: date, end: date,
         full_month: bool, running_today: bool, missed: list[dict], revenue: dict | None,
         challans: list[dict] | None, penalties: list[dict] | tuple = (), grant: dict | None = None, that_month: dict | None = None) -> dict:
    """``grant``: HR's grant of the month's attendance incentive (``eee_taxi_salary_grants``), or None. ``that_month``: the
    department HR says the driver had in it, when Truein has moved them since."""
    truein_id = str(attendance.get("emp_id") or "").strip()
    truein_department = str(attendance.get("department") or "").strip() or (driver.department if driver else "")
    department = that_month["department"] if that_month else truein_department
    group, notes, hour_notes = group_of(truein_id, department), [], []
    shift = driver.shift if driver else ""
    if group != group_by_code(truein_id):
        notes.append(f"Driver code says {group_by_code(truein_id)}, department {department}: paid as {group}")
    kind = _pay_kind(group, department, *(() if that_month else (driver.department if driver else "", attendance.get("category"))))
    earned_in_mis = (revenue or {}).get(id_key(truein_id), {})
    share_known = kind == PART_TIME and revenue is not None
    no_salary = "" if share_known else NO_SALARY.get(kind, "")
    if driver is None:
        notes.append("Not in the driver master")
    # The category decides the hours. The shift is asked only when the category names none.
    hours = _category_hours(attendance.get("category"))
    if hours is None:
        hours = hours_by_shift.get(_key(shift)) if shift else None
        if hours:
            hour_notes.append(f"Truein category does not say the hours: the shift's {hours} hours are used")
        elif driver is not None:
            hour_notes.append(f"Neither the category nor the shift in Truein says the hours: {DEFAULT_SHIFT_HOURS} hours are taken")
        hours = hours or DEFAULT_SHIFT_HOURS
    gender = driver.gender if driver else ""
    if driver and not gender:
        notes.append("Gender is blank in Truein")
    if hours not in WEEKLY_OFFS:
        hour_notes.append(f"No rule for {hours} hours: 4 weekly offs are taken")
    if not kind:
        notes += hour_notes   # the hours matter only to someone paid by them
    if attendance.get("_two_sites"):
        notes.append("Attendance is under two sites in Truein: the one with more days is used")
    missed_days = ", ".join(_day_text(punch["date"]) for punch in missed)
    if missed:
        notes.append(f"No punch-out on {missed_days}: counted absent in Truein until corrected")

    month_days = calendar.monthrange(start.year, start.month)[1]
    days_in_range = (end - start).days + 1
    present = _number(attendance.get("present_days"))
    offs = WEEKLY_OFFS.get(hours, WEEKLY_OFFS[DEFAULT_SHIFT_HOURS])
    target = month_days - offs
    row = {
        "truein_id": truein_id, "name": driver.name if driver else str(attendance.get("name") or ""),
        # The driver master's mobile, in a column of its own (the user, 18 Dec 2026).
        "mobile": (driver.mobile if driver else str(attendance.get("mobile") or "")) or "",
        "group": group, "department": department, "no_salary": no_salary, "pay_kind": kind,
        "truein_department": truein_department, "department_set": bool(that_month),
        "mis_trips": earned_in_mis.get("trips", 0) if revenue is not None else None,
        "trip_fare": _tidy(round(earned_in_mis.get("fare", 0.0), 2)) if revenue is not None else None, "revenue_share": None, "share_percent": None,
        "gender": gender, "shift": shift, "shift_hours": hours,
        "date_of_joining": driver.date_of_joining if driver else "", "status": driver.status if driver else "",
        "days_in_range": days_in_range, "present_days": _tidy(present),
        "absent_days": _tidy(_number(attendance.get("absent_days"))), "worked_hours": str(attendance.get("worked_hours") or ""),
        "weekly_offs": offs, "target_days": target, "room_charge_month": driver.room_charge if driver else 0, "notes": notes, "to_check": "; ".join(notes),
        "missed_punches": missed, "missed_punch_days": missed_days,
        "month_hours": target * hours, "base_salary": None, "hour_rate": None, "hours_due": None, "hours_paid": None,
        "hours_short": None, "attendance_pay": None, "ot_hours": None, "ot_pay": None,
        "incentive_status": "", "incentive_note": "", "incentive": None, "incentive_if_earned": None, "total": None,
        "incentive_grant": None, "incentive_grant_text": "", "can_grant": False,
        "challans": len(challans) if challans is not None else None, "penalties": len(penalties),
        "quality_status": "", "quality_note": "", "quality": None, "senior_status": "", "senior_note": "", "senior": None,
        "top_status": "", "top_note": "", "top": None,   # decided in ``_with_top_revenue``, once every row is known
    }
    if no_salary:
        return row
    if kind == PART_TIME:
        percent = driver.part_time_share if driver else PART_TIME_SHARE
        share = _rupees(Decimal(str(earned_in_mis.get("fare", 0.0))) * percent / 100)
        return {**row, "attendance_pay": 0, "ot_pay": 0, "incentive": 0, "quality": 0, "senior": 0, "top": 0, "revenue_share": share,
                "share_percent": percent, "total": share}
    base = NIPS_BASE_SALARY if group == NIPS else BASE_SALARY
    month_hours = Decimal(target * hours)
    hour_rate = Decimal(base) / month_hours
    amount = TATA_PLAY_ATTENDANCE_INCENTIVE if group == TATA_PLAY else ATTENDANCE_INCENTIVE
    status, earned, note = _incentive(present, days_in_range - (1 if running_today else 0), target, offs, amount,
                                      start, full_month)
    # HR's grant (the user, 9 Dec 2026): a whole month's missed incentive counts as earned, and the quality
    # incentive then follows its own rules. A grant on a driver who earned it anyway changes nothing.
    granted = grant if grant and full_month and status == NOT_EARNED else None
    if granted:
        status, earned = EARNED, amount
        note = f"Granted by HR ({note}): {granted['remark']}"
    # The hours owed are those of the days present, and never more than the month's own hours: whatever is
    # worked past them is overtime, whether it is a long day or a day beyond the days to work.
    worked = _hours_worked(attendance.get("worked_hours"))
    due = min(Decimal(str(present)) * hours, month_hours)
    paid, overtime = min(worked, due), max(Decimal(0), worked - due)
    pay, ot_pay = _rupees(paid * hour_rate), _rupees(overtime * OT_RATE)
    fare = earned_in_mis.get("fare", 0.0) if revenue is not None else None
    quality_status, quality, quality_note = _quality(group, status, challans, full_month, penalties)
    senior_status, senior, senior_note = _senior(group, _joined(driver.date_of_joining if driver else ""), end, fare, full_month, present)
    # A Tata Play driver's trips in the MIS earn him 35% of their Trip Fare on top of the salary.
    share = _rupees(Decimal(str(fare)) * TATA_PLAY_SHARE / 100) if group == TATA_PLAY and fare is not None else None
    return {**row, "share_percent": TATA_PLAY_SHARE if share is not None else None, "base_salary": base, "hour_rate": float(hour_rate.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
            "hours_due": _hours(due), "hours_paid": _hours(paid), "hours_short": _hours(max(Decimal(0), due - worked)),
            "attendance_pay": pay, "ot_hours": _hours(overtime), "ot_pay": ot_pay,
            "incentive_status": status, "incentive_note": note, "incentive": earned, "incentive_if_earned": amount,
            "incentive_grant": granted, "can_grant": full_month and status == NOT_EARNED,
            "incentive_grant_text": f"{granted['remark']} (by {granted['by']}, {granted['at'][:10]})" if granted else "",
            "quality_status": quality_status, "quality_note": quality_note, "quality": quality,
            "senior_status": senior_status, "senior_note": senior_note, "senior": senior, "top": 0, "revenue_share": share,
            "total": pay + ot_pay + earned + quality + senior + (share or 0)}


def _with_adjustment(row: dict, adjustment: dict | None) -> dict:
    """HR's adjustment (the user, 9 Dec 2026): plus or minus rupees on the Net pay, the last step of the sheet,
    with its remark. A driver with no salary from us has no pay to adjust."""
    if row["total"] is None or not adjustment:
        return {**row, "adjustment": 0, "adjustment_note": None, "adjustment_text": ""}
    text = f"{adjustment['remark']} (by {adjustment['by']}, {adjustment['at'][:10]})"
    return {**row, "adjustment": adjustment["amount"], "adjustment_note": adjustment, "adjustment_text": text,
            "net_pay": row["net_pay"] + adjustment["amount"]}


def _with_recovery(row: dict, found: list[dict]) -> dict:
    """What earlier months left to be recovered from the driver (the user, 28 Dec 2026) comes off the first salary he has after,
    and never more than the pay he has: ``recover_left`` is what the salary could not take."""
    owed = max(sum(entry["amount"] for entry in found), 0)
    taken = min(owed, max(row["net_pay"] or 0, 0))
    listed = ", ".join(f"{entry['reason']}, {date.fromisoformat(entry['date']):%b %Y} ({entry['amount']})" for entry in found) if owed else ""
    return {**row, "recoverable": taken, "recover_left": owed - taken, "recoverable_list": listed, "recoverable_ids": [entry["id"] for entry in found] if taken else [],
            "net_pay": None if row["net_pay"] is None else row["net_pay"] - taken}


def _with_hold(row: dict, held: dict | None) -> dict:
    """What HR holds back of the Net pay, and what there is to pay now. A pay below nothing is paid as nothing and is to recover."""
    net = row["net_pay"]
    amount = min(held["amount"], max(net or 0, 0)) if held else 0
    return {**row, "hold": amount, "hold_note": held if amount else None, "hold_text": f"{held['remark']} (by {held['by']}, {held['at'][:10]})" if amount else "",
            "to_pay": None if net is None else max(net, 0) - amount, "to_recover": max(-(net or 0), 0)}


def salary_sheet(summary: list[dict], drivers: list[DriverRow], shifts: list[dict], start: date, end: date,
                 today: date, missed: dict[str, list[dict]] | None = None, revenue: dict[str, dict] | None = None,
                 challans: dict[str, list[dict]] | None = None, debits: dict[str, list[dict]] | None = None,
                 entries: dict[str, list[dict]] | None = None, grants: dict[str, dict] | None = None,
                 adjustments: dict[str, dict] | None = None, departments: dict[str, dict] | None = None,
                 recoverables: dict[str, list[dict]] | None = None, holds: dict[str, dict] | None = None) -> dict:
    """The sheet for ``start`` to ``end`` (both included, inside one month, ``end`` not after ``today``).

    ``missed`` is each person's missed punch-outs (``eee_taxi_punches.missed_punch_outs``); None when the
    punch log could not be read, which the sheet then says. ``revenue`` is each driver's Trip Fare and trips in
    the MIS for the dates (``eee_taxi_mis_query.fare_by_driver``); None when the MIS could not be read.
    ``challans`` is each driver's challans of the dates (``eee_taxi_challans.challans_by_driver``); None when
    the register could not be read. ``debits`` is the challans to take from each driver's pay this month, by
    their debit month (``eee_taxi_challans.debits_by_driver``). ``entries`` is the debit credit entries dated in
    the month, by driver (``eee_taxi_driver_entries.entries_by_driver``). ``grants`` is HR's grants of the
    attendance incentive, by driver (``eee_taxi_salary_grants.grants_by_driver``). ``adjustments`` is HR's
    adjustments of the final salary, by driver (``eee_taxi_salary_grants.adjustments_by_driver``). ``departments`` is the
    department HR says a driver had that month, by driver (``eee_taxi_salary_grants.departments_by_driver``). ``recoverables`` is what earlier
    months left to be recovered (``eee_taxi_driver_entries.recoverables_by_driver``), ``holds`` what HR holds back of the
    month's pay (``eee_taxi_salary_grants.holds_by_driver``)."""
    if end < start:
        raise ValueError("The From date is after the To date.")
    if (start.year, start.month) != (end.year, end.month):
        raise ValueError("Pick dates inside one month: salary is worked out month by month.")
    if end > today:
        raise ValueError("The To date is in the future.")
    month_days = calendar.monthrange(start.year, start.month)[1]
    # Today is still running: its punches are not all in, so nothing is decided on it yet.
    running_today = end == today
    full_month = start.day == 1 and end.day == month_days and not running_today
    by_id = {id_key(driver.truein_id): driver for driver in drivers if id_key(driver.truein_id)}
    hours_by_shift = shift_hours_by_name(shifts)
    # The summary is read site by site; a person listed under two sites keeps the row with more days present.
    by_person: dict[str, dict] = {}
    for attendance in summary:
        key = id_key(str(attendance.get("emp_id") or ""))
        if not key:
            continue
        other = by_person.get(key)
        if other is None:
            by_person[key] = attendance
            continue
        best = max(other, attendance, key=lambda found: _number(found.get("present_days")))
        by_person[key] = {**best, "_two_sites": True}
    entries = entries or {}
    rows = [_row(attendance, by_id.get(key), hours_by_shift, start, end, full_month, running_today,
                 (missed or {}).get(key, []), revenue, None if challans is None else challans.get(key, []),
                 _penalties(entries.get(key, [])), (grants or {}).get(key), (departments or {}).get(key))
            for key, attendance in by_person.items()]
    rows = _with_top_revenue(rows, full_month, revenue is not None)
    rows = [_with_debits(row, (debits or {}).get(id_key(row["truein_id"]), []), entries.get(id_key(row["truein_id"]), []))
            for row in rows]
    rows = [_with_adjustment(row, (adjustments or {}).get(id_key(row["truein_id"]))) for row in rows]
    rows = [_with_hold(_with_recovery(row, (recoverables or {}).get(id_key(row["truein_id"]), [])), (holds or {}).get(id_key(row["truein_id"]))) for row in rows]
    # Entries of the month that reach nobody's pay: the driver is not on the sheet, or has no salary from us.
    taken_ids = {entry["id"] for row in rows if row["total"] is not None for entry in row["driver_entries"]}
    left = [entry for found in entries.values() for entry in found if entry["id"] not in taken_ids]
    rows.sort(key=lambda row: (row["group"] == STAFF, row["group"], row["name"].lower()))
    paid = [row for row in rows if row["total"] is not None]
    return {
        "from": start.isoformat(), "to": end.isoformat(), "month_days": month_days, "full_month": full_month,
        "running_today": running_today, "missed_punches_read": missed is not None, "revenue_read": revenue is not None,
        "challans_read": challans is not None, "challans_without_driver": len((challans or {}).get("", [])),
        "entries_left": {"count": len(left), "ids": [entry["id"] for entry in left], "debit": sum(e["amount"] for e in left if e["amount_type"] == "Debit"),
                         "credit": sum(e["amount"] for e in left if e["amount_type"] == "Credit")},
        "rows": rows,
        "totals": {"drivers": len(paid), "attendance_pay": sum(row["attendance_pay"] for row in paid),
                   "ot_pay": sum(row["ot_pay"] for row in paid),
                   "revenue_share": sum(row["revenue_share"] or 0 for row in paid),
                   "quality": sum(row["quality"] for row in paid), "senior": sum(row["senior"] for row in paid),
                   "top": sum(row["top"] for row in paid),
                   "incentive": sum(row["incentive"] for row in paid),
                   "hr_grant": sum(row["incentive"] for row in paid if row.get("incentive_grant")),
                   "hr_grant_drivers": sum(1 for row in paid if row.get("incentive_grant")), "total": sum(row["total"] for row in paid),
                   "challan_debit": sum(row["challan_debit"] for row in paid),
                   "debit": sum(row["debit"] for row in paid), "credit": sum(row["credit"] for row in paid),
                   **{field: sum(row[field] for row in paid) for field in ("debit_penalty", "debit_operation_advance", "salary_advance", "maintenance_debit", "uniform_debit", "arrear", *CASH_KINDS)},
                   **{field: sum(row[field] for row in paid) for field in ("room_charge", "recoverable", "hold", "to_pay", "to_recover")},
                   "adjustment": sum(row["adjustment"] for row in paid),
                   "adjustment_drivers": sum(1 for row in paid if row["adjustment"]), "net_pay": sum(row["net_pay"] for row in paid),
                   "to_check": sum(1 for row in rows if row["notes"]),
                   "missed_punches": sum(len(row["missed_punches"]) for row in rows)},
    }


def salary_workbook(sheet: dict) -> bytes:
    """The sheet as Excel: amounts and days are numbers, so HR can add and filter them."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    book = Workbook()
    page = book.active
    page.title = "Salary"
    page.append([header for _, header in EXCEL_COLUMNS])
    for cell in page[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="FFE600")
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    for row in sheet["rows"]:
        page.append([row.get(field) for field, _ in EXCEL_COLUMNS])
        for cell in page[page.max_row]:
            if isinstance(cell.value, str):
                cell.data_type = "s"   # a name or note starting with "=" stays text
    for number, (field, header) in enumerate(EXCEL_COLUMNS, 1):
        longest = max([len(header), *(len(str(row.get(field) or "")) for row in sheet["rows"])])
        page.column_dimensions[get_column_letter(number)].width = min(max(longest + 2, 10), 48)
    page.freeze_panes = "C2"
    page.auto_filter.ref = page.dimensions
    about = book.create_sheet("About")
    for line in (f"Salary for {sheet['from']} to {sheet['to']}, attendance read from Truein on "
                 f"{utcnow():%d %b %Y %H:%M} UTC.",
                 "Pay per hour = monthly salary / (days to work in the month x the hours of the driver's category).",
                 "Pay for hours = hours worked x pay per hour, up to the hours of the days present (days present x the "
                 "category's hours, and never more than the month's own hours).",
                 f"Hours worked beyond those are overtime (OT) at Rs {OT_RATE} an hour.",
                 f"Part Time drivers are paid their share in the driver master (usually {PART_TIME_SHARE}%) of their Trip Fare in the MIS for the dates, and nothing else. "
                 "Daily Rental drivers pay us rent and have no salary.",
                 f"Tata Play drivers get {TATA_PLAY_SHARE}% of their Trip Fare in the MIS on top of their salary.",
                 f"Quality incentive (Rs {QUALITY_INCENTIVE}; Tata Play Rs {TATA_PLAY_QUALITY_INCENTIVE}): the attendance incentive is "
                 f"earned and the driver has no challan debited from this month's salary. A parking challan of up to Rs {PARKING_CHALLAN_LET_OFF} is let off.",
                 f"Senior driver incentive: Rs {SENIOR_INCENTIVE} when the date of joining is a year old and the month's Trip Fare "
                 f"is Rs {SENIOR_TRIP_FARE} or more; Tata Play Rs {TATA_PLAY_SENIOR_INCENTIVE} when the date of joining is a year old "
                 f"and the driver was present at least {TATA_PLAY_SENIOR_DAYS} days in the month.",
                 f"Top revenue incentive: the three drivers of the ETS and ADHOC departments with the most revenue in the month "
                 f"(Trip Fare in the MIS: corporate, Uber and Rapido) get Rs {TOP_REVENUE_INCENTIVES[0]}, Rs {TOP_REVENUE_INCENTIVES[1]} "
                 f"and Rs {TOP_REVENUE_INCENTIVES[2]}.",
                 "Days to work = days of the month less weekly offs (8 when the driver's category in Truein is 15 hours, "
                 "4 otherwise).",
                 "The attendance incentive is decided on the whole month only." if not sheet["full_month"] else
                 "The attendance incentive is earned on completing the days to work.",
                 "Missed punch-outs: days with an In and no Out. Truein counts them absent until the punch is "
                 "corrected there; read the sheet again after correcting." if sheet.get("missed_punches_read") else
                 "Missed punch-outs could not be read from Truein when this sheet was made.",
                 "Challan debit: the challans whose debit month is this month, taken from the pay.",
                 "Debit and Credit: the entries of Operations, Driver Debit Credit dated in this month (penalties, salary "
                 "advances, credits). Net pay = Total - what comes off + Credit + Adjustment.",
                 "Recoverable: what earlier months left to be recovered from the driver (a pay below zero, cash not handed in), taken "
                 "from the first salary he has after and never more than that salary.",
                 "Hold amount: what HR holds back of the Net pay. It stays due once the month is submitted and is paid later.",
                 "A debit under a line of the debit credit master marked 'Quality incentive: Yes' costs the month's quality "
                 "incentive. A wrong entry is deleted by an admin."):
        about.append([line])
    about.column_dimensions["A"].width = 110
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
