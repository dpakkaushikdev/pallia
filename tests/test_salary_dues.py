"""What was paid of a salary, what stays due and is paid later, and a pay below nothing (the user, 28 Dec 2026)."""
import io
from datetime import date

import pytest
from openpyxl import Workbook

from app.database import SessionLocal
from app.models import (EeeTaxiDriverEntry, EeeTaxiNotification, EeeTaxiSalaryDepartment, EeeTaxiSalaryHold, EeeTaxiSalaryMonth, EeeTaxiSalaryPayment,
                        UserRole)
from app.services import eee_taxi_salary_payments as payments
from app.services import truein
from app.services.eee_taxi_driver_entries import status_of
from app.services.eee_taxi_salary import salary_sheet
from tests.conftest import clear_drivers, seed_drivers
from tests.test_eee_taxi_salary import HR, NOV_1, NOV_30, SHIFTS, _attendance, _driver, _headers, _png, client  # noqa: F401 - the fixture
from tests.test_salary_cards import _steps, needs_node

IDS = {"full": "EEED/VK/9001", "part": "EEED/VK/9002", "minus": "EEED/VK/9003", "rent": "EEED/VK/9004"}
MONTH = {"from": "2026-11-01", "to": "2026-11-30"}


def _people():
    drivers = [_driver(truein_id=truein_id, name=name.upper()) for name, truein_id in IDS.items()]
    summary = [_attendance(emp_id=IDS["full"]), _attendance(emp_id=IDS["part"], present=13), _attendance(emp_id=IDS["minus"], present=1),
               _attendance(emp_id=IDS["rent"], present=13, department="Daily Rental")]
    return drivers, summary


def _xlsx(rows, headings=("Name", "Truein ID", "Net pay", "Salary Paid", "Due Amount", "Remarks")) -> bytes:
    book = Workbook()
    book.active.append(headings)
    for row in rows:
        book.active.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def test_hrs_sheet_is_read_by_its_headings_and_a_formula_beside_a_driver_is_no_remark():
    rows = payments.read_paid_sheet(_xlsx([["A", "EEED/VK/9001", 100, "1,000", 0, False], ["B", "EEED/VK/9002", 50, None, None, " part  payment "], [None] * 6]))
    assert [(row["truein_id"], row["net"], row["paid"], row["remark"]) for row in rows] == [("EEED/VK/9001", 100, 1000, ""), ("EEED/VK/9002", 50, None, "part payment")]
    for bad, why in ((b"not excel", "cannot be read"), (_xlsx([], ("Name", "Truein ID", "Net pay")), "Salary Paid"), (_xlsx([["A", "EEED/VK/9001", 1, "ten", 0, ""]]), "ten")):
        with pytest.raises(payments.NotReadable, match=why):
            payments.read_paid_sheet(bad)


def _settled(told, later=None, departments=None, **more):
    drivers, summary = _people()
    entries = {"EEEDVK9003": [{"id": "e", "amount_type": "Debit", "reason": "Penalty", "amount": 5000, "kind": "penalty", "quality": True}]}
    sheet = salary_sheet(summary, drivers, SHIFTS, NOV_1, NOV_30, date(2026, 12, 28), missed={}, challans={}, revenue={}, entries=entries, departments=departments, **more)
    return payments.settle(sheet, told and [{"name": who, "truein_id": IDS.get(who, who), "net": net, "paid": paid, "remark": remark} for who, net, paid, remark in told], later)


def test_what_is_not_paid_stays_due_and_a_pay_below_nothing_is_to_recover():
    found = _settled([("full", 25000, 25000, ""), ("part", 10000, 6000, "part payment"), ("minus", -4231, None, ""), ("rent", None, None, "")])
    assert found["problems"] == [] and found["differs"] == []
    assert [(row["name"], row["amount"], row["remark"]) for row in found["due"]] == [("PART", 4000, "part payment")]
    assert [(row["name"], row["amount"]) for row in found["recover"]] == [("MINUS", 4231)]
    t = found["totals"]
    assert t == {"net_pay": 30769, "salary_paid": 31000, "paid_later": 0, "salary_due": 4000, "to_recover": 4231, "paid_drivers": 2}
    assert t["salary_paid"] + t["salary_due"] - t["to_recover"] == t["net_pay"]
    # Without HR's sheet everybody is paid in full, less a due paid before the month was reopened.
    alone = _settled(None, later={"EEEDVK9002": [{"amount": 1500}]})
    assert (alone["due"], alone["totals"]["salary_paid"], alone["totals"]["paid_later"]) == ([], 33500, 1500)


def test_a_sheet_that_pays_what_the_month_does_not_owe_is_stopped():
    found = _settled([("full", 24000, 25001, ""), ("part", 10000, -1, ""), ("rent", 9000, 9000, ""), ("EEED/VK/1", 5, 5, ""), ("part", 1, 1, "")])
    assert len(found["problems"]) == 4 and [row["theirs"] for row in found["differs"]] == [24000, 1]
    for words in ("more than the Net pay of 25,000", "has no pay in this month: Daily Rental in Truein now", "is not on this month's sheet", "twice"):
        assert any(words in one for one in found["problems"]), words


def _owing(*amounts):
    return [{"id": str(n), "amount": amount, "reason": "Negative salary", "date": "2026-10-31"} for n, amount in enumerate(amounts)]


def test_what_an_earlier_month_left_to_recover_comes_off_the_pay_and_never_more_than_it():
    found = _settled(None, recoverables={"EEEDVK9001": _owing(4231, -31), "EEEDVK9002": _owing(12746), "EEEDVK9003": _owing(300), "EEEDVK9004": _owing(900)})
    rows = {row["name"]: row for row in found["sheet"]["rows"]}
    assert [(rows[name]["net_pay"], rows[name]["recoverable"], rows[name]["recover_left"]) for name in ("FULL", "PART", "MINUS", "RENT")] == [
        (20800, 4200, 0), (0, 10000, 2746), (-4231, 0, 300), (None, 0, 900)]   # no pay, or none of ours: it waits
    assert rows["FULL"]["recoverable_ids"] == ["0", "1"] and rows["MINUS"]["recoverable_ids"] == []
    assert rows["FULL"]["recoverable_list"] == "Negative salary, Oct 2026 (4231), Negative salary, Oct 2026 (-31)" and found["due"] == []


def test_what_is_on_hold_stays_due_with_its_reason():
    holds = {"EEEDVK9002": {"amount": 4000, "remark": "bank details awaited", "by": "hr", "at": "2026-12-05T10:00"}, "EEEDVK9003": {"amount": 500, "remark": "x", "by": "hr", "at": "2026-12-05"}}
    found = _settled(None, holds=holds)
    assert [(row["name"], row["salary_paid"], row["amount"], row["remark"]) for row in found["due"]] == [("PART", 6000, 4000, "bank details awaited")]
    assert found["sheet"]["totals"]["hold"] == 4000   # a pay below nothing has nothing to hold
    # 1,500 of it was paid before the month was reopened: 6,000 was paid then and 2,500 is left.
    again = _settled(None, holds=holds, later={"EEEDVK9002": [{"amount": 1500}]})
    assert [(row["salary_paid"], row["amount"]) for row in again["due"]] == [(6000, 2500)]
    # HR's sheet says what was paid; one that pays what is on hold is stopped.
    assert _settled([("full", 25000, 25000, ""), ("part", 10000, 6000, "")], holds=holds)["problems"] == []
    assert "4,000 is on hold here" in _settled([("full", 25000, 25000, ""), ("part", 10000, 10000, "")], holds=holds)["problems"][0]
    # A driver with pay to come who is left out of the sheet stops it: a deleted row must not read as "paid nothing".
    assert _settled([("part", 10000, 6000, "")], holds=holds)["problems"] == ["FULL has 25,000 to be paid and is not in the sheet. Add their row with what was paid (0 when nothing was)."]


def test_the_department_of_the_month_pays_a_driver_truein_has_moved_since():
    found = _settled([("full", 25000, 25000, ""), ("part", 10000, 10000, ""), ("rent", None, 10000, "")], departments={"EEEDVK9004": {"department": "ADHOC", "by": "hr"}})
    row = next(row for row in found["sheet"]["rows"] if row["name"] == "RENT")
    assert found["problems"] == [] and (row["net_pay"], row["department"], row["truein_department"], row["department_set"], row["no_salary"]) == (10000, "ADHOC", "Daily Rental", True, "")


@needs_node
def test_the_cards_of_a_submitted_month_say_what_became_of_the_net_pay():
    told = [("full", 25000, 25000, ""), ("part", 10000, 6000, ""), ("minus", -4231, None, "")]
    sheet = _settled(told, later={"EEEDVK9002": [{"amount": 1500}]})["sheet"]
    assert _steps(sheet)["paid"] == []   # not submitted: nothing is known of the payment
    cards = _steps({**sheet, "submission": {"id": "x"}})["paid"]
    assert [(card["label"], card["amount"], card["note"]) for card in cards] == [("Salary paid", 31000, "2 drivers"), ("Due paid later", 1500, "1 driver"),
                                                                                 ("Still due", 2500, "1 driver"), ("To recover", -4231, "1 driver")]
    assert sum(card["amount"] for card in cards) == sheet["totals"]["net_pay"]


def test_a_month_is_submitted_with_dues_which_are_paid_later_and_reopening_gives_all_back(client, monkeypatch):  # noqa: F811
    drivers, summary = _people()
    monkeypatch.setattr(truein, "fetch_timesheet_summary", lambda start, end: summary)
    hr, admin = _headers(client, "salary-hr@test.com"), _headers(client, "salary-admin@test.com", role=UserRole.ADMIN)
    tables = (EeeTaxiDriverEntry, EeeTaxiSalaryMonth, EeeTaxiSalaryPayment, EeeTaxiSalaryDepartment, EeeTaxiNotification)

    def wipe():
        with SessionLocal() as db:
            for table in tables:
                db.query(table).delete()
            db.commit()

    def read(user=hr):
        sheet = client.get(HR, params=MONTH, headers=user).json()
        return sheet, {row["name"]: row for row in sheet["rows"]}

    def send(url, rows, proof=True, **data):
        files = {"paid": ("s.xlsx", _xlsx(rows)), **({"proof": ("bank.png", _png())} if proof else {})}
        return client.post(url, data={"month": "2026-11", **data}, files=files, headers=hr)

    def pay(amount, paid_on, who="part", user=hr):
        return client.post(f"{HR}/payments", data={"month": "2026-11", "truein_id": IDS[who], "amount": amount, "paid_on": paid_on}, files={"proof": ("bank.png", _png())}, headers=user)

    wipe()
    with SessionLocal() as db:
        clear_drivers(db)
        seed_drivers(db, [driver.model_dump() for driver in drivers])
        db.add(EeeTaxiDriverEntry(id="due-1", entry_at=date(2026, 11, 5), driver_id=IDS["minus"], driver_name="MINUS", amount_type="Debit", reason="Duty Declined", amount=5000, created_by="t"))
        db.commit()
    try:
        rows = [["FULL", IDS["full"], 25000, 25000, 0, ""], ["PART", IDS["part"], 10000, 6000, 4000, "part payment"], ["RENT", IDS["rent"], None, 9000, 0, ""]]
        assert pay(100, "2026-12-16").status_code == 409   # nothing is due of a month still open
        stopped = send(f"{HR}/submit/check", rows, proof=False).json()
        assert len(stopped["problems"]) == 1 and send(f"{HR}/submit", rows).status_code == 422
        assert client.post(f"{HR}/department", json={"month": "2026-11", "truein_id": IDS["rent"], "department": "ADHOC"}, headers=hr).status_code == 200
        checked = send(f"{HR}/submit/check", rows, proof=False).json()
        assert checked["problems"] == [] and checked["totals"]["salary_due"] == 5000 and "sheet" not in checked
        assert read()[0]["submission"] is None   # checking keeps nothing
        assert send(f"{HR}/submit", rows, checked=1).status_code == 409   # not the Net pay that was checked
        done = send(f"{HR}/submit", rows, checked=checked["totals"]["net_pay"])
        assert done.status_code == 200 and done.json()["entries_recoverable"] == 1, done.text

        with SessionLocal() as db:
            [owing] = db.query(EeeTaxiDriverEntry).filter_by(source="salary")
            assert (owing.driver_name, owing.amount, owing.settled_as, owing.entry_at.date()) == ("MINUS", 4231, "recover", NOV_30)
            told = {note.driver_id: note.text for note in db.query(EeeTaxiNotification)}
            assert told[IDS["part"]] == "Net pay Rs 10,000. Rs 4,000 of it is still due" and told[IDS["minus"]] == "Nothing was paid: Rs 4,231 is to come off the next salary"

        for amount, day, why in ((4001, "2026-12-16", "Only 4,000 is due"), (0, "2026-12-16", "whole rupees"), (100, "2099-01-01", "after today"), (100, "2026-10-31", "before November 2026")):
            refused = pay(amount, day)
            assert refused.status_code == 400 and why in refused.json()["detail"]
        assert pay(4000, "2026-12-16").json()["due_total"] == 1000
        sheet, by_name = read()
        part = by_name["PART"]
        assert (part["salary_paid"], part["paid_later"], part["salary_due"], part["paid_remark"], part["net_pay"]) == (6000, 4000, 0, "part payment", 10000)
        assert (part["payments"][0]["paid_on"], sheet["totals"]["salary_due"], sheet["totals"]["paid_later"]) == ("2026-12-16", 1000, 4000)
        assert pay(1, "2026-12-16").status_code == 400   # nothing more is due
        proof = client.get(f"{HR}/payments/{part['payments'][0]['id']}/proof", headers=hr)
        assert proof.status_code == 200 and proof.headers["content-type"].startswith("image/")
        assert client.get(HR, params={"from": "2026-10-01", "to": "2026-10-31"}, headers=hr).json()["dues"] == [{"month": "2026-11", "due": 1000}]

        # A payment entered by mistake: the Delete right takes it off and the amount is due again.
        gone = f"{HR}/payments/{part['payments'][0]['id']}"
        assert client.delete(gone, headers=hr).status_code == 403 and client.delete(gone, headers=admin).status_code == 200
        assert read()[0]["totals"]["salary_due"] == 5000 and pay(4000, "2026-12-16").status_code == 200

        # Reopened: the Recoverable entry goes, the driver's own debit is open again, and the due that was paid is remembered.
        assert client.post(f"{HR}/reopen", json={"month": "2026-11", "reason": "wrong OT"}, headers=admin).status_code == 200
        with SessionLocal() as db:
            assert [(entry.id, entry.settled_as) for entry in db.query(EeeTaxiDriverEntry)] == [("due-1", None)]
        assert send(f"{HR}/submit", rows).json()["totals"]["salary_due"] == 1000
    finally:
        wipe()


def test_a_salary_below_nothing_comes_off_the_next_one_and_what_is_held_is_paid_any_day(client, monkeypatch):  # noqa: F811
    drivers, summary = _people()
    present = {"2026-10": 1, "2026-11": 2}   # the driver who owes: a day of work in October, two in November
    monkeypatch.setattr(truein, "fetch_timesheet_summary", lambda start, end: [
        _attendance(emp_id=IDS["minus"], present=present[start.isoformat()[:7]]) if row["emp_id"] == IDS["minus"] else row for row in summary])
    hr, admin = _headers(client, "salary-hr@test.com"), _headers(client, "salary-admin@test.com", role=UserRole.ADMIN)
    tables = (EeeTaxiDriverEntry, EeeTaxiSalaryMonth, EeeTaxiSalaryPayment, EeeTaxiSalaryHold, EeeTaxiNotification)

    def wipe():
        with SessionLocal() as db:
            for table in tables:
                db.query(table).delete()
            db.commit()

    def row(name, month="2026-11"):
        sheet = client.get(HR, params={"from": f"{month}-01", "to": f"{month}-{31 if month == '2026-10' else 30}"}, headers=hr).json()
        return next(one for one in sheet["rows"] if one["name"] == name)

    def submit(month):
        return client.post(f"{HR}/submit", data={"month": month}, files={"proof": ("bank.png", _png())}, headers=hr)

    def reopen(month):
        return client.post(f"{HR}/reopen", json={"month": month, "reason": "wrong OT"}, headers=admin)

    def owing():
        with SessionLocal() as db:
            return sorted((entry.reason, entry.amount, status_of(entry), entry.recovered_in) for entry in db.query(EeeTaxiDriverEntry).filter_by(source="salary"))

    def hold(amount, remark="bank details awaited", path=""):
        return client.post(f"{HR}/holds{path}", json={"month": "2026-11", "truein_id": IDS["part"], "amount": amount, "remark": remark}, headers=hr)

    wipe()
    with SessionLocal() as db:
        clear_drivers(db)
        seed_drivers(db, [driver.model_dump() for driver in drivers])
        db.add(EeeTaxiDriverEntry(id="oct-1", entry_at=date(2026, 10, 5), driver_id=IDS["minus"], driver_name="MINUS", amount_type="Debit", reason="Duty Declined", amount=5000, created_by="t"))
        db.commit()
    try:
        assert row("MINUS")["recoverable"] == 0   # October is not submitted: nothing is left of it yet
        left = -row("MINUS", "2026-10")["net_pay"]
        assert left > 0 and submit("2026-10").status_code == 200
        assert owing() == [("Negative salary", left, "recoverable", None)]
        november = row("MINUS")
        assert (november["recoverable"], november["net_pay"], november["recover_left"]) == (1538, 0, left - 1538)

        assert hold(0).status_code == 400 and hold(100, "x").status_code == 400
        assert hold(3000).status_code == 200 and hold(4000).status_code == 200   # changed, not added to
        assert (row("PART")["hold"], row("PART")["to_pay"], row("PART")["net_pay"]) == (4000, 6000, 10000)
        assert hold(0, "", "/release").status_code == 200 and hold(0, "", "/release").status_code == 404 and hold(4000).status_code == 200
        done = submit("2026-11")
        assert done.status_code == 200 and done.json()["totals"]["salary_due"] == 4000, done.text
        assert owing() == [("Left to recover", left - 1538, "recoverable", None), ("Negative salary", left, "settled", "2026-11")]
        assert hold(1).status_code == 409   # submitted: what was held is a due now, and is paid as one
        paid = client.post(f"{HR}/payments", data={"month": "2026-11", "truein_id": IDS["part"], "amount": 4000, "paid_on": "2026-12-16"}, files={"proof": ("bank.png", _png())}, headers=hr)
        assert paid.status_code == 200 and paid.json()["due_total"] == 0

        # November took what October left, so October is not reopened under it; November's own reopening gives it back.
        refused = reopen("2026-10")
        assert refused.status_code == 409 and "Reopen November 2026 first" in refused.json()["detail"]
        assert reopen("2026-11").status_code == 200 and owing() == [("Negative salary", left, "recoverable", None)]
        assert reopen("2026-10").status_code == 200 and owing() == []
    finally:
        wipe()
