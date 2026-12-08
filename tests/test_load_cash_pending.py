"""The ops team's cash collection sheets read into Cash Pending entries."""
from datetime import datetime

from openpyxl import Workbook

from app.services.eee_taxi_drivers import DriverRow
from scripts.load_cash_pending import build, read_sheet

DRIVERS = [DriverRow(driver_id="a", name="OLD ARSHAD", truein_id="EEED/VK/0023", mobile="9350298721", alternate_mobile="8920325627", status="Deactive"),
           DriverRow(driver_id="f", name="FAISAL KHAN", truein_id="EEED/VK/0030", mobile="8920325627", status="Active"),
           DriverRow(driver_id="h", name="HEERA SINGH RAWAT", truein_id="EEED/VK/UDH/0499", mobile="9650578942", status="Active"),
           DriverRow(driver_id="k", name="AJAY KUMAR", truein_id="EEED/TP/0282", mobile="7982487719", status="Active"),
           DriverRow(driver_id="l", name="Ajay Kumar Kohli", truein_id="EEED/VK/0278", mobile="9319746102", status="Active"),
           DriverRow(driver_id="r", name="LEFT DRIVER", truein_id="EEED/TP/0304", mobile="8429662070", status="Deactive")]


def _summary(tmp_path) -> str:
    book = Workbook()
    page = book.active
    page.title = "summary"
    page.append([None, None, None, 999, None, 999, 0, None])   # totals above the table are not rows
    page.append(["Driver name", "Moblie no.", "Dated", "MMT Cash", "Meru Cash", "Driver CollectionTotal", "Received From Driver", "DIFF"])
    for name, mobile, day, diff in (("Faisal", 8920325627, 6, 500), ("Faisal", 8920325627, 7, 300), ("Heera", 9650646286, 6, 700),
                                    ("Left", 8429662070, 8, 450), ("Over", 9000000009, 9, -60), ("Stranger", 9111111111, 9, 120), ("Ajay Kumar", 9319746102, 9, 900)):
        page.append([name, mobile, datetime(2026, 11, day), diff, None, diff, 0, diff])
    path = tmp_path / "mmt.xlsx"
    book.save(path)
    return str(path)


def test_each_driver_owes_his_diff_total_found_by_name_and_an_overpayment_is_a_credit(tmp_path):
    found, period = read_sheet(_summary(tmp_path), "mmt")
    rows, notes = build(found, "mmt", period, "2026-11", DRIVERS, "1026", {"9650646286": "EEED/VK/UDH/0499"})
    by = {row["driver_name"]: row for row in rows}

    assert period == "06 Nov 2026 to 09 Nov 2026"
    assert (by["FAISAL KHAN"]["amount"], by["FAISAL KHAN"]["driver_id"]) == (800, "EEED/VK/0030")   # the Active driver on a shared phone
    assert (by["HEERA SINGH RAWAT"]["amount"], by["HEERA SINGH RAWAT"]["debit_month"]) == (700, "2026-11")   # found through --map
    assert (by["LEFT DRIVER"]["settled_as"], by["LEFT DRIVER"]["debit_month"]) == ("recover", None)   # has left
    assert (by["Stranger"]["settled_as"], by["Stranger"]["driver_id"]) == ("recover", None)   # not in the master
    assert (by["Over"]["amount_type"], by["Over"]["amount"]) == ("Credit", 60)   # handed in more than collected: credited back
    assert by["Ajay Kumar Kohli"]["amount"] == 900 and "AJAY KUMAR" not in by   # his phone and his name, over another's same name
    assert all(row["section"] == "cash" and row["reason"] == "MMT Cash Pending" for row in rows)
