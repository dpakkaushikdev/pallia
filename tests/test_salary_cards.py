"""The cards of HR, Salary (the user, 25 Dec 2026): the pay worked out in order, from the pay for hours down to Net pay."""
import json
import shutil
import subprocess
from datetime import date
from pathlib import Path

import pytest

from app.services.eee_taxi_drivers import DriverRow
from app.services.eee_taxi_salary import salary_sheet

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="Node is not installed on this PC")


def _driver(n, department="ETS", **more):
    return DriverRow(truein_id=f"EEED/VK/{9100 + n}", name=f"DRIVER {n}", department=department, gender="M", date_of_joining="01/01/2024",
                     status="Active", shift="ETS MORNING 8AM", **more)


def _attendance(n, present=26, hours=None):
    return {"emp_id": f"EEED/VK/{9100 + n}", "name": f"DRIVER {n}", "present_days": present, "absent_days": 30 - present, "category": "12 hours",
            "worked_hours": hours or f"{present * 12}:00", "department": "ETS", "designation": "Driver"}


def _entry(n, amount, kind, amount_type="Debit"):
    return {"id": n, "amount": amount, "amount_type": amount_type, "kind": kind, "reason": kind, "affects_quality": False}


def _sheet(end=date(2026, 11, 30), today=date(2026, 12, 2)):
    drivers = [_driver(1, room_charge=1500), _driver(2), _driver(3, "Part Time"), _driver(4, "Daily Rental")]
    entries = {"EEEDVK9101": [_entry(1, 700, "penalty"), _entry(2, 2000, "salary_advance"), _entry(3, 900, "maintenance"), _entry(4, 1240, "uniform"),
                              _entry(5, 310, "cash_mmt"), _entry(6, 220, "cash_uber"), _entry(7, 50, "cash_rapido", "Credit")],
               "EEEDVK9102": [_entry(8, 400, "penalty", "Credit"), _entry(9, 3222, "arrear", "Credit")],
               "EEEDVK9104": [_entry(10, 999, "penalty")]}   # Daily Rental: no pay of ours to take it from
    return salary_sheet([_attendance(1, hours="330:00"), _attendance(2), _attendance(3), _attendance(4)], drivers, [], date(2026, 11, 1), end, today,
                        missed={}, challans={}, revenue={f"EEEDVK910{n}": {"fare": 70000 + n, "trips": 40} for n in (1, 2, 3)}, entries=entries,
                        debits={"EEEDVK9102": [{"challan_no": "C1", "amount": 2000}]},
                        adjustments={"EEEDVK9102": {"amount": -150, "remark": "phone", "by": "hr@eeetaxi.com", "at": "2026-12-01T10:00:00"}},
                        recoverables={"EEEDVK9101": [{"id": 11, "amount": 640, "reason": "Negative salary", "date": "2026-10-31"}],
                                      "EEEDVK9104": [{"id": 12, "amount": 500, "reason": "Rapido Cash Pending", "date": "2026-10-28"}]},
                        holds={"EEEDVK9102": {"amount": 3000, "remark": "bank details awaited", "by": "hr@eeetaxi.com", "at": "2026-12-01T10:00:00"}})


def _steps(sheet):
    code = "\n".join((STATIC / name).read_text(encoding="utf-8") for name in ("util.js", "eee_hr.js"))
    script = f"{code}\nconst sheet = {json.dumps(sheet, default=str)}, steps = hrPaySteps(sheet);" + """
      for (const card of Object.values(steps).flat()) card.shown = card.has ? sheet.rows.filter(card.has).map(row => row.truein_id) : null;
      console.log(JSON.stringify(steps));"""
    return json.loads(subprocess.run(["node", "-"], input=script, capture_output=True, text=True, encoding="utf-8", check=True).stdout)


@needs_node
def test_the_cards_add_up_from_the_pay_for_hours_to_net_pay():
    sheet = _sheet()
    steps, totals = _steps(sheet), sheet["totals"]
    assert [card["label"] for card in steps["earned"]] == ["Pay for hours", "Overtime (OT)", "Share of Trip Fare", "Attendance incentive", "Quality incentive",
                                                           "Senior incentive", "Top revenue incentive", "= Total"]
    assert [card["label"] for card in steps["off"]] == ["Debit", "Challan debit", "Maintenance debit", "Uniform and kit", "Salary advance (HR)",
                                                        "Driver room charge", "Cash pending", "Recoverable", "= Pay after debits"]
    assert [card["label"] for card in steps["last"]] == ["Credit", "Adjustment", "= Net pay"]
    run = 0
    for step in ("earned", "off", "last"):   # each row ends on what the cards so far come to
        run += sum(card["amount"] for card in steps[step][:-1])
        assert steps[step][-1]["amount"] == run, step
    assert steps["earned"][-1]["amount"] == totals["total"] and run == totals["net_pay"]
    by_key = {card["key"]: card for cards in steps.values() for card in cards}
    assert all(by_key[key]["amount"] for key in ("pay", "ot", "share", "incentive", "quality", "senior", "top", "debit", "challan", "maintenance",
                                                 "uniform", "advance", "room", "cash", "recovered", "credit", "adjustment"))   # none of them stood at nought
    assert by_key["cash"]["value"] == "<i>−</i>₹480" and by_key["cash"]["note"] == "MMT ₹310 · Uber ₹220 · Rapido +₹50"
    assert by_key["credit"]["value"] == "<i>+</i>₹3,622" and by_key["credit"]["note"] == "of which Arrear ₹3,222"
    assert by_key["adjustment"]["value"] == "<i>−</i>₹150"
    assert (by_key["recovered"]["amount"], by_key["recovered"]["shown"]) == (-640, ["EEED/VK/9101"])   # not the Daily Rental driver's 500


@needs_node
def test_a_month_that_is_over_says_what_there_is_to_pay_now():
    sheet = _sheet()
    assert _steps(sheet)["paid"] == []   # part of a month, or one still running, is not paid yet
    cards = _steps({**sheet, "can_submit": True})["paid"]
    assert [(card["label"], card["amount"]) for card in cards[:2]] == [("Below zero, to recover", 0), ("Hold amount", -3000)] and cards[1]["shown"] == ["EEED/VK/9102"]
    assert cards[2]["label"] == "= To pay now" and cards[2]["amount"] == sheet["totals"]["net_pay"] + sum(card["amount"] for card in cards[:2]) == sheet["totals"]["to_pay"]


@needs_node
def test_a_card_shows_the_drivers_it_counts_and_no_one_without_pay():
    steps = _steps(_sheet())
    debit = next(card for card in steps["off"] if card["key"] == "debit")
    assert (debit["amount"], debit["note"], debit["shown"]) == (-700, "1 driver", ["EEED/VK/9101"])   # the Daily Rental driver's 999 is not in it
    assert steps["earned"][-1]["shown"] is None and [card["key"] for card in steps["check"]] == ["drivers", "grants", "check", "missed"]


@needs_node
def test_part_of_a_month_says_the_incentives_wait():
    steps = _steps(_sheet(end=date(2026, 11, 20)))
    notes = {card["key"]: card["note"] for card in steps["earned"]}
    assert {notes[key] for key in ("incentive", "quality", "senior", "top")} == {"On the whole month only"} and notes["pay"] == "2 drivers"   # the Part Time driver has a share and no pay for hours
