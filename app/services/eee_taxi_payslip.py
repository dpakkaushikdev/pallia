"""The salary slip as a PDF, in the company's own blank format (22 Dec 2026).

The user sent "Staff Salary Slip Format(Blank).pdf" and asked for it when HR submits a month: every driver
is already told his slip is ready (``eee_taxi_notifications``), and this is the slip itself.

**It is built when it is asked for, not when the month is submitted** (the user's choice): a submitted
month is frozen in ``eee_taxi_salary_months``, so the same request always draws the same slip, nothing is
stored, and a slip for any past month is there for ever.

**The two sides of the table.** The blank is an office-staff slip -- Basic, HRA, Special and Transport
allowance against PF, ESI and Advance -- and a driver has none of those. The user's mapping (22 Dec 2026):
**Basic is the whole monthly salary**, 20,000 or 21,000 for NIPS, and the hours he did not work come off
as a deduction. So:

* earnings: Basic, Overtime, the four incentives, his share of the Trip Fare, Arrear, Credit
* deductions: **Hours not worked** (Basic less the pay for the hours he did), Challan debit, Debit,
  Salary advance, Maintenance debit, Uniform and kit debit, Driver room charge, the three cash pendings

and HR's Adjustment lands on whichever side its sign says. The arithmetic is arranged so the slip's Net
Salary is **the sheet's own ``net_pay``, never a second sum**: Basic less "Hours not worked" is exactly
``attendance_pay``, so the two sides cancel back to what the salary service worked out. ``_check`` proves
it on every slip and the figure printed is the sheet's regardless.

A line whose amount is negative moves to the other side as a positive -- a cash pending can be a credit
when a driver handed in more than he collected, and a slip must never print "-1,200" in a deduction.
"""
from __future__ import annotations

import io
from datetime import date, timedelta

from app.models import EeeTaxiDriverFile
from app.services.eee_taxi_mis import id_key
from app.utils.clock import utcnow

COMPANY = "EEE-Taxi Mobility Solution Pvt. Ltd."
ADDRESS = ("Good Earth Business Bay-I | Unit 701-705 | 07th Floor | Sector 58 |",
           "Gurugram – 122 098 (Haryana)")
LOGO = "eee-taxi-logo.jpg"

# label, the row's field, and which side it belongs on before its sign is looked at.
EARNINGS = (("BASIC", "base_salary"), ("OVERTIME", "ot_pay"),
            ("ATTENDANCE INCENTIVE", "incentive"), ("QUALITY INCENTIVE", "quality"),
            ("SENIOR DRIVER INCENTIVE", "senior"), ("TOP REVENUE INCENTIVE", "top"),
            ("SHARE OF TRIP FARE", "revenue_share"), ("ARREAR", "arrear"), ("CREDIT", "credit"))
DEDUCTIONS = (("CHALLAN DEBIT", "challan_debit"), ("DEBIT", "debit"),
              ("SALARY ADVANCE", "salary_advance"), ("MAINTENANCE DEBIT", "maintenance_debit"),
              ("UNIFORM AND KIT DEBIT", "uniform_debit"), ("DRIVER ROOM CHARGE", "room_charge"),
              ("MMT CASH PENDING", "cash_mmt"), ("UBER CASH PENDING", "cash_uber"),
              ("RAPIDO CASH PENDING", "cash_rapido"), ("RECOVERED, EARLIER MONTHS", "recoverable"))
# Kept blank on a driver's slip: the company holds none of these for him (the user, 22 Dec 2026, chose to
# keep the rows so the layout matches the staff slip HR already uses).
BLANK = ("Pymt. Mode", "PF. Code", "ESI Code", "UAN")

ONES = ("", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven",
        "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen")
TENS = ("", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety")


def _under_hundred(n: int) -> str:
    return ONES[n] if n < 20 else (TENS[n // 10] + ("-" + ONES[n % 10] if n % 10 else ""))


def in_words(amount: float) -> str:
    """The Indian reading of a figure, as the blank slip writes it: "Rupees Twenty-Eight Thousand One
    Hundred Sixty-Nine only." Paise are not printed: the sheet pays whole rupees."""
    whole = int(round(abs(amount)))
    if not whole:
        return "Rupees Zero only."
    parts, scales = [], ((10000000, "Crore"), (100000, "Lakh"), (1000, "Thousand"), (100, "Hundred"))
    rest = whole
    for size, name in scales:
        if rest >= size:
            parts.append(f"{_under_hundred(rest // size)} {name}")
            rest %= size
    if rest:
        parts.append(_under_hundred(rest))
    said = " ".join(parts)
    return f"Rupees {'Minus ' if amount < 0 else ''}{said} only."


def _money(value) -> float:
    try:
        return round(float(value or 0), 2)
    except (TypeError, ValueError):
        return 0.0


def _sided(row: dict) -> tuple[list, list]:
    """The two columns of the table. A line of 0 is left out; a line that is negative crosses over."""
    earn, take = [], []
    for label, field in EARNINGS:
        amount = _money(row.get(field))
        if amount:
            (earn if amount > 0 else take).append((label, abs(amount)))
    # Basic is the whole month's salary, so the hours he did not work come off the other side.
    base, paid = _money(row.get("base_salary")), _money(row.get("attendance_pay"))
    if base and base - paid > 0.005:
        take.append(("HOURS NOT WORKED", round(base - paid, 2)))
    for label, field in DEDUCTIONS:
        amount = _money(row.get(field))
        if amount:
            (take if amount > 0 else earn).append((label, abs(amount)))
    adjustment = _money(row.get("adjustment"))
    if adjustment:
        (earn if adjustment > 0 else take).append(("ADJUSTMENT", abs(adjustment)))
    return earn, take


def _check(row: dict, earn: list, take: list) -> float:
    """The two sides against the sheet's own Net pay. They are the same arithmetic rearranged, so a
    difference means a line was added to one list and not to the formula: the slip still prints the
    sheet's figure, and this is here to catch it in the tests rather than on a driver's slip."""
    return round(sum(a for _, a in earn) - sum(a for _, a in take) - _money(row.get("net_pay")), 2)


def slip_rows(row: dict) -> dict:
    """Everything the page prints, worked out and checked, with no drawing in it."""
    earn, take = _sided(row)
    return {"earnings": earn, "deductions": take,
            "earned": round(sum(a for _, a in earn), 2), "taken": round(sum(a for _, a in take), 2),
            "net_pay": _money(row.get("net_pay")), "drift": _check(row, earn, take)}


def _people(db, row: dict, driver=None) -> dict:
    """The employee block. The sheet's row holds the pay, not the person, so his father's name, branch and
    designation come off the driver master and the account number off his hiring file; the slip prints
    what is there and leaves the rest blank rather than failing."""
    key = id_key(row.get("truein_id", ""))
    account = ""
    try:
        held = db.get(EeeTaxiDriverFile, key) if key else None
        account = (held.account_no or "") if held is not None else ""
    except Exception:          # noqa: BLE001 - a slip must not fail for want of a bank account
        account = ""
    of = lambda field: (getattr(driver, field, "") or "") if driver is not None else ""   # noqa: E731
    return {"Employee Code": row.get("truein_id", ""), "Employee Name": row.get("name", "") or of("name"),
            "Father Name": of("father_name"), "Joining Date": row.get("date_of_joining", "") or of("date_of_joining"),
            "Location": of("branch"), "Account No": account,
            "Dept.": row.get("department", "") or of("department"), "Design.": of("designation")}


def _static(name: str):
    from pathlib import Path
    found = Path(__file__).resolve().parents[1] / "static" / name
    return str(found) if found.exists() else None


def build(db, row: dict, month_text: str, driver=None) -> bytes:
    """One driver's slip for one submitted month, as the blank format draws it."""
    # reportlab is imported here and not at the top: app.main must not load it (tests/test_cold_start.py).
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas

    figures = slip_rows(row)
    who = _people(db, row, driver)
    width, height = A4
    buffer = io.BytesIO()
    page = canvas.Canvas(buffer, pagesize=A4)
    page.setTitle(f"Salary slip {month_text} - {row.get('name', '')}")

    left, right = 18 * mm, width - 18 * mm
    middle = (left + right) / 2
    y = height - 16 * mm

    logo = _static(LOGO)
    if logo:
        page.drawImage(logo, left, y - 16 * mm, width=26 * mm, height=18 * mm,
                       preserveAspectRatio=True, anchor="nw", mask="auto")
    page.setFont("Helvetica-Bold", 14)
    page.drawCentredString(middle, y - 4 * mm, COMPANY)
    page.setFont("Helvetica", 8)
    for n, line in enumerate(ADDRESS):
        page.drawCentredString(middle, y - 10 * mm - n * 4 * mm, line)
    y -= 22 * mm

    page.setStrokeColor(colors.HexColor("#1f2937"))
    page.setLineWidth(0.8)
    page.line(left, y, right, y)
    y -= 7 * mm
    page.setFont("Helvetica-Bold", 10)
    page.drawCentredString(middle, y, f"Salary Slip for {month_text}")
    y -= 7 * mm

    # ── the employee block: two columns, the right-hand one blank where nothing is held ──
    page.setFont("Helvetica", 9)
    rows = (("Employee Code", "Dept."), ("Employee Name", "Design."), ("Father Name", "Pymt. Mode"),
            ("Joining Date", "PF. Code"), ("Location", "ESI Code"), ("Account No", "UAN"))
    top = y
    for label_left, label_right in rows:
        for label, x in ((label_left, left + 2 * mm), (label_right, middle + 2 * mm)):
            page.setFont("Helvetica", 8.5)
            page.setFillColor(colors.HexColor("#6b7280"))
            page.drawString(x, y - 4.5 * mm, label)
            page.setFont("Helvetica-Bold", 9)
            page.setFillColor(colors.black)
            page.drawString(x + 32 * mm, y - 4.5 * mm, "" if label in BLANK else str(who.get(label, "")))
        y -= 7 * mm
    page.setFillColor(colors.black)
    page.rect(left, y, right - left, top - y, stroke=1, fill=0)
    page.line(middle, y, middle, top)
    y -= 6 * mm

    # ── the two columns of money ──
    head = y
    page.setFillColor(colors.HexColor("#f3f4f6"))
    page.rect(left, y - 6 * mm, right - left, 6 * mm, stroke=0, fill=1)
    page.setFillColor(colors.black)
    page.setFont("Helvetica-Bold", 8.5)
    page.drawString(left + 2 * mm, y - 4.2 * mm, "ALLOWANCE")
    page.drawRightString(middle - 2 * mm, y - 4.2 * mm, "Payable")
    page.drawString(middle + 2 * mm, y - 4.2 * mm, "DEDUCTIONS")
    page.drawRightString(right - 2 * mm, y - 4.2 * mm, "Amount")
    y -= 6 * mm

    page.setFont("Helvetica", 9)
    lines = max(len(figures["earnings"]), len(figures["deductions"]))
    for n in range(lines):
        row_y = y - 5.5 * mm
        if n < len(figures["earnings"]):
            label, amount = figures["earnings"][n]
            page.drawString(left + 2 * mm, row_y, label.title())
            page.drawRightString(middle - 2 * mm, row_y, f"{amount:,.0f}")
        if n < len(figures["deductions"]):
            label, amount = figures["deductions"][n]
            page.drawString(middle + 2 * mm, row_y, label.title())
            page.drawRightString(right - 2 * mm, row_y, f"{amount:,.0f}")
        y -= 5.5 * mm

    y -= 1 * mm
    page.line(left, y, right, y)
    page.setFont("Helvetica-Bold", 9)
    page.drawString(left + 2 * mm, y - 5.5 * mm, "Total Allowance")
    page.drawRightString(middle - 2 * mm, y - 5.5 * mm, f"{figures['earned']:,.0f}")
    page.drawString(middle + 2 * mm, y - 5.5 * mm, "Total Deduction")
    page.drawRightString(right - 2 * mm, y - 5.5 * mm, f"{figures['taken']:,.0f}")
    y -= 8 * mm
    page.rect(left, y, right - left, head - y, stroke=1, fill=0)
    page.line(middle, y, middle, head)
    y -= 8 * mm

    # ── net salary and the amount in words ──
    page.setFont("Helvetica-Bold", 12)
    page.drawString(left + 2 * mm, y, "Net Salary")
    page.drawString(left + 42 * mm, y, f"{figures['net_pay']:,.0f}")
    page.setFont("Helvetica", 8.5)
    page.setFillColor(colors.HexColor("#374151"))
    page.drawRightString(right - 2 * mm, y, in_words(figures["net_pay"]))
    page.setFillColor(colors.black)
    y -= 9 * mm

    # ── attendance: the days, and the hours a driver is actually paid by ──
    page.setFont("Helvetica-Bold", 9)
    page.drawString(left + 2 * mm, y - 5 * mm, "Attendance Details")
    y -= 10 * mm
    page.setFont("Helvetica", 8.5)
    pairs = (("Month Days", row.get("days_in_range")), ("Present", row.get("present_days")),
             ("Paid Days", row.get("present_days")), ("Days to work", row.get("target_days")))
    hours = (("Hours to work", row.get("month_hours")), ("Hours worked", row.get("worked_hours")),
             ("Hours paid", row.get("hours_paid")), ("OT hours", row.get("ot_hours")))
    for line in (pairs, hours):
        step = (right - left) / len(line)
        for n, (label, value) in enumerate(line):
            x = left + 2 * mm + n * step
            page.setFillColor(colors.HexColor("#6b7280"))
            page.drawString(x, y, label)
            page.setFillColor(colors.black)
            page.setFont("Helvetica-Bold", 8.5)
            page.drawString(x + 26 * mm, y, "" if value in (None, "") else f"{value:g}" if isinstance(value, (int, float)) else str(value))
            page.setFont("Helvetica", 8.5)
        y -= 6 * mm

    page.setFont("Helvetica-Oblique", 7.5)
    page.setFillColor(colors.HexColor("#9ca3af"))
    page.drawString(left, 14 * mm, "A computer-generated salary slip. It needs no signature.")
    page.drawRightString(right, 14 * mm, f"Issued {(utcnow() + timedelta(hours=5, minutes=30)).date():%d %b %Y}")
    page.showPage()
    page.save()
    return buffer.getvalue()


def file_name(row: dict, month: str) -> str:
    who = "".join(one for one in str(row.get("name", "")) if one.isalnum() or one in " -").strip()
    return f"Salary slip {month} {who or row.get('truein_id', '')}.pdf".replace("  ", " ")


def month_of(month: str) -> str:
    """"2026-11" as "November 2026", the way the blank slip writes it."""
    try:
        year, number = month.split("-")
        return f"{date(int(year), int(number), 1):%B %Y}"
    except Exception:          # noqa: BLE001 - a month that cannot be read is printed as it stands
        return month
