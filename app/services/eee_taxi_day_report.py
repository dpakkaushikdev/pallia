"""EEE-Taxi -> MIS -> Day report: one day in full, as the dispatcher's daily report (the user, 18 Dec 2026).

Sanjay, who closes the trips, sends a sheet each morning for the day before: the corporate trips, the drivers
present and the drivers who ran a trip, the revenue by stream (Uber, Corporate, Sea Hawk, Rapido, MMT) with its
share, the trips and average kms a client, and a line a driver with his trips, revenue, hours, Truein hours and
earnings an hour. This builds the same from the MIS and Truein, for any day, and the page filters it.

Everything the page shows is worked out from ``trips`` and ``drivers`` here, so the filters (client, team,
shift) recompute every figure in the browser without asking again.
"""
from __future__ import annotations

import io
from datetime import date

from loguru import logger
from sqlalchemy.orm import Session

from app.models import EeeTaxiMisTrip as Trip
from app.services import truein
from app.services.eee_taxi_contracts import day_lines
from app.services.eee_taxi_drivers import DriverRow, get_driver_rows
from app.services.eee_taxi_earnings import number
from app.services.eee_taxi_mis import id_key
from app.services.eee_taxi_mis_platforms import hours_number
from app.services.eee_taxi_mis_zones import NOT_INCOME, PLATFORMS
from app.services.eee_taxi_revenue_report import _trip_hours

# The driver's department in Truein, as the daily report names the team.
TEAMS = {"daily rental": "Rental", "part time": "Part Time", "tata": "TATA", "ets": "ETS", "adhoc": "ADHOC"}
UNKNOWN_TEAM = "Other"
# The MIS's Tata Play trips are the ad-hoc ones, apart from the fixed monthly contract that ``day_lines`` gives as
# "Tata Play (fix)" (the user, 24 Dec 2026: "the other tata play from mis will show as Tata Play (Ad-hoc)").
CLIENT_LABELS = {"tataplay": "Tata Play (Ad-hoc)"}


def client_label(company: str) -> str:
    return CLIENT_LABELS.get(id_key(company or "").lower(), company)


def team_of(driver: DriverRow | None) -> str:
    if driver is None:
        return ""
    text = (driver.department or "").strip().lower()
    for word, team in TEAMS.items():
        if word in text:
            return team
    return (driver.department or "").strip() or UNKNOWN_TEAM


def shift_of(driver: DriverRow | None) -> str:
    """Day or Night, from the driver's shift in Truein ("ETS NIGHT 8PM"); blank when he has none."""
    if driver is None or not (driver.shift or "").strip():
        return ""
    return "Night" if "night" in driver.shift.lower() else "Day"


def _attendance(day: date, drivers: dict[str, DriverRow]) -> tuple[dict[str, dict], dict]:
    """Each driver's day in Truein: present (1 or 0.5 a day), and the hours worked. ``available`` is False with
    the reason when Truein cannot be read, and the rest of the report still shows."""
    if not truein.has_timesheet_keys():
        return {}, {"available": False, "reason": "Truein's attendance keys are not set."}
    try:
        rows = truein.fetch_timesheet_summary(day, day)
    except Exception as exc:   # Truein down, slow or refusing: the report goes out without the punches
        logger.warning("Day report: Truein could not be read for {}: {}", day, exc)
        return {}, {"available": False, "reason": f"Truein could not be read: {exc}"}
    found: dict[str, dict] = {}
    for row in rows:
        key = id_key(str(row.get("emp_id") or ""))
        if not key:
            continue
        present = number(row.get("present_days"))
        hours = hours_number(row.get("worked_hours"))
        known = found.get(key)
        if known is None or present > known["present_days"] or hours > known["hours"]:
            found[key] = {"present_days": present, "hours": round(hours, 2)}
    return found, {"available": True, "reason": "", "people": len(found),
                   "present": sum(1 for one in found.values() if one["present_days"] >= 0.5)}


def day_report(db: Session, day: date, with_truein: bool = True) -> dict:
    master = {id_key(d.truein_id): d for d in get_driver_rows(db) if d.truein_id}
    punches, attendance = _attendance(day, master) if with_truein else ({}, {"available": False, "reason": "Not asked."})
    trips = []
    seen: dict[str, dict] = {}

    def driver_line(key: str, driver: DriverRow | None, name: str, phone: str) -> dict:
        line = seen.get(key)
        if line is None:
            punch = punches.get(key)
            line = seen[key] = {
                # ``key`` is what a trip's ``driver_key`` holds (the Truein ID without punctuation, or ?name), so the
                # page and the Excel add a driver's trips up by it; ``id`` is the Truein ID as written.
                "key": key, "id": driver.truein_id if driver else "", "name": driver.name if driver else name,
                "mobile": (driver.mobile if driver else phone) or "", "in_master": driver is not None,
                "branch": (driver.branch if driver else "") or "",     # the sheet's Location, in short

                "team": team_of(driver), "shift": shift_of(driver), "status": driver.status if driver else "",
                "present": (punch["present_days"] >= 0.5) if punch else None,
                "truein_hours": punch["hours"] if punch else 0.0,
            }
        return line

    rows = db.query(Trip).filter(Trip.trip_date == day).all()
    for row in rows:
        data = row.data or {}
        platform = row.company_name in PLATFORMS
        hired = str(data.get("hired") or "").strip().lower() == "yes"
        key = id_key(data.get("driver_id") or "")
        driver = master.get(key) if key else None
        name = (data.get("driver_name") or "").strip()
        driver_key = key or (f"?{name.lower()}" if name else "")
        if driver_key:
            driver_line(driver_key, driver, name, data.get("driver_contact") or "")
        fare, total = number(data.get("trip_fare")), number(data.get("total_trip_fare"))
        trips.append({
            "id": row.id, "company": client_label(row.company_name), "platform": platform, "hired": hired,
            # A run to the workshop: its fare is the driver's credit and no income, so the day's own figures leave it out.
            "credit": row.company_name in NOT_INCOME,
            "driver_key": driver_key, "driver_id": data.get("driver_id") or "", "driver_name": name,
            "team": team_of(driver) if driver else ("Hired" if hired else ""),
            "shift": shift_of(driver),
            "route_no": data.get("route_no") or "", "guest": data.get("guest_name") or "",
            "pickup_time": data.get("pickup_time") or "", "pickup_zone": data.get("pickup_zone") or "",
            "drop_zone": data.get("drop_zone") or "", "drop_time": data.get("drop_time") or "",
            "kms": number(data.get("total_kms")), "fare": fare, "total": total or fare,
            "hours": 0.0 if platform else _corp_hours(day, data),
            "online_hours": number(data.get("driver_hours")) if platform else 0.0,
            "rides": int(number(data.get("no_of_trips"))) if platform else 1,
            "closed": bool(fare) and (platform or bool(data.get("drop_time"))),
            "in_pipeline": bool(row.in_pipeline),
        })
    # Drivers present in Truein with no trip: the report lists them too.
    for key, punch in punches.items():
        if punch["present_days"] >= 0.5 and key not in seen and key in master:
            driver_line(key, master[key], master[key].name, master[key].mobile or "")
    drivers = sorted(seen.values(), key=lambda line: (not line["in_master"], line["name"].lower()))
    # The fixed monthly contracts as a client line a day: no trip of the MIS, so no driver, no kms and no hours.
    return {"date": day.isoformat(), "trips": trips, "drivers": drivers, "attendance": attendance, "contracts": day_lines(day)}


# ---- the Excel download ----

def _totals(report: dict) -> dict:
    """The figures the Summary sheet prints, worked out the way the page does with no filter on."""
    trips = [t for t in report["trips"] if not t.get("credit")]
    credited = [t for t in report["trips"] if t.get("credit")]
    corporate = [t for t in trips if not t["platform"]]
    executed = {t["driver_key"] for t in corporate if t["driver_key"] and not t["hired"]}
    contracts = report.get("contracts") or []
    revenue = sum(t["fare"] for t in trips) + sum(c["revenue"] for c in contracts)
    by_client: dict[str, dict] = {}
    for t in trips:
        line = by_client.setdefault(t["company"], {"client": t["company"], "trips": 0, "revenue": 0.0, "kms": 0.0, "hours": 0.0, "kms_trips": 0})
        line["trips"] += t["rides"]
        line["revenue"] += t["fare"]
        line["hours"] += t["hours"]
        if t["kms"]:
            line["kms"] += t["kms"]
            line["kms_trips"] += 1
    for c in contracts:   # "Tata Play (fix)": the month's Basic over its days, 48 trips, no kms and no hours
        by_client[c["client"]] = {"client": c["client"], "trips": c["trips"], "revenue": c["revenue"], "kms": 0.0, "hours": 0.0, "kms_trips": 0}
    clients = sorted(by_client.values(), key=lambda c: -c["revenue"])
    for c in clients:
        c["average"] = c["revenue"] / c["trips"] if c["trips"] else 0
        c["avg_kms"] = c["kms"] / c["kms_trips"] if c["kms_trips"] else 0
        c["share"] = c["revenue"] / revenue * 100 if revenue else 0
    present = sum(1 for d in report["drivers"] if d["present"])
    return {"corporate_trips": len(corporate), "uber_rides": sum(t["rides"] for t in trips if t["company"] == "Uber"),
            "rapido_rides": sum(t["rides"] for t in trips if t["company"] == "Rapido"), "revenue": revenue,
            "present": present, "executed": len(executed),
            "avg_trips_per_driver": len(corporate) / len(executed) if executed else 0, "clients": clients,
            "credited": sum(t["fare"] for t in credited), "credited_runs": len(credited)}


def _corp_hours(day, data: dict) -> float:
    """A corporate trip's hours: **the trip's own Driver Hours** (the user, 21 Dec 2026, on Hemant Kumar
    Saxena, whose 1 h 39 min pick-up to drop is 3 hours of duty). Driver Hours is what the dispatcher enters
    and what the trip is closed on; pick-up to drop is only the run, so it was reading short. A trip saved
    before Driver Hours was required falls back to pick-up to drop, which is all there is on those."""
    hours = number(data.get("driver_hours"))
    if hours > 0:
        return round(hours, 2)
    return round(_trip_hours(day, data.get("pickup_time") or "", data.get("trip_end_date") or "",
                             data.get("drop_time") or ""), 2)


# The colours of the team's own sheet, on the EPH column: 250 and over green, 200 to 249 yellow, under 200 red.
EPH_GOOD, EPH_FAIR = 250, 200


def _colour_eph(sheet, column: str) -> None:
    """Conditional formatting, so the colours follow the figures when the hours are corrected in the file."""
    from openpyxl.formatting.rule import CellIsRule, FormulaRule
    from openpyxl.styles import Font, PatternFill

    if sheet.max_row < 2:
        return
    span = f"{column}2:{column}{sheet.max_row}"
    bands = (("greaterThanOrEqual", [str(EPH_GOOD)], "C6EFCE", "006100"),
             ("between", [str(EPH_FAIR), str(EPH_GOOD - 1)], "FFEB9C", "9C6500"),
             ("lessThan", [str(EPH_FAIR)], "FFC7CE", "9C0006"))
    # A driver with no EPH holds "" from the formula, and in Excel a text is greater than any number: without this
    # first rule, which colours nothing and stops the rest, every such blank took the green of 250 and over.
    sheet.conditional_formatting.add(span, FormulaRule(formula=[f"ISTEXT({column}2)"], stopIfTrue=True))
    for operator, formula, fill, ink in bands:
        sheet.conditional_formatting.add(span, CellIsRule(operator=operator, formula=formula,
                                                          fill=PatternFill("solid", bgColor=fill), font=Font(color=ink)))


# The sheet's Location is the branch in short, as the team writes it; a branch nobody has mapped shows its
# initials (my reading: better a short word than a blank column).
LOCATIONS = {"vasant kunj": "VK", "carterpuri": "CP", "gurgaon": "GGN", "udhyog vihar": "UDH",
             "maintenance": "MNT", "noida": "NOI"}


def _location(driver: dict) -> str:
    branch = " ".join(str(driver.get("branch") or "").split())
    if not branch:
        return ""
    short = LOCATIONS.get(branch.lower())
    return short or "".join(word[0] for word in branch.split()[:3]).upper()


def day_workbook(report: dict) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    def head(sheet, names):
        sheet.append(names)
        for cell in sheet[sheet.max_row]:
            cell.font = Font(name="Arial", size=10, bold=True)
            cell.fill = PatternFill("solid", fgColor="FFE600")
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    totals = _totals(report)
    book = Workbook()
    summary = book.active
    summary.title = "Summary"
    summary.append([f"Day report {report['date']}"])
    summary["A1"].font = Font(bold=True, size=12)
    summary.append([])
    head(summary, ["Corporate trips", "Uber rides", "Rapido rides", "Revenue", "Drivers present (Truein)", "Drivers who ran a trip", "Average trips a driver"])
    summary.append([totals["corporate_trips"], totals["uber_rides"], totals["rapido_rides"], round(totals["revenue"], 2),
                    totals["present"] if report["attendance"].get("available") else "Truein not read", totals["executed"], round(totals["avg_trips_per_driver"], 2)])
    summary.append([])
    head(summary, ["Client", "Trips", "Revenue", "Average a trip", "Average kms a trip", "Share %", "Hours"])
    for c in totals["clients"]:
        summary.append([c["client"], c["trips"], round(c["revenue"], 2), round(c["average"], 2), round(c["avg_kms"], 2), round(c["share"], 2), round(c["hours"], 2)])
    summary.append(["Total", sum(c["trips"] for c in totals["clients"]), round(totals["revenue"], 2), "", "", 100 if totals["revenue"] else 0, round(sum(c["hours"] for c in totals["clients"]), 2)])
    for cell in summary[summary.max_row]:
        cell.font = Font(bold=True)
    if totals["credited_runs"]:   # on the Drivers sheet it is each driver's revenue, so the two sheets differ by it
        summary.append([])
        summary.append(["Maintenance runs, not income", totals["credited_runs"], round(totals["credited"], 2), "Credited to the drivers alone"])
    for index in range(1, 8):
        summary.column_dimensions[get_column_letter(index)].width = 22

    # The Drivers sheet is the ops team's own Daily Driver Revenue sheet, column for column and in their order
    # (the user, 21 Dec 2026, with his own sheet beside ours): Location first, Team and Shift last, no Mobile
    # and no Present column. EPH is their formula, shown to one decimal place, with their three colours.
    people = book.create_sheet("Drivers")
    head(people, ["Location", "Driver Id", "Driver Name", "Corp Trips", "Corp Revenue", "Corp Hours", "Uber",
                  "Uber Hour", "Rapido Earning", "Rapido Hours", "Total Working Hours", "Truein Hours",
                  "Total Revenue", "EPH", "Team", "Shift"])
    blank = {"corp": 0, "corp_rev": 0.0, "uber": 0.0, "uber_hours": 0.0, "rapido": 0.0, "rapido_hours": 0.0, "hours": 0.0}
    by_driver: dict[str, dict] = {}
    for t in report["trips"]:
        if not t["driver_key"]:
            continue
        line = by_driver.setdefault(t["driver_key"], dict(blank))
        if t["platform"]:
            which = "uber" if t["company"] == "Uber" else "rapido"
            line[which] += t["fare"]
            line[which + "_hours"] += t["online_hours"]      # hours online (Rapido: login time), from the MIS row
        else:
            line["corp"] += 1
            line["corp_rev"] += t["fare"]
            line["hours"] += t["hours"]
    sums = dict.fromkeys(("corp", "corp_rev", "hours", "uber", "uber_hours", "rapido", "rapido_hours",
                          "working", "truein", "revenue"), 0.0)
    for d in report["drivers"]:
        line = by_driver.get(d["key"], dict(blank))
        revenue = line["corp_rev"] + line["uber"] + line["rapido"]
        working = line["hours"] + line["uber_hours"] + line["rapido_hours"]
        at = people.max_row + 1
        # EPH is the team's own formula: the day's revenue over the Truein hours less the two-hour break
        # (=M11/(L11-2) on their sheet, the same two columns here). It stays a formula, so the figure follows
        # an hour corrected in the file.
        eph = f"=IF(L{at}>2,M{at}/(L{at}-2),\"\")"
        people.append([_location(d), d["id"] if d["in_master"] else "", d["name"],
                       line["corp"], round(line["corp_rev"], 2), round(line["hours"], 2),
                       round(line["uber"], 2), round(line["uber_hours"], 2),
                       round(line["rapido"], 2), round(line["rapido_hours"], 2),
                       round(working, 2), round(d["truein_hours"], 2), round(revenue, 2), eph,
                       d["team"], d["shift"]])
        people.cell(row=at, column=14).number_format = "0.0"      # EPH to one decimal place (the user)
        for key, value in (("corp", line["corp"]), ("corp_rev", line["corp_rev"]), ("hours", line["hours"]),
                           ("uber", line["uber"]), ("uber_hours", line["uber_hours"]), ("rapido", line["rapido"]),
                           ("rapido_hours", line["rapido_hours"]), ("working", working),
                           ("truein", d["truein_hours"]), ("revenue", revenue)):
            sums[key] += value
    _colour_eph(people, "N")       # before the total line, so the colours never land on it
    if people.max_row > 1:
        people.append(["Total", "", "", sums["corp"], round(sums["corp_rev"], 2), round(sums["hours"], 2),
                       round(sums["uber"], 2), round(sums["uber_hours"], 2), round(sums["rapido"], 2),
                       round(sums["rapido_hours"], 2), round(sums["working"], 2), round(sums["truein"], 2),
                       round(sums["revenue"], 2), "", "", ""])
        for cell in people[people.max_row]:
            cell.font = Font(bold=True)
    for index in range(1, 17):
        people.column_dimensions[get_column_letter(index)].width = 16
    people.freeze_panes = "A2"

    sheet = book.create_sheet("Trips")
    head(sheet, ["Client", "Driver", "Truein ID", "Team", "Route / DS no", "Guest", "Pick up", "Pickup zone", "Drop zone", "Drop", "Kms", "Hours", "Fare", "Total fare", "Rides", "Closed"])
    for t in sorted(report["trips"], key=lambda t: (t["company"], t["pickup_time"])):
        sheet.append([t["company"], t["driver_name"], t["driver_id"], t["team"], t["route_no"], t["guest"], t["pickup_time"], t["pickup_zone"],
                      t["drop_zone"], t["drop_time"], t["kms"], t["hours"], t["fare"], t["total"], t["rides"], "Yes" if t["closed"] else "No"])
    for index in range(1, 17):
        sheet.column_dimensions[get_column_letter(index)].width = 16
    sheet.freeze_panes = "A2"
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
