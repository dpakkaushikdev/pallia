"""Cash that leaves the hand on another page stands in the Expense Book (the user, 31 Dec 2026): an advance entered on
Driver Debit Credit by anyone but HR, and a Uniform & Kit bill marked paid, with a GST per cent on a bill's line."""
import io
import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.database import SessionLocal
from app.main import app
from app.models import (EeeTaxiAssetDoc, EeeTaxiAssetItem, EeeTaxiAssetLine, EeeTaxiBranchExpense, EeeTaxiDebitCreditType, EeeTaxiDriverEntry,
                        EeeTaxiExpenseHead, EeeTaxiKhataEntry, User, UserRole)
from app.services.auth import get_password_hash
from app.services.eee_rights import to_permissions
from app.services.eee_taxi_driver_entries import now_ist
from app.services.eee_taxi_drivers import DriverRow
from tests.conftest import clear_drivers, seed_drivers

ENTRIES, ASSETS, EXPENSES, KHATA = "/api/eee-taxi/driver-entries", "/api/eee-taxi/assets", "/api/eee-taxi/expenses", "/api/eee-taxi/khata"
DRIVERS = [DriverRow(driver_id="d1", name="TEST DRIVER", truein_id="EEED/VK/9001", mobile="9000000001", status="Active")]
TODAY = now_ist().date()
OPENED = TODAY - timedelta(days=10)                       # the day the khata starts, with 50,000 in hand
SALARY_ADVANCE, OPERATION_ADVANCE, MAINTENANCE_ADVANCE, NO_UNIFORM = "1019", "1024", "1029", "1010"
OURS = ("Salary Advance", "Operation Advance", "Maintenance Advance", "Uniform & Kit")


def _photo() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (60, 40), "blue").save(out, format="PNG")
    return out.getvalue()


def _clean(db) -> None:
    for model in (EeeTaxiDriverEntry, EeeTaxiDebitCreditType, EeeTaxiAssetLine, EeeTaxiAssetDoc, EeeTaxiAssetItem, EeeTaxiBranchExpense, EeeTaxiKhataEntry):
        db.query(model).delete()
    db.query(EeeTaxiExpenseHead).filter(EeeTaxiExpenseHead.name.in_(OURS)).delete(synchronize_session=False)
    db.query(User).filter(User.email.like("%@links.test.com")).delete(synchronize_session=False)


@pytest.fixture()
def client():
    with TestClient(app) as c:
        with SessionLocal() as db:
            _clean(db)
            clear_drivers(db)
            seed_drivers(db, [driver.model_dump() for driver in DRIVERS])
            db.commit()
        yield c
        with SessionLocal() as db:      # what it posted is left in nobody's way
            _clean(db)
            db.commit()


def _user(client, name, rights=None, role=UserRole.USER, is_super=False):
    email = f"{name}@links.test.com"
    with SessionLocal() as db:
        db.query(User).filter(User.email == email).delete()
        db.add(User(email=email, hashed_password=get_password_hash("Password123"), role=role, is_active=True, is_super=is_super,
                    full_name=name.title(), permissions=to_permissions(rights) if rights else ["eee_taxi"]))
        db.commit()
    token = client.post("/api/auth/login", json={"email": email, "password": "Password123"}).json()["access_token"]
    return {"Authorization": "Bearer " + token}


def _boss(client):          # the super admin: opens the khata, sees everything
    return _user(client, "boss", role=UserRole.ADMIN, is_super=True)


def _dispatcher(client):    # enters debits and credits; sees no salary
    return _user(client, "dispatcher", {"ops.debit_credit": "saed", "ops.uniform_kit": "saed"})


def _hr(client):            # HR: sees the Salary page
    return _user(client, "hr", {"ops.debit_credit": "saed", "hr.salary": "sae"})


def _open_khata(client, boss, on=OPENED, amount=50000):
    assert client.put(f"{KHATA}/opening", json={"on": on.isoformat(), "amount": amount}, headers=boss).status_code == 200


def _entry(client, headers, method="post", url=ENTRIES, **more):
    data = {"entry_date": TODAY.isoformat(), "branch": "Vasant Kunj", "driver_id": "EEED/VK/9001", "reason_code": OPERATION_ADVANCE,
            "amount": 270, "remarks": "Airport parking", **more}
    return getattr(client, method)(url, data={"data": json.dumps(data)}, files={"evidence": ("slip.png", _photo(), "image/png")}, headers=headers)


def _book(client, boss):
    return client.get(EXPENSES, headers=boss).json()


def _cash(client, boss):
    return client.get(KHATA, headers=boss).json()["balance"]


# ---- an advance to a driver ----

def test_an_advance_by_anyone_but_hr_goes_out_of_the_cash_in_hand_and_into_the_expense_book(client):
    boss, dispatcher = _boss(client), _dispatcher(client)
    _open_khata(client, boss)

    saved = _entry(client, dispatcher)
    assert saved.status_code == 201, saved.text
    assert saved.json()["cash_out"] == {"amount": 270, "in_khata": True, "sub_category": "Operation Advance", "wallet": ""}

    [line] = _book(client, boss)["expenses"]
    assert (line["status"], line["pay_mode"], line["amount"], line["expense_type"], line["heading"]) == ("approved", "cash", 270, "Operation Advance", "operational")
    assert line["origin"] == "Driver Debit Credit" and line["entered_by"] == "dispatcher@links.test.com" and line["branch"] == "Vasant Kunj"
    assert line["remarks"] == "Operation Advance to TEST DRIVER (EEED/VK/9001): Airport parking"
    assert _cash(client, boss) == 50000 - 270
    # Its bill is the entry's own evidence, opened from the Expense Book.
    assert line["has_bill"] and client.get(f"{EXPENSES}/{line['id']}/bill", headers=boss).status_code == 200
    # An admin is not HR: the manager's advance goes the same way.
    assert _entry(client, boss, amount=100).json()["cash_out"]["amount"] == 100
    assert _cash(client, boss) == 50000 - 370


def test_hrs_advance_and_a_penalty_touch_neither_the_cash_nor_the_expense_book(client):
    boss, dispatcher, hr = _boss(client), _dispatcher(client), _hr(client)
    _open_khata(client, boss)

    assert _entry(client, hr, reason_code=SALARY_ADVANCE, amount=5000).json()["cash_out"] is None   # HR's goes with the salary
    assert _entry(client, dispatcher, reason_code=NO_UNIFORM, amount=0).json()["cash_out"] is None   # a penalty is no cash

    assert _book(client, boss)["expenses"] == [] and _cash(client, boss) == 50000


def test_the_line_follows_its_entry_when_it_is_changed_and_goes_when_it_is_deleted(client):
    boss, dispatcher = _boss(client), _dispatcher(client)
    _open_khata(client, boss)
    entry = _entry(client, dispatcher).json()

    changed = _entry(client, dispatcher, "put", f"{ENTRIES}/{entry['id']}", amount=650)
    assert changed.status_code == 200 and changed.json()["cash_out"]["amount"] == 650
    assert [line["amount"] for line in _book(client, boss)["expenses"]] == [650] and _cash(client, boss) == 50000 - 650

    # No longer an advance: the cash has it back.
    assert _entry(client, dispatcher, "put", f"{ENTRIES}/{entry['id']}", reason_code=NO_UNIFORM, amount=0).json()["cash_out"] is None
    assert _book(client, boss)["expenses"] == [] and _cash(client, boss) == 50000

    again = _entry(client, dispatcher).json()
    assert _cash(client, boss) == 50000 - 270
    assert client.delete(f"{ENTRIES}/{again['id']}", headers=dispatcher).status_code == 204
    assert _book(client, boss)["expenses"] == [] and _cash(client, boss) == 50000
    with SessionLocal() as db:
        assert db.query(EeeTaxiKhataEntry).filter(EeeTaxiKhataEntry.ref_type == "expense").count() == 0


def test_an_advance_given_before_the_khata_began_is_in_the_book_and_not_in_the_cash(client):
    """The cash counted on the opening day had already gone down by it, as for any expense dated before it."""
    boss, dispatcher = _boss(client), _dispatcher(client)
    _open_khata(client, boss)

    early = (OPENED - timedelta(days=3)).isoformat()
    saved = _entry(client, dispatcher, entry_date=early, advance_date=early).json()

    assert saved["cash_out"] == {"amount": 270, "in_khata": False, "sub_category": "Operation Advance", "wallet": ""}
    with SessionLocal() as db:
        [line] = db.query(EeeTaxiBranchExpense).all()
        assert line.khata_id is None and line.expense_date.isoformat() == early
    assert _cash(client, boss) == 50000


def test_nobody_changes_or_deletes_the_line_in_the_expense_book_itself(client):
    boss, dispatcher = _boss(client), _dispatcher(client)
    _open_khata(client, boss)
    _entry(client, dispatcher)
    [line] = _book(client, boss)["expenses"]

    assert client.delete(f"{EXPENSES}/{line['id']}", headers=boss).status_code == 400
    assert client.post(f"{EXPENSES}/{line['id']}/reject", json={"note": "no"}, headers=boss).status_code == 400
    assert _cash(client, boss) == 50000 - 270


def test_hr_gives_the_salary_advance_and_everybody_else_the_operation_advance(client):
    """The user, 31 Dec 2026: "only HR will give salary advance, Amit or dispatcher will give only operational advance
    better dont show them option same goes for the HR he dont see operational advance option"."""
    boss, dispatcher, hr = _boss(client), _dispatcher(client), _hr(client)
    _open_khata(client, boss)

    # The form is told which advance line not to offer, and the server refuses it in words.
    # All three lines are offered to everybody; the form is told which are not theirs and why, to say so as one is picked.
    assert list(client.get(ENTRIES, headers=dispatcher).json()["lookups"]["not_yours"]) == ["Salary Advance", "Maintenance Advance"]
    assert list(client.get(ENTRIES, headers=boss).json()["lookups"]["not_yours"]) == ["Salary Advance", "Maintenance Advance"]      # an admin is not HR
    theirs = client.get(ENTRIES, headers=hr).json()["lookups"]
    assert theirs["not_yours"] == {"Operation Advance": "An Operation Advance is given by a dispatcher or the manager. Enter it as a Salary Advance.",
                                   "Maintenance Advance": "A Maintenance Advance is given by whoever holds the maintenance cash. Enter it as a Salary Advance."}
    assert {"Salary Advance", "Operation Advance", "Maintenance Advance"} <= {line["name"] for line in theirs["types"] if line["active"]}
    for who in (dispatcher, boss):
        refused = _entry(client, who, reason_code=SALARY_ADVANCE)
        assert refused.status_code == 400 and refused.json()["detail"] == "Only HR gives a Salary Advance. Enter it as an Operation Advance."
        assert _entry(client, who, reason_code=MAINTENANCE_ADVANCE).status_code == 400
    refused = _entry(client, hr)
    assert refused.status_code == 400 and refused.json()["detail"] == "An Operation Advance is given by a dispatcher or the manager. Enter it as a Salary Advance."
    assert _book(client, boss)["expenses"] == [] and _cash(client, boss) == 50000

    # HR's own, corrected by an admin under the line it has, is left to its line.
    salary = _entry(client, hr, reason_code=SALARY_ADVANCE, amount=5000).json()
    fixed = _entry(client, boss, "put", f"{ENTRIES}/{salary['id']}", reason_code=SALARY_ADVANCE, amount=4000)
    assert fixed.status_code == 200 and fixed.json()["reason"] == "Salary Advance" and fixed.json()["cash_out"] is None
    # And nobody but HR moves an entry onto the salary advance.
    mine = _entry(client, dispatcher).json()
    assert _entry(client, dispatcher, "put", f"{ENTRIES}/{mine['id']}", reason_code=SALARY_ADVANCE).status_code == 400


def test_an_advance_stands_under_the_name_of_its_own_line_of_debit_credit(client):
    """The sub-category is the entry's own word. A dispatcher's Salary Advance of before the rule (December 2026 had
    seven) stands under that name until it is moved to the Operation Advance, and its expense goes with it."""
    from app.services import eee_taxi_expense_links as links
    boss, dispatcher = _boss(client), _dispatcher(client)
    _open_khata(client, boss)
    old = _entry(client, dispatcher).json()
    with SessionLocal() as db:          # as it was entered before the rule
        row = db.get(EeeTaxiDriverEntry, old["id"])
        row.reason, row.reason_code = "Salary Advance", SALARY_ADVANCE
        links.sync_advance(db, row)     # its line of the book, as the script posted December's
        db.commit()
    _entry(client, dispatcher, amount=100)

    lines = _book(client, boss)["expenses"]
    assert sorted((line["expense_type"], line["amount"]) for line in lines) == [("Operation Advance", 100), ("Salary Advance", 270)]
    assert {line["heading"] for line in lines} == {"operational"}
    with SessionLocal() as db:          # both are sub-categories of the Expense master, each once
        assert sorted(head.name for head in db.query(EeeTaxiExpenseHead).filter(EeeTaxiExpenseHead.name.in_(OURS))) == ["Operation Advance", "Salary Advance"]

    moved = _entry(client, dispatcher, method="put", url=f"{ENTRIES}/{old['id']}")
    assert moved.status_code == 200, moved.text
    assert {line["expense_type"] for line in _book(client, boss)["expenses"]} == {"Operation Advance"}


# ---- the maintenance manager's own cash ----

def _mechanic(client):      # the maintenance manager: holds the maintenance cash, enters advances and expenses
    return _user(client, "mechanic", {"ops.debit_credit": "saed", "accounts.expenses": "sa", "maint.cash": "e"})


def _accounts(client):      # the accounts manager approves
    return _user(client, "accounts", {"accounts.expenses": "s", "accounts.khata": "s", "accounts.approve": "e"})


def _maint_cash(client, boss):
    return next(w["balance"] for w in client.get(KHATA, headers=boss).json()["wallets"] if w["key"] == "maint")


def test_the_maintenance_managers_advance_is_his_own_line_and_leaves_his_own_cash(client):
    """The user, 31 Dec 2026: "chandra is maintenance manager his cash going to be different from amits cash" and
    "create another category maintenance advance that chandra will select while giving advance"."""
    boss, dispatcher, mechanic = _boss(client), _dispatcher(client), _mechanic(client)
    _open_khata(client, boss)

    assert list(client.get(ENTRIES, headers=mechanic).json()["lookups"]["not_yours"]) == ["Salary Advance", "Operation Advance"]
    refused = _entry(client, mechanic)      # the dispatcher's line is not his
    assert refused.status_code == 400 and refused.json()["detail"] == "An Operation Advance is given by a dispatcher or the manager. Enter it as a Maintenance Advance."
    assert _entry(client, dispatcher, reason_code=MAINTENANCE_ADVANCE).status_code == 400

    # Before the maintenance cash has begun it is in the book and out of no cash.
    first = _entry(client, mechanic, reason_code=MAINTENANCE_ADVANCE, amount=300)
    assert first.status_code == 201, first.text
    assert first.json()["cash_out"] == {"amount": 300, "in_khata": False, "sub_category": "Maintenance Advance", "wallet": "maint"}
    assert first.json()["advance_date"] == TODAY.isoformat()          # an advance of its own, with the day it was given
    [line] = _book(client, boss)["expenses"]
    assert (line["heading"], line["expense_type"], line["wallet"], line["status"], line["khata_id"]) == ("maintenance", "Maintenance Advance", "maint", "approved", None)
    assert line["origin_at"] == {"driver": "EEED/VK/9001", "name": "TEST DRIVER", "month": TODAY.strftime("%Y-%m")}
    assert _cash(client, boss) == 50000 and _maint_cash(client, boss) == 0

    # Once it has: out of the maintenance cash, and the cash in hand is not touched.
    assert client.put(f"{KHATA}/opening", json={"on": OPENED.isoformat(), "amount": 8000, "wallet": "maint"}, headers=boss).status_code == 200
    second = _entry(client, mechanic, reason_code=MAINTENANCE_ADVANCE, amount=500).json()
    assert second["cash_out"]["in_khata"] and _maint_cash(client, boss) == 7500 and _cash(client, boss) == 50000
    # The dispatcher's goes on leaving the cash in hand.
    _entry(client, dispatcher)
    assert _cash(client, boss) == 50000 - 270 and _maint_cash(client, boss) == 7500
    # Deleted, the maintenance cash has it back.
    assert client.delete(f"{ENTRIES}/{second['id']}", headers=mechanic).status_code == 204
    assert _maint_cash(client, boss) == 8000


def test_an_expense_stands_in_the_book_of_whoever_entered_it_and_leaves_that_cash(client):
    boss, dispatcher, mechanic, accounts = _boss(client), _user(client, "branch", {"accounts.expenses": "sa"}), _mechanic(client), _accounts(client)
    _open_khata(client, boss)

    def spend(headers, amount):
        body = {"expense_date": TODAY.isoformat(), "branch": "Vasant Kunj", "heading": "maintenance", "expense_type": "Others", "amount": amount,
                "bill_type": "NON-GST", "remarks": "Wiper blades", "pay_mode": "cash"}
        made = client.post(EXPENSES, data={"data": json.dumps(body)}, files={"bill": ("bill.png", _photo(), "image/png")}, headers=headers)
        assert made.status_code == 201, made.text
        return made.json()

    his, theirs = spend(mechanic, 900), spend(dispatcher, 400)
    assert (his["wallet"], theirs["wallet"]) == ("maint", "")           # the category is what was bought, the wallet whose cash it was
    # The book opens on one's own cash, and has the figures of each apart.
    page = client.get(EXPENSES, headers=mechanic).json()
    assert page["mine"] == "maint" and client.get(EXPENSES, headers=dispatcher).json()["mine"] == ""
    assert (page["cards_by_wallet"]["maint"]["pending"]["total"], page["cards_by_wallet"][""]["pending"]["total"], page["cards"]["pending"]["total"]) == (900, 400, 1300)

    # His waits for the maintenance cash to begin; then it comes out of it and not out of the cash in hand.
    early = client.post(f"{EXPENSES}/{his['id']}/approve", headers=accounts)
    assert early.status_code == 400 and "maintenance cash has not begun" in early.json()["detail"]
    assert client.put(f"{KHATA}/opening", json={"on": OPENED.isoformat(), "amount": 8000, "wallet": "maint"}, headers=boss).status_code == 200
    assert client.post(f"{EXPENSES}/{his['id']}/approve", headers=accounts).status_code == 200
    assert client.post(f"{EXPENSES}/{theirs['id']}/approve", headers=accounts).status_code == 200
    assert _maint_cash(client, boss) == 8000 - 900 and _cash(client, boss) == 50000 - 400
    seen = client.get(EXPENSES, headers=accounts).json()
    assert (seen["maint_cash"], seen["cash_in_hand"]) == (7100, 49600)
    assert seen["cards_by_wallet"]["maint"]["maintenance"]["total"] == 900 and seen["cards_by_wallet"][""]["maintenance"]["total"] == 400


def test_an_admin_holds_no_maintenance_cash_by_being_an_admin(client):
    boss = _boss(client)
    assert client.get(EXPENSES, headers=boss).json()["mine"] == ""
    assert "Maintenance Advance" in client.get(ENTRIES, headers=boss).json()["lookups"]["not_yours"]


# ---- a Uniform & Kit bill: GST on a line, Paid or Not paid ----

def _stock(client, boss, name="Tissue Box"):
    body = client.get(ASSETS, headers=boss).json()
    item = next(item for item in body["items"] if item["name"] == name)
    lines = [{"item_id": item["id"], "quantity": 1, "amount": 50}]
    assert client.put(f"{ASSETS}/opening", json={"doc_date": OPENED.isoformat(), "lines": lines}, headers=boss).status_code == 200
    return item["id"]


def _bill(client, headers, lines, proof=False, **more):
    data = {"doc_date": TODAY.isoformat(), "bill_no": "T-17", "vendor": "City Stores", "remarks": "", "lines": lines, **more}
    files = {"bill_copy": ("bill.png", _photo(), "image/png"), **({"pay_proof": ("upi.png", _photo(), "image/png")} if proof else {})}
    return client.post(f"{ASSETS}/bills", data={"data": json.dumps(data)}, files=files, headers=headers)


def _doc(body, bill_no="T-17"):
    return next(doc for doc in body["docs"] if doc["bill_no"] == bill_no)


def test_gst_on_a_line_is_added_to_the_amount_and_without_it_the_amount_is_the_whole(client):
    boss = _boss(client)
    tissue = _stock(client, boss)
    torch = next(item["id"] for item in client.get(ASSETS, headers=boss).json()["items"] if item["name"] == "Torch")

    saved = _bill(client, boss, [{"item_id": tissue, "quantity": 10, "amount": 500, "gst_percent": 18},
                                 {"item_id": torch, "quantity": 2, "amount": 130}], paid=False)
    assert saved.status_code == 201, saved.text
    body = saved.json()

    doc = _doc(body)
    assert doc["amount"] == 720 and doc["gst"] == 90 and not doc["paid"]            # 500 + 18% = 590, and 130 as it is
    by_item = {line["item"]: line for line in doc["lines"]}
    assert (by_item["Tissue Box"]["amount"], by_item["Tissue Box"]["gst_percent"], by_item["Tissue Box"]["gst"]) == (590, 18, 90)
    assert (by_item["Torch"]["amount"], by_item["Torch"]["gst"]) == (130, 0)
    # The stock is worth what was paid for it: the count's 50 and the bill's 590, GST included.
    tissue_now = next(item for item in body["items"] if item["name"] == "Tissue Box")
    assert (tissue_now["quantity"], tissue_now["value"]) == (11, 640)
    # Not paid: nothing in the Expense Book.
    assert _book(client, boss)["expenses"] == []


def test_a_paid_bill_goes_out_of_the_cash_in_hand_and_into_the_expense_book_with_its_proof(client):
    boss, dispatcher = _boss(client), _dispatcher(client)
    _open_khata(client, boss)
    tissue = _stock(client, boss)

    saved = _bill(client, dispatcher, [{"item_id": tissue, "quantity": 10, "amount": 500, "gst_percent": 18}], proof=True, paid=True)
    assert saved.status_code == 201, saved.text
    doc = _doc(saved.json())
    assert doc["paid"] and doc["paid_on"] == TODAY.isoformat() and doc["pay_proof"] and doc["in_khata"]

    [line] = _book(client, boss)["expenses"]
    assert (line["status"], line["pay_mode"], line["amount"], line["expense_type"], line["origin"]) == ("approved", "cash", 590, "Uniform & Kit", "Uniform & Kit")
    assert line["remarks"] == "Bill T-17 of City Stores: Tissue Box 10" and line["entered_by"] == "dispatcher@links.test.com"
    assert _cash(client, boss) == 50000 - 590
    # The bill's copy and the payment's proof open from the Expense Book and from the bill.
    assert client.get(f"{EXPENSES}/{line['id']}/bill", headers=boss).status_code == 200
    assert client.get(f"{EXPENSES}/{line['id']}/payment", headers=boss).status_code == 200
    assert client.get(f"{ASSETS}/docs/{doc['id']}/payment", headers=boss).status_code == 200


def test_the_proof_of_the_payment_is_not_required(client):
    boss = _boss(client)
    _open_khata(client, boss)
    tissue = _stock(client, boss)

    doc = _doc(_bill(client, boss, [{"item_id": tissue, "quantity": 4, "amount": 200}], paid=True).json())

    assert doc["paid"] and not doc["pay_proof"] and _cash(client, boss) == 50000 - 200
    assert client.get(f"{ASSETS}/docs/{doc['id']}/payment", headers=boss).status_code == 404


def test_a_bill_not_paid_is_marked_paid_later_and_a_payment_marked_by_mistake_is_taken_back(client):
    boss = _boss(client)
    _open_khata(client, boss)
    tissue = _stock(client, boss)
    doc = _doc(_bill(client, boss, [{"item_id": tissue, "quantity": 4, "amount": 200}], paid=False).json())
    assert _cash(client, boss) == 50000

    yesterday = (TODAY - timedelta(days=1)).isoformat()
    paid = client.post(f"{ASSETS}/docs/{doc['id']}/paid", data={"data": json.dumps({"paid_on": yesterday})}, headers=boss)
    assert paid.status_code == 200, paid.text
    assert _doc(paid.json())["paid_on"] == yesterday and _cash(client, boss) == 50000 - 200
    # Pressed again it corrects the day and adds the proof: one line, never two.
    again = client.post(f"{ASSETS}/docs/{doc['id']}/paid", data={"data": json.dumps({"paid_on": TODAY.isoformat()})},
                        files={"pay_proof": ("upi.png", _photo(), "image/png")}, headers=boss)
    assert _doc(again.json())["paid_on"] == TODAY.isoformat() and _doc(again.json())["pay_proof"]
    assert len(_book(client, boss)["expenses"]) == 1 and _cash(client, boss) == 50000 - 200
    tomorrow = (TODAY + timedelta(days=1)).isoformat()
    assert client.post(f"{ASSETS}/docs/{doc['id']}/paid", data={"data": json.dumps({"paid_on": tomorrow})}, headers=boss).status_code == 400

    back = client.post(f"{ASSETS}/docs/{doc['id']}/unpaid", headers=boss)
    assert back.status_code == 200 and not _doc(back.json())["paid"]
    assert _book(client, boss)["expenses"] == [] and _cash(client, boss) == 50000
    assert client.post(f"{ASSETS}/docs/{doc['id']}/unpaid", headers=boss).status_code == 400


def test_deleting_a_paid_bill_takes_its_expense_back(client):
    boss = _boss(client)
    _open_khata(client, boss)
    tissue = _stock(client, boss)
    doc = _doc(_bill(client, boss, [{"item_id": tissue, "quantity": 4, "amount": 200}], paid=True).json())
    assert _cash(client, boss) == 50000 - 200

    assert client.delete(f"{ASSETS}/docs/{doc['id']}", headers=boss).status_code == 200

    assert _book(client, boss)["expenses"] == [] and _cash(client, boss) == 50000


def test_marking_paid_needs_add_and_taking_it_back_needs_delete(client):
    boss = _boss(client)
    _open_khata(client, boss)
    tissue = _stock(client, boss)
    doc = _doc(_bill(client, boss, [{"item_id": tissue, "quantity": 4, "amount": 200}], paid=False).json())
    reader = _user(client, "reader", {"ops.uniform_kit": "s"})
    adder = _user(client, "adder", {"ops.uniform_kit": "sa"})
    day = {"data": json.dumps({"paid_on": TODAY.isoformat()})}

    assert client.post(f"{ASSETS}/docs/{doc['id']}/paid", data=day, headers=reader).status_code == 403
    assert client.post(f"{ASSETS}/docs/{doc['id']}/paid", data=day, headers=adder).status_code == 200
    assert client.post(f"{ASSETS}/docs/{doc['id']}/unpaid", headers=adder).status_code == 403


def test_the_same_item_on_two_lines_with_different_gst_is_refused(client):
    boss = _boss(client)
    tissue = _stock(client, boss)

    refused = _bill(client, boss, [{"item_id": tissue, "quantity": 1, "amount": 50, "gst_percent": 18},
                                   {"item_id": tissue, "quantity": 1, "amount": 50, "gst_percent": 5}], paid=False)

    assert refused.status_code == 400 and "different GST" in refused.json()["detail"]


def test_the_script_posts_the_advances_entered_before_the_rule_once_and_only_with_write(client):
    """`scripts.post_advances`: an advance saved before 31 Dec 2026 has no line of the book until it is asked for."""
    from scripts.post_advances import run
    boss, dispatcher, hr = _boss(client), _dispatcher(client), _hr(client)
    _open_khata(client, boss)
    assert _entry(client, dispatcher).status_code == 201
    assert _entry(client, hr, reason_code=SALARY_ADVANCE, amount=5000).status_code == 201
    with SessionLocal() as db:          # as they stood before the rule: entered, and in no book
        db.query(EeeTaxiKhataEntry).filter(EeeTaxiKhataEntry.ref_type == "expense").delete(synchronize_session=False)
        db.query(EeeTaxiBranchExpense).delete()
        db.commit()
    assert _book(client, boss)["expenses"] == [] and _cash(client, boss) == 50000

    with SessionLocal() as db:
        looked = run(db, None, write=False)
    assert (len(looked["lines"]), looked["total"], looked["since"]) == (1, 270, OPENED)     # HR's own is not one of them
    assert _book(client, boss)["expenses"] == []

    with SessionLocal() as db:
        assert run(db, None, write=True)["total"] == 270
    [line] = _book(client, boss)["expenses"]
    assert (line["amount"], line["origin"], line["status"]) == (270, "Driver Debit Credit", "approved")
    assert _cash(client, boss) == 50000 - 270
    with SessionLocal() as db:
        assert run(db, None, write=True)["lines"] == []                                      # nothing twice
    assert _cash(client, boss) == 50000 - 270
