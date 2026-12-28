"""The Expense Book and the Expense master (the user, 18 and 28 Dec 2026)."""
import io
import json
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.database import SessionLocal
from app.main import app
from app.models import EeeTaxiBranchExpense, EeeTaxiExpenseHead, EeeTaxiKhataEntry, EeeTaxiNotification, User, UserRole
from app.services import eee_taxi_expenses as expenses
from app.services.auth import get_password_hash
from app.services.eee_rights import to_permissions
from app.services.eee_taxi_mis_query import ist_today

API = "/api/eee-taxi/expenses"
NOTES = "/api/eee-taxi/notifications"
MASTER = "/api/eee-taxi/expense-master"
FIRST = {"operational": ["Parking", "Puncture", "Driver Conveyance", "Client Rented Cab", "Water Bottle Client", "Dry Clean"],
         "branch": ["Electricity", "Water", "Staff Welfare", "Driver Welfare", "Office Maintenance"]}     # the user's own list


def _photo() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (60, 40), "green").save(out, format="PNG")
    return out.getvalue()


@pytest.fixture()
def client():
    with TestClient(app) as c:
        with SessionLocal() as db:
            for model in (EeeTaxiBranchExpense, EeeTaxiNotification):
                db.query(model).delete()
            first = [name for names in FIRST.values() for name in names]
            db.query(EeeTaxiExpenseHead).filter(EeeTaxiExpenseHead.name.notin_(first)).delete(synchronize_session=False)
            db.query(EeeTaxiKhataEntry).delete()
            db.query(User).filter(User.email.like("%@expense.test.com")).delete(synchronize_session=False)
            db.commit()
        yield c


def _user(client, email, rights, role=UserRole.USER):
    with SessionLocal() as db:
        db.query(User).filter(User.email == email).delete()
        db.add(User(email=email, hashed_password=get_password_hash("Password123"), role=role, is_active=True,
                    full_name=email.split("@")[0].title(), permissions=to_permissions(rights) if rights else ["eee_taxi"]))
        db.commit()
    token = client.post("/api/auth/login", json={"email": email, "password": "Password123"}).json()["access_token"]
    return {"Authorization": "Bearer " + token}


def _branch(client):      # enters expenses, cannot clear them
    return _user(client, "amit@expense.test.com", {"accounts.expenses": "sae"})


def _accounts(client):    # the accounts manager: Edit on the Khata book approves them
    return _user(client, "nitin@expense.test.com", {"accounts.expenses": "s", "accounts.khata": "sae"})


def _send(client, headers, data=None, method="post", url=API, bill=False):
    body = {"expense_date": ist_today().isoformat(), "branch": "Vasant Kunj", "expense_type": "Staff Welfare", "amount": 1140,
            "bill_date": ist_today().isoformat(), "bill_type": "NON-GST", "remarks": "Tea and snacks", "pay_mode": "cash", **(data or {})}
    files = {"bill": ("bill.png", _photo(), "image/png")} if bill else None
    return getattr(client, method)(url, data={"data": json.dumps(body)}, files=files, headers=headers)


def _open_khata(client, admin):
    assert client.put("/api/eee-taxi/khata/opening", json={"on": "2026-12-01", "amount": 50000}, headers=admin).status_code == 200


def test_an_expense_waits_for_the_accounts_side_who_are_told_at_once(client):
    branch, accounts = _branch(client), _accounts(client)
    made = _send(client, branch, bill=True)
    assert made.status_code == 201, made.text
    row = made.json()
    assert (row["status"], row["amount"], row["has_bill"]) == ("pending", 1140, True) and row["told"] >= 1
    # the accounts manager has a note, the branch user has none yet
    theirs = client.get(NOTES, headers=accounts).json()
    assert theirs["unseen"] == 1 and theirs["notes"][0]["title"] == "Expense to approve: Rs 1,140 Staff Welfare"
    assert client.get(NOTES, headers=branch).json()["unseen"] == 0
    assert client.post(f"{NOTES}/seen", headers=accounts).json()["seen"] == 1
    # the page: the pending card, the lists the form needs
    page = client.get(API, headers=branch).json()
    assert page["cards"]["pending"] == {"total": 1140, "entries": 1, "cash": 1140, "account": 0} and page["khata_from"] is None
    assert {"heading": "branch", "name": "Staff Welfare"} in page["lookups"]["heads"] and page["lookups"]["branches"][-1] == "Maintenance"
    assert "cash_in_hand" not in page and client.get(API, headers=accounts).json()["cash_in_hand"] is None   # the khata's figure
    # the bill opens for either side
    assert client.get(f"{API}/{row['id']}/bill", headers=accounts).status_code == 200


def test_approving_posts_the_cash_out_of_the_khata_and_tells_the_branch(client):
    admin = _user(client, "admin@expense.test.com", None, role=UserRole.ADMIN)
    branch, accounts = _branch(client), _accounts(client)
    row = _send(client, branch).json()
    # the branch user cannot clear it; the accounts side cannot before the khata has its opening
    assert client.post(f"{API}/{row['id']}/approve", headers=branch).status_code == 403
    early = client.post(f"{API}/{row['id']}/approve", headers=accounts)
    assert early.status_code == 400 and "opening balance" in early.json()["detail"]
    _open_khata(client, admin)
    done = client.post(f"{API}/{row['id']}/approve", headers=accounts)
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "approved" and done.json()["decided_by"] == "nitin@expense.test.com"
    book = client.get("/api/eee-taxi/khata", headers=accounts).json()
    line = next(l for l in book["rows"] if l["ref_type"] == "expense")
    assert (line["kind"], line["amount"], line["category"], line["branch"], line["locked"]) == ("out", 1140, "Staff Welfare", "Vasant Kunj", True)
    assert book["balance"] == 50000 - 1140 == client.get(API, headers=accounts).json()["cash_in_hand"]
    mine = client.get(NOTES, headers=branch).json()
    assert mine["unseen"] == 1 and mine["notes"][0]["title"].startswith("Expense approved")
    # approved: it stays, cannot be changed, and cannot be rejected or removed
    assert _send(client, branch, {"amount": 2000}, method="put", url=f"{API}/{row['id']}").status_code == 400
    assert client.post(f"{API}/{row['id']}/reject", json={"note": "no"}, headers=accounts).status_code == 400
    assert client.delete(f"{API}/{row['id']}", headers=admin).status_code == 400
    assert client.delete(f"/api/eee-taxi/khata/{line['id']}", headers=admin).status_code == 400   # the khata line is the app's


def test_rejecting_needs_a_reason_and_tells_the_branch(client):
    branch, accounts = _branch(client), _accounts(client)
    row = _send(client, branch).json()
    assert client.post(f"{API}/{row['id']}/reject", json={"note": ""}, headers=accounts).status_code == 400
    back = client.post(f"{API}/{row['id']}/reject", json={"note": "Bill is not readable"}, headers=accounts).json()
    assert (back["status"], back["decision_note"]) == ("rejected", "Bill is not readable")
    note = client.get(NOTES, headers=branch).json()["notes"][0]
    assert note["title"].startswith("Expense rejected") and "not readable" in note["text"]
    # a rejected one can be removed, by someone with Delete on the page (the branch user has See, Add, Edit only)
    assert client.delete(f"{API}/{row['id']}", headers=branch).status_code == 403
    admin = _user(client, "admin@expense.test.com", None, role=UserRole.ADMIN)
    assert client.delete(f"{API}/{row['id']}", headers=admin).status_code == 204
    assert client.get(API, headers=branch).json()["expenses"] == []


def test_account_pay_never_touches_the_cash_and_is_to_pay_until_it_is_marked_paid(client):
    admin = _user(client, "admin@expense.test.com", None, role=UserRole.ADMIN)
    branch, accounts = _branch(client), _accounts(client)
    assert "Cash or Account Pay" in _send(client, branch, {"pay_mode": ""}).json()["detail"]
    assert "who is to be paid" in _send(client, branch, {"pay_mode": "account"}).json()["detail"]
    row = _send(client, branch, {"expense_type": "Electricity", "pay_mode": "account", "pay_to": "BSES, consumer 1234", "amount": 9000}).json()
    today = ist_today().isoformat()
    paid = {"paid_on": today, "paid_ref": "UTR 99887766"}
    assert client.post(f"{API}/{row['id']}/paid", json=paid, headers=accounts).status_code == 400          # approved first
    # approved with no opening on the khata: the account is not the cash in hand
    assert client.post(f"{API}/{row['id']}/approve", headers=accounts).json()["khata_id"] is None
    _open_khata(client, admin)
    page = client.get(API, headers=accounts).json()
    assert page["cards"]["to_pay"]["total"] == 9000 and page["cash_in_hand"] == 50000
    assert page["cards"]["branch"] == {"total": 9000, "entries": 1, "cash": 0, "account": 9000}
    # still to pay in a later month's reading, and it needs the reference and a day that has come
    assert [e["id"] for e in client.get(API, params={"month": "2025-01"}, headers=accounts).json()["expenses"]] == [row["id"]]
    assert client.post(f"{API}/{row['id']}/paid", json={**paid, "paid_ref": ""}, headers=accounts).status_code == 400
    tomorrow = (ist_today() + timedelta(days=1)).isoformat()
    assert client.post(f"{API}/{row['id']}/paid", json={**paid, "paid_on": tomorrow}, headers=accounts).status_code == 400
    assert client.post(f"{API}/{row['id']}/paid", json=paid, headers=branch).status_code == 403
    done = client.post(f"{API}/{row['id']}/paid", json=paid, headers=accounts).json()
    assert (done["paid_on"], done["paid_ref"], done["paid_by"]) == (today, "UTR 99887766", "nitin@expense.test.com")
    after = client.get(API, headers=accounts).json()
    assert after["cards"]["to_pay"]["entries"] == 0 and after["cash_in_hand"] == 50000
    assert [note["title"].split(":")[0] for note in client.get(NOTES, headers=branch).json()["notes"]] == ["Expense paid", "Expense approved"]


def test_cash_spent_before_the_khata_began_leaves_the_cash_in_hand_as_it_was_counted(client):
    admin = _user(client, "admin@expense.test.com", None, role=UserRole.ADMIN)
    branch, accounts = _branch(client), _accounts(client)
    old = _send(client, branch, {"expense_date": (ist_today() - timedelta(days=5)).isoformat()}).json()
    client.put("/api/eee-taxi/khata/opening", json={"on": ist_today().isoformat(), "amount": 666000}, headers=admin)
    done = client.post(f"{API}/{old['id']}/approve", headers=accounts)
    assert done.status_code == 200 and (done.json()["status"], done.json()["khata_id"]) == ("approved", None)
    assert client.get(API, headers=accounts).json()["cash_in_hand"] == 666000


def test_nobody_approves_their_own_and_the_manager_is_told_and_not_every_admin(client):
    admin = _user(client, "admin@expense.test.com", None, role=UserRole.ADMIN)
    _open_khata(client, admin)
    accounts = _accounts(client)
    mine = _send(client, admin).json()
    refused = client.post(f"{API}/{mine['id']}/approve", headers=admin)
    assert refused.status_code == 400 and "yourself" in refused.json()["detail"]
    assert client.post(f"{API}/{mine['id']}/approve", headers=accounts).status_code == 200
    _send(client, _branch(client))
    assert client.get(NOTES, headers=admin).json()["notes"][0]["title"].startswith("Expense approved")     # of the admin's own


def test_the_master_keeps_the_sub_categories_under_two_headings(client):
    keeper = _user(client, "keeper@expense.test.com", {"masters.expenses": "sae"})
    branch = _branch(client)
    page = client.get(MASTER, headers=keeper).json()
    assert [h["name"] for h in page["headings"]] == ["Operational Expense", "Branch Expense"]
    assert {key: [h["name"] for h in page["heads"] if h["heading"] == key] for key in FIRST} == FIRST
    assert client.post(MASTER, json={"heading": "branch", "name": "Internet"}, headers=branch).status_code == 403
    made = client.post(MASTER, json={"heading": "branch", "name": "  Internet  bill "}, headers=keeper).json()
    head = next(h for h in made["heads"] if h["name"] == "Internet bill")
    twice = client.post(MASTER, json={"heading": "operational", "name": "internet BILL"}, headers=keeper)
    assert twice.status_code == 400 and "already in the master, under Branch Expense" in twice.json()["detail"]
    # on the form at once; a new name and heading are carried to the expense and to its line of the khata
    row = _send(client, branch, {"expense_type": "Internet bill"}).json()
    _open_khata(client, _user(client, "admin@expense.test.com", None, role=UserRole.ADMIN))
    client.post(f"{API}/{row['id']}/approve", headers=_accounts(client))
    assert client.put(f"{MASTER}/{head['id']}", json={"heading": "operational", "name": "Internet"}, headers=keeper).status_code == 200
    with SessionLocal() as db:
        kept = db.get(EeeTaxiBranchExpense, row["id"])
        assert (kept.expense_type, kept.heading, db.get(EeeTaxiKhataEntry, kept.khata_id).category) == ("Internet", "operational", "Internet")
    # used: switched off and not deleted, and then the form is refused it
    admin = _user(client, "admin@expense.test.com", None, role=UserRole.ADMIN)
    assert client.delete(f"{MASTER}/{head['id']}", headers=keeper).status_code == 403                      # no Delete tick
    assert "switch it off" in client.delete(f"{MASTER}/{head['id']}", headers=admin).json()["detail"]
    client.put(f"{MASTER}/{head['id']}", json={"heading": "operational", "name": "Internet", "active": False}, headers=keeper)
    assert "from the list" in _send(client, branch, {"expense_type": "Internet"}).json()["detail"]


def test_an_expense_of_the_old_list_needs_a_sub_category_before_it_is_approved(client):
    _open_khata(client, _user(client, "admin@expense.test.com", None, role=UserRole.ADMIN))
    branch, accounts = _branch(client), _accounts(client)
    with SessionLocal() as db:
        old = EeeTaxiBranchExpense(expense_date=ist_today(), branch="Vasant Kunj", expense_type="Others", amount=400, entered_by="amit@expense.test.com")
        db.add(old)
        db.commit()
        old_id = old.id
    refused = client.post(f"{API}/{old_id}/approve", headers=accounts)
    assert refused.status_code == 400 and "pick the sub-category" in refused.json()["detail"]
    saved = _send(client, branch, {"expense_type": "Puncture", "amount": 400}, method="put", url=f"{API}/{old_id}").json()
    assert (saved["heading"], saved["expense_type"]) == ("operational", "Puncture")
    assert client.post(f"{API}/{old_id}/approve", headers=accounts).status_code == 200


def test_appsheet_rows_come_in_approved_as_history_without_a_khata_line(client):
    row = {"source_id": "68b496dc", "expense_date": date(2026, 12, 14), "branch": "Vasant Kunj", "expense_type": "Staff Welfare",
           "maintenance_type": "", "amount": 1140, "bill_date": date(2026, 12, 10), "bill_type": "NON-GST", "remarks": "",
           "entered_by": "amit.kumar@eeetaxi.com"}
    with SessionLocal() as db:
        assert expenses.import_rows(db, [row]) == {"added": 1, "updated": 0, "same": 0, "left_alone": 0}
        db.commit()
        assert expenses.import_rows(db, [dict(row, amount=1200)])["updated"] == 1
        db.commit()
    branch = _branch(client)
    page = client.get(API, params={"month": "2026-12"}, headers=branch).json()
    loaded = page["expenses"][0]
    assert (loaded["status"], loaded["appsheet_bill"], loaded["amount"], loaded["khata_id"], loaded["heading"]) == ("approved", True, 1200, None, "branch")
    assert client.get(f"{API}/{loaded['id']}/bill", headers=branch).status_code == 404
