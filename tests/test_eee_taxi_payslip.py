"""The salary slip PDF, in the company's own blank format (22 Dec 2026).

The user sent "Staff Salary Slip Format(Blank).pdf" and chose how a driver's pay fills it: **Basic is the
whole monthly salary** and the hours he did not work come off as a deduction. What matters here is that
the slip's two columns **cancel back to the sheet's own Net pay** — the slip must never be a second
calculation of what a driver is owed — and that a negative line never prints as a minus.
"""
import pytest

from app.services import eee_taxi_payslip as payslip

# One driver's line of a submitted month, as the salary service writes it: 20,000 base, 24 of 26 days
# present so he is paid 18,461 of it, OT, the attendance and quality incentives, and the deductions.
ROW = {
    "name": "Ravi Kumar", "truein_id": "EEED/VK/0101", "department": "ETS", "date_of_joining": "2024-03-01",
    "base_salary": 20000, "attendance_pay": 18461, "ot_pay": 1200, "incentive": 3000, "quality": 2000,
    "senior": 0, "top": 0, "revenue_share": 0, "arrear": 0, "credit": 500,
    "challan_debit": 1000, "debit": 700, "salary_advance": 2000, "maintenance_debit": 0,
    "uniform_debit": 0, "room_charge": 1385, "cash_mmt": 0, "cash_uber": 0, "cash_rapido": 0,
    "adjustment": 0, "days_in_range": 30, "present_days": 24, "target_days": 26,
    "month_hours": 312, "worked_hours": 290, "hours_paid": 288, "ot_hours": 20,
    # total = 18461 + 1200 + 3000 + 2000 = 24,661; net = total - 1000 - 700 - 2000 - 1385 + 500 = 20,076
    "net_pay": 20076,
}


def test_the_two_columns_cancel_back_to_the_sheets_net_pay():
    """The slip is the sheet rearranged, never a second sum. Basic is the whole 20,000 and the hours he
    did not work come off the other side, so the two cancel to exactly what the salary service worked
    out. ``drift`` is 0 or a line has been added to one list and not to the other."""
    figures = payslip.slip_rows(ROW)
    assert figures["drift"] == 0
    assert figures["net_pay"] == 20076
    assert figures["earned"] - figures["taken"] == 20076

    earnings = dict(figures["earnings"])
    assert earnings["BASIC"] == 20000                      # the whole salary, the user's choice
    assert earnings["OVERTIME"] == 1200 and earnings["CREDIT"] == 500
    deductions = dict(figures["deductions"])
    assert deductions["HOURS NOT WORKED"] == 20000 - 18461  # what balances it
    assert deductions["CHALLAN DEBIT"] == 1000 and deductions["DRIVER ROOM CHARGE"] == 1385
    assert "MAINTENANCE DEBIT" not in deductions           # a line of 0 is left off


def test_a_line_that_is_negative_crosses_to_the_other_side():
    """A cash pending is a credit when a driver handed in more than he collected, and a slip must never
    print "-1,200" among the deductions."""
    figures = payslip.slip_rows({**ROW, "cash_uber": -1200, "net_pay": 20076 + 1200})
    assert ("UBER CASH PENDING", 1200) in figures["earnings"]
    assert not any(amount < 0 for _, amount in figures["earnings"] + figures["deductions"])
    assert figures["drift"] == 0


def test_hrs_adjustment_lands_on_the_side_its_sign_says():
    plus = payslip.slip_rows({**ROW, "adjustment": 900, "net_pay": 20976})
    assert ("ADJUSTMENT", 900) in plus["earnings"] and plus["drift"] == 0
    minus = payslip.slip_rows({**ROW, "adjustment": -900, "net_pay": 19176})
    assert ("ADJUSTMENT", 900) in minus["deductions"] and minus["drift"] == 0


def test_a_part_time_driver_has_no_basic_and_no_hours_line():
    """He is paid a share of his Trip Fare and nothing else, so there is no salary to dock hours from."""
    figures = payslip.slip_rows({
        "name": "Part Timer", "truein_id": "EEED/VK/0999", "base_salary": None, "attendance_pay": 0,
        "revenue_share": 14500, "ot_pay": 0, "incentive": 0, "quality": 0, "senior": 0, "top": 0,
        "arrear": 0, "credit": 0, "challan_debit": 0, "debit": 500, "salary_advance": 0,
        "maintenance_debit": 0, "uniform_debit": 0, "room_charge": 0, "cash_mmt": 0, "cash_uber": 0,
        "cash_rapido": 0, "adjustment": 0, "net_pay": 14000})
    assert dict(figures["earnings"]) == {"SHARE OF TRIP FARE": 14500}
    assert "HOURS NOT WORKED" not in dict(figures["deductions"])
    assert figures["drift"] == 0


@pytest.mark.parametrize("amount, said", [
    (28169, "Rupees Twenty-Eight Thousand One Hundred Sixty-Nine only."),   # the blank slip's own example
    (20076, "Rupees Twenty Thousand Seventy-Six only."),
    (1455764, "Rupees Fourteen Lakh Fifty-Five Thousand Seven Hundred Sixty-Four only."),
    (100, "Rupees One Hundred only."),
    (0, "Rupees Zero only."),
])
def test_the_amount_in_words_reads_the_indian_way(amount, said):
    assert payslip.in_words(amount) == said


def test_the_pdf_is_one_a4_page_that_carries_the_figures():
    from pypdf import PdfReader
    import io

    class NoDatabase:
        def get(self, *_):
            return None

    pdf = payslip.build(NoDatabase(), ROW, "November 2026")
    assert pdf.startswith(b"%PDF")
    page = PdfReader(io.BytesIO(pdf)).pages[0]
    assert round(float(page.mediabox.width)) == 595 and round(float(page.mediabox.height)) == 842
    text = " ".join((page.extract_text() or "").split())
    for wanted in ("EEE-Taxi Mobility Solution Pvt. Ltd.", "Salary Slip for November 2026", "Ravi Kumar",
                   "EEED/VK/0101", "Basic", "20,000", "Hours Not Worked", "Net Salary", "20,076",
                   "Rupees Twenty Thousand Seventy-Six only.", "Attendance Details", "Present"):
        assert wanted in text, wanted
    # The rows the company holds nothing for are kept, as the user asked, and left empty.
    for label in payslip.BLANK:
        assert label in text


def test_the_pdf_engine_is_not_loaded_until_a_slip_is_asked_for():
    """reportlab costs 0.39 s of cold start (CLAUDE.md, 21 Dec 2026), so it is imported inside build()."""
    source = (payslip.__file__)
    with open(source, encoding="utf-8") as handle:
        head = handle.read().split("def build(")[0]
    assert "reportlab" not in head
