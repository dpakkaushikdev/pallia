"""HR's monthly advance sheet ("Driver Advance Deduction Nov'26.xlsx") read into Driver Debit Credit entries."""
from datetime import date, datetime

from openpyxl import Workbook

from app.services.eee_taxi_driver_entries import TO_RECOVER
from app.services.eee_taxi_drivers import DriverRow
from scripts.load_salary_advances import read_rows

DRIVERS = [DriverRow(driver_id="d1", name="Left Driver", truein_id="EEED/TP/0140", status="Deactive", branch="VASANT KUNJ"),
           DriverRow(driver_id="d2", name="Ajeet Kumar Yadav", truein_id="EEED/VK/0020", status="Active", branch="VASANT KUNJ"),
           DriverRow(driver_id="d3", name="Faisal Khan", truein_id="EEED/VK/0030", status="Active", branch="Carterpuri")]
HEAD = ["S.No", "Driver Code", "Name", "Mobile No.", "Amount ", "Payment Date", "Reason for advance", "Month",
        datetime(2026, 9, 1), datetime(2026, 10, 1), datetime(2026, 11, 1), datetime(2026, 12, 1), "Total Deduction ", "Bal O/s",
        "Remarks", "Status"]
ROWS = [
    [1, "EEED/TP/0140", "Left D", 1, 10000, None, None, "Sep'26", 3000, 3500, 3500, None, 10000, 0, "3000+3500+3500", None],
    [2, "EEED/VK/0020", "Ajeet Yadav", 2, 4000, datetime(2026, 11, 25), "Personal Reasons", "Nov'26", None, None, 4000, None, 4000, 0, None, "Closed"],
    [3, "EEED/VK/0030", "Faisal Khan", 3, 20000, datetime(2026, 11, 19), "Brother Marriage", "Nov'26", None, None, 0, None, 0, 20000, "From Dec", None],
    [4, "EEED/VK/7777", "Nobody Known", 4, 1000, datetime(2026, 11, 27), "Fees", "Nov'26", None, None, 1000, None, 1000, 0, None, "Closed"],
]


def _workbook(tmp_path) -> str:
    book = Workbook()
    sheet = book.active
    for row in [HEAD, *ROWS]:
        sheet.append(row)
    path = tmp_path / "advances.xlsx"
    book.save(path)
    return str(path)


def test_each_driver_gets_the_months_deduction_as_a_salary_advance(tmp_path):
    found, notes = read_rows(_workbook(tmp_path), "2026-11", DRIVERS, "1019", recoverable={"EEED/TP/0140"})
    by_name = {row["driver_name"]: row for row in found}

    # The month's own column is the amount, not the advance: 3,500 of the 10,000, and nothing yet of the 20,000.
    assert {name: row["amount"] for name, row in by_name.items()} == {"Left Driver": 3500, "Ajeet Kumar Yadav": 4000, "Nobody Known": 1000}
    ajeet = by_name["Ajeet Kumar Yadav"]
    assert (ajeet["entry_at"], ajeet["advance_date"], ajeet["driver_id"], ajeet["branch"]) == (
        datetime(2026, 11, 25), date(2026, 11, 25), "EEED/VK/0020", "Vasant Kunj")
    assert (ajeet["amount_type"], ajeet["sub_type"], ajeet["reason_code"], ajeet["reason"]) == ("Debit", "Not Fixed", "1019", "Salary Advance")
    assert "Personal Reasons" in ajeet["remarks"] and "settled_as" not in ajeet
    # An advance paid in an earlier month is dated the 1st of the salary month; the driver who left is to be recovered from.
    left = by_name["Left Driver"]
    assert (left["entry_at"], left["advance_date"], left["settled_as"]) == (datetime(2026, 11, 1), None, TO_RECOVER)
    assert by_name["Nobody Known"]["driver_id"] is None
    assert len({row["source_id"] for row in found}) == 3 and all(len(row["source_id"]) <= 40 for row in found)
    text = " ".join(notes)
    assert "Faisal Khan" in text and "20,000" in text and "EEED/VK/7777" in text


def test_reading_the_sheet_again_gives_the_same_ids(tmp_path):
    path = _workbook(tmp_path)

    first, _ = read_rows(path, "2026-11", DRIVERS, "1019")
    second, _ = read_rows(path, "2026-11", DRIVERS, "1019")

    assert [row["source_id"] for row in first] == [row["source_id"] for row in second]
    assert all("settled_as" not in row for row in first)
