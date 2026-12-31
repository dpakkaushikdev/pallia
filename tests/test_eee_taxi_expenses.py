"""The Expense Book and the Expense master (the user, 18 and 28 Dec 2026)."""
import io
import json
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.database import SessionLocal
from app.main import app
from app.models import EeeTaxiBranchExpense, EeeTaxiCashRequest, EeeTaxiExpenseHead, EeeTaxiKhataEntry, EeeTaxiNotification, User, UserRole
from app.services import eee_taxi_expenses as expenses
from app.services.auth import get_password_hash
from app.services.eee_rights import to_permissions
from app.services.eee_taxi_mis_query import ist_today

API = "/api/eee-taxi/expenses"
NOTES = "/api/eee-taxi/notifications"
MASTER = "/api/eee-taxi/expense-master"
KHATA = "/api/eee-taxi/khata"
FIRST = {"operational": ["Parking", "Puncture", "Driver Conveyance", "Client Rented Cab", "Water Bottle Client", "Dry Clean", "Others"],
         "branch": ["Electricity", "Water", "Staff Welfare", "Driver Welfare", "Office Maintenance", "Others"]}     # the user's own list, "Others" last in both


def _photo() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (60, 40), "green").save(out, format="PNG")
    return out.getvalue()


@pytest.fixture()
def client():
    with TestClient(app) as c:
        with SessionLocal() as db:
            for model in (EeeTaxiBranchExpense, EeeTaxiCashRequest, EeeTaxiNotification):
                db.query(model).delete()
            first = [name for names in FIRST.values() for name in names]
            db.query(EeeTaxiExpenseHead).filter(EeeTaxiExpenseHead.name.notin_(first)).delete(synchronize_session=False)
            db.query(EeeTaxiKhataEntry).delete()
            db.query(User).filter(User.email.like("%@expense.test.com")).delete(synchronize_session=False)
            db.commit()
        yield c


def _user(client, email, rights, role=UserRole.USER, is_super=False):
    with SessionLocal() as db:
        db.query(User).filter(User.email == email).delete()
        db.add(User(email=email, hashed_password=get_password_hash("Password123"), role=role, is_active=True, is_super=is_super,
                    full_name=email.split("@")[0].title(), permissions=to_permissions(rights) if rights else ["eee_taxi"]))
        db.commit()
    token = client.post("/api/auth/login", json={"email": email, "password": "Password123"}).json()["access_token"]
    return {"Authorization": "Bearer " + token}


def _branch(client):      # enters expenses, cannot approve them
    return _user(client, "amit@expense.test.com", {"accounts.expenses": "sa"})


def _accounts(client):    # the accounts manager: sees the accounts, and "Approve and pay"
    return _user(client, "nitin@expense.test.com", {"accounts.expenses": "s", "accounts.khata": "s", "accounts.approve": "e"})


def _boss(client):        # the super admin
    return _user(client, "boss@expense.test.com", None, role=UserRole.ADMIN, is_super=True)


def _pay(client, headers, url, day=None, proof=True, **form):
    files = {"proof": ("paid.png", _photo(), "image/png")} if proof else None
    return client.post(url, data={**({"paid_on": (day or ist_today()).isoformat()} if day is not False else {}), **form}, files=files, headers=headers)


def _paid(client, headers, expense_id, day=None, ref="UTR 99887766", proof=True):
    body = {"paid_on": (day or ist_today()).isoformat(), "paid_ref": ref}
    return client.post(f"{API}/{expense_id}/paid", data={"data": json.dumps(body)}, headers=headers,
                       files={"proof": ("paid.png", _photo(), "image/png")} if proof else None)


def _send(client, headers, data=None, method="post", url=API, bill=True):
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
    admin = _boss(client)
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
    # approved: it cannot be changed or rejected, and its line of the khata is the app's
    assert _send(client, branch, {"amount": 2000}, method="put", url=f"{API}/{row['id']}").status_code == 400
    assert client.post(f"{API}/{row['id']}/reject", json={"note": "no"}, headers=accounts).status_code == 400
    assert client.delete(f"{KHATA}/{line['id']}", headers=admin).status_code == 400
    # nor deleted, by the super admin either ("the only option to delete should be from backend database after approval")
    assert client.delete(f"{API}/{row['id']}", headers=accounts).status_code == 403
    refused = client.delete(f"{API}/{row['id']}", headers=admin)
    assert refused.status_code == 400 and "cannot be deleted" in refused.json()["detail"]
    assert client.get(KHATA, headers=accounts).json()["balance"] == 50000 - row["amount"]


def test_rejecting_needs_a_reason_and_tells_the_branch(client):
    branch, accounts = _branch(client), _accounts(client)
    row = _send(client, branch).json()
    assert client.post(f"{API}/{row['id']}/reject", json={"note": ""}, headers=accounts).status_code == 400
    back = client.post(f"{API}/{row['id']}/reject", json={"note": "Bill is not readable"}, headers=accounts).json()
    assert (back["status"], back["decision_note"]) == ("rejected", "Bill is not readable")
    note = client.get(NOTES, headers=branch).json()["notes"][0]
    assert note["title"].startswith("Expense rejected") and "not readable" in note["text"]
    # A page opened before the rejection still shows Approve: the expense stays rejected, with its reason.
    late = client.post(f"{API}/{row['id']}/approve", json={}, headers=accounts)
    assert late.status_code == 400 and "rejected" in late.json()["detail"]
    assert client.post(f"{API}/{row['id']}/reject", json={"note": "Another reason"}, headers=accounts).status_code == 400
    assert client.get(API, headers=branch).json()["expenses"][0]["decision_note"] == "Bill is not readable"
    assert client.delete(f"{API}/{row['id']}", headers=branch).status_code == 403
    admin = _boss(client)
    assert client.delete(f"{API}/{row['id']}", headers=admin).status_code == 204
    assert client.get(API, headers=branch).json()["expenses"] == []


def test_account_pay_never_touches_the_cash_and_is_to_pay_until_it_is_marked_paid(client):
    admin = _boss(client)
    branch, accounts = _branch(client), _accounts(client)
    assert "Cash or Account Pay" in _send(client, branch, {"pay_mode": ""}).json()["detail"]
    assert "who is to be paid" in _send(client, branch, {"pay_mode": "account"}).json()["detail"]
    row = _send(client, branch, {"expense_type": "Electricity", "pay_mode": "account", "pay_to": "BSES, consumer 1234", "amount": 9000}).json()
    today = ist_today().isoformat()
    assert _paid(client, accounts, row["id"]).status_code == 400          # approved first
    # approved with no opening on the khata: the account is not the cash in hand
    assert client.post(f"{API}/{row['id']}/approve", headers=accounts).json()["khata_id"] is None
    _open_khata(client, admin)
    page = client.get(API, headers=accounts).json()
    assert page["cards"]["to_pay"]["total"] == 9000 and page["cash_in_hand"] == 50000
    assert page["cards"]["branch"] == {"total": 9000, "entries": 1, "cash": 0, "account": 9000}
    # still to pay in a later month's reading, and it needs the proof and a day that has come
    assert [e["id"] for e in client.get(API, params={"month": "2025-01"}, headers=accounts).json()["expenses"]] == [row["id"]]
    unproven = _paid(client, accounts, row["id"], proof=False)
    assert unproven.status_code == 400 and "proof of the payment" in unproven.json()["detail"]
    assert client.get(API, headers=accounts).json()["cards"]["to_pay"]["total"] == 9000        # and nothing was kept
    assert _paid(client, accounts, row["id"], day=ist_today() + timedelta(days=1)).status_code == 400
    assert _paid(client, branch, row["id"]).status_code == 403
    done = _paid(client, accounts, row["id"]).json()
    assert (done["paid_on"], done["paid_ref"], done["paid_by"], done["pay_proof"]) == (today, "UTR 99887766", "nitin@expense.test.com", "paid.png")
    assert client.get(f"{API}/{row['id']}/payment", headers=branch).status_code == 200 == client.get(f"{API}/{row['id']}/bill", headers=branch).status_code
    assert _paid(client, accounts, row["id"], ref="UTR 1", proof=False).json()["pay_proof"] == "paid.png"      # corrected, the proof kept
    after = client.get(API, headers=accounts).json()
    assert after["cards"]["to_pay"]["entries"] == 0 and after["cash_in_hand"] == 50000
    assert [note["title"].split(":")[0] for note in client.get(NOTES, headers=branch).json()["notes"]] == ["Expense paid", "Expense approved"]


def test_cash_spent_before_the_khata_began_leaves_the_cash_in_hand_as_it_was_counted(client):
    admin = _boss(client)
    branch, accounts = _branch(client), _accounts(client)
    old = _send(client, branch, {"expense_date": (ist_today() - timedelta(days=5)).isoformat()}).json()
    client.put("/api/eee-taxi/khata/opening", json={"on": ist_today().isoformat(), "amount": 666000}, headers=admin)
    done = client.post(f"{API}/{old['id']}/approve", headers=accounts)
    assert done.status_code == 200 and (done.json()["status"], done.json()["khata_id"]) == ("approved", None)
    assert client.get(API, headers=accounts).json()["cash_in_hand"] == 666000


def test_the_accounts_manager_and_the_super_admin_approve_and_no_other_admin(client):
    boss, accounts = _boss(client), _accounts(client)
    amit = _user(client, "admin@expense.test.com", None, role=UserRole.ADMIN)
    _open_khata(client, boss)
    row = _send(client, amit).json()
    client.get(NOTES, headers=boss)
    assert client.get(NOTES, headers=accounts).json()["unseen"] == 1 and client.get(NOTES, headers=boss).json()["unseen"] == 0    # the manager alone is told
    own = _send(client, boss).json()
    assert client.post(f"{API}/{row['id']}/approve", headers=amit).status_code == 403
    refused = client.post(f"{API}/{own['id']}/approve", headers=boss)
    assert refused.status_code == 400 and "yourself" in refused.json()["detail"]
    assert client.post(f"{API}/{own['id']}/approve", headers=amit).status_code == 403
    assert client.post(f"{API}/{row['id']}/approve", headers=boss).status_code == 200
    assert client.post(f"{API}/{own['id']}/approve", headers=accounts).status_code == 200


def test_an_expense_needs_its_bill_and_only_whoever_entered_it_corrects_it(client):
    branch, other = _branch(client), _user(client, "other@expense.test.com", {"accounts.expenses": "saed"})
    bare = _send(client, branch, bill=False)
    assert bare.status_code == 400 and "Attach the bill" in bare.json()["detail"]
    assert client.get(API, headers=branch).json()["expenses"] == []
    row = _send(client, branch).json()
    assert _send(client, other, {"amount": 5}, method="put", url=f"{API}/{row['id']}").status_code == 403
    assert _send(client, branch, {"amount": 1200}, method="put", url=f"{API}/{row['id']}", bill=False).json()["amount"] == 1200   # its bill stays
    assert client.delete(f"{API}/{row['id']}", headers=other).status_code == 403


def test_money_asked_for_is_in_the_khata_once_it_is_paid_with_its_proof(client):
    """The user, 28 Dec 2026: the khata has 66,000, Amit asks for 10,000, Accounts pays with the proof: 76,000."""
    boss, accounts = _boss(client), _accounts(client)
    amit = _user(client, "admin@expense.test.com", None, role=UserRole.ADMIN)
    ask = {"amount": 10000, "reason": "Branch cash for the week"}
    assert client.post(f"{KHATA}/requests", json=ask, headers=amit).status_code == 400                        # no opening yet
    # the opening balance and a line by hand are the super admin's, not any admin's nor the manager's
    for headers, code in ((amit, 403), (accounts, 403), (boss, 200)):
        assert client.put(f"{KHATA}/opening", json={"on": ist_today().isoformat(), "amount": 66000}, headers=headers).status_code == code
        line = {"entry_date": ist_today().isoformat(), "kind": "in", "category": "Other income", "amount": 1}
        assert client.post(KHATA, json=line, headers=headers).status_code == code
    client.delete(f"{KHATA}/{next(row['id'] for row in client.get(KHATA, headers=boss).json()['rows'] if row['amount'] == 1)}", headers=boss)
    asked = client.post(f"{KHATA}/requests", json=ask, headers=amit).json()
    assert asked["status"] == "pending" and asked["told"] >= 1
    assert client.get(NOTES, headers=accounts).json()["notes"][0]["title"] == "Money asked for: Rs 10,000"
    url = f"{KHATA}/requests/{asked['id']}"
    assert _pay(client, amit, f"{url}/pay").status_code == 403                                                 # Amit is no approver
    assert "proof of the payment" in _pay(client, accounts, f"{url}/pay", proof=False).json()["detail"]
    assert _pay(client, accounts, f"{url}/pay", day=ist_today() - timedelta(days=3)).status_code == 400       # before the khata began
    assert client.get(KHATA, headers=amit).json()["balance"] == 66000
    assert _pay(client, accounts, f"{url}/pay", paid_ref="UTR 5").json()["status"] == "paid"
    book = client.get(KHATA, headers=amit).json()
    line = next(row for row in book["rows"] if row["ref_type"] == "request")
    assert book["balance"] == 76000 and (line["category"], line["kind"], line["locked"], line["has_proof"]) == ("Money from the account", "in", True, True)
    assert client.get(f"{KHATA}/{line['id']}/proof", headers=amit).status_code == 200
    assert _pay(client, accounts, f"{url}/pay").status_code == 400                                             # not twice
    assert client.get(NOTES, headers=amit).json()["notes"][0]["title"] == "Money sent: Rs 10,000"
    assert client.delete(url, headers=amit).status_code == 403                                                 # in the khata: the super admin's
    assert client.delete(url, headers=boss).status_code == 204 and client.get(KHATA, headers=boss).json()["balance"] == 66000


def test_money_asked_for_is_rejected_with_a_reason_or_withdrawn(client):
    boss, accounts, amit = _boss(client), _accounts(client), _user(client, "asker@expense.test.com", {"accounts.khata": "sa"})
    _open_khata(client, boss)
    one, two = (client.post(f"{KHATA}/requests", json={"amount": 500, "reason": "Fuel"}, headers=amit).json()["id"] for _ in range(2))
    assert client.post(f"{KHATA}/requests/{one}/reject", data={"note": ""}, headers=accounts).status_code == 400
    assert client.post(f"{KHATA}/requests/{one}/reject", data={"note": "Enough in hand"}, headers=accounts).json()["status"] == "rejected"
    assert client.delete(f"{KHATA}/requests/{two}", headers=accounts).status_code == 403                       # no Add, and not his
    assert client.delete(f"{KHATA}/requests/{two}", headers=amit).status_code == 204
    assert [row["status"] for row in client.get(KHATA, headers=amit).json()["requests"]] == ["rejected"]


def test_the_super_admins_account_is_changed_by_nobody_else(client):
    _boss(client)
    amit = _user(client, "admin@expense.test.com", None, role=UserRole.ADMIN)
    boss = next(user for user in client.get("/api/auth/users", headers=amit).json() if user["email"] == "boss@expense.test.com")
    assert boss["is_super"] is True
    assert client.patch(f"/api/auth/users/{boss['id']}", json={"password": "Password999"}, headers=amit).status_code == 403
    assert client.delete(f"/api/auth/users/{boss['id']}", headers=amit).status_code == 403


def test_the_master_keeps_the_sub_categories_under_two_headings(client):
    keeper, admin = _user(client, "keeper@expense.test.com", {"masters.expenses": "sae"}), _boss(client)
    branch = _branch(client)
    page = client.get(MASTER, headers=keeper).json()
    assert [h["name"] for h in page["headings"]] == ["Operational Expense", "Branch Expense", "Maintenance Expense"]
    assert {key: [h["name"] for h in page["heads"] if h["heading"] == key] for key in FIRST} == FIRST
    assert client.post(MASTER, json={"heading": "branch", "name": "Internet"}, headers=branch).status_code == 403
    made = client.post(MASTER, json={"heading": "branch", "name": "  Internet  bill "}, headers=keeper).json()
    head = next(h for h in made["heads"] if h["name"] == "Internet bill")
    twice = client.post(MASTER, json={"heading": "branch", "name": "internet BILL"}, headers=keeper)
    assert twice.status_code == 400 and "already in the master, under Branch Expense" in twice.json()["detail"]
    # on the form at once; a new name and heading are carried to the expense and to its line of the khata
    row = _send(client, branch, {"expense_type": "Internet bill"}).json()
    _open_khata(client, admin)
    client.post(f"{API}/{row['id']}/approve", headers=_accounts(client))
    renamed = {"heading": "operational", "name": "Internet"}
    assert client.put(f"{MASTER}/{head['id']}", json=renamed, headers=keeper).status_code == 403            # adding is his, changing is not
    assert client.put(f"{MASTER}/{head['id']}", json=renamed, headers=admin).status_code == 200
    with SessionLocal() as db:
        kept = db.get(EeeTaxiBranchExpense, row["id"])
        assert (kept.expense_type, kept.heading, db.get(EeeTaxiKhataEntry, kept.khata_id).category) == ("Internet", "operational", "Internet")
    # used: switched off and not deleted, and then the form is refused it
    assert "switch it off" in client.delete(f"{MASTER}/{head['id']}", headers=admin).json()["detail"]
    client.put(f"{MASTER}/{head['id']}", json={"heading": "operational", "name": "Internet", "active": False}, headers=admin)
    assert "from the list" in _send(client, branch, {"expense_type": "Internet"}).json()["detail"]


def test_an_expense_of_the_old_list_is_given_its_sub_category_while_it_is_approved(client):
    """The user, 28 Dec 2026: "why i cant approve these older entries"."""
    _open_khata(client, _boss(client))
    accounts = _accounts(client)
    with SessionLocal() as db:
        old = EeeTaxiBranchExpense(expense_date=ist_today(), branch="Vasant Kunj", expense_type="Others", amount=400, entered_by="amit@expense.test.com",
                                   proof_name="b.png", proof_type="image/png", proof_data=_photo())
        db.add(old)
        db.commit()
        old_id = old.id
    approve = lambda **body: client.post(f"{API}/{old_id}/approve", json=body, headers=accounts)  # noqa: E731
    for body, why in (({}, "Choose the sub-category"), ({"expense_type": "Others"}, "Choose the category: Operational Expense or Branch Expense or Maintenance Expense."),
                      ({"heading": "branch", "expense_type": "Puncture"}, "Choose the sub-category"), ({"heading": "x", "expense_type": "Others"}, "Choose the category")):
        refused = approve(**body)
        assert refused.status_code == 400 and why in refused.json()["detail"], (body, refused.json())
    done = approve(heading="branch", expense_type="Others").json()
    assert (done["status"], done["heading"], done["expense_type"]) == ("approved", "branch", "Others")
    with SessionLocal() as db:
        line = db.get(EeeTaxiKhataEntry, db.get(EeeTaxiBranchExpense, old_id).khata_id)
        assert (line.category, line.amount, line.remarks) == ("Others", 400, "Branch Expense by amit@expense.test.com")


def test_others_is_under_both_categories_and_each_keeps_its_own_expenses(client):
    """The user, 28 Dec 2026: "better use category sub category, both sub category will have others"."""
    admin, branch = _boss(client), _branch(client)
    rows = {heading: _send(client, branch, {"heading": heading, "expense_type": "Others"}).json() for heading in ("operational", "branch")}
    assert {heading: (row["heading"], row["expense_type"]) for heading, row in rows.items()} == {key: (key, "Others") for key in rows}
    unsaid = _send(client, branch, {"expense_type": "Others"})
    assert unsaid.status_code == 400 and "Choose the category" in unsaid.json()["detail"]
    assert _send(client, branch, {"expense_type": "Puncture"}).json()["heading"] == "operational"        # a page open since before sends no category
    heads = {h["heading"]: h for h in client.get(MASTER, headers=admin).json()["heads"] if h["name"] == "Others"}
    assert [heads[key]["used"] for key in ("operational", "branch")] == [1, 1]
    try:      # renaming one leaves the other, and its expense, as they were
        assert client.put(f"{MASTER}/{heads['branch']['id']}", json={"heading": "branch", "name": "Sundry"}, headers=admin).status_code == 200
        with SessionLocal() as db:
            assert [db.get(EeeTaxiBranchExpense, rows[key]["id"]).expense_type for key in ("operational", "branch")] == ["Others", "Sundry"]
        clash = client.put(f"{MASTER}/{heads['branch']['id']}", json={"heading": "operational", "name": "Others"}, headers=admin)
        assert clash.status_code == 400 and "under Operational Expense" in clash.json()["detail"]
    finally:
        client.put(f"{MASTER}/{heads['branch']['id']}", json={"heading": "branch", "name": "Others"}, headers=admin)


def test_an_approved_expense_stays_on_the_page_it_was_approved_on():
    """The page opens on All: "as i approve the entries goes in approved screen and my main screen for expense gets emptied"."""
    script = Path("app/static/eee_expenses.js").read_text(encoding="utf-8")
    assert '_bx = { page: null, chip: "all"' in script and 'BX_CHIPS = { all: "All"' in script


def test_a_name_put_on_the_master_takes_in_the_expenses_already_under_it(client):
    """The user, 28 Dec 2026: "expense name parking into toll and parking", the name one waiting expense had from the old list."""
    admin = _boss(client)
    _open_khata(client, admin)
    with SessionLocal() as db:
        for number, name in enumerate(("toll & parking", "Courier", "Others")):
            db.add(EeeTaxiBranchExpense(id=f"old-{number}", expense_date=ist_today(), branch="Vasant Kunj", expense_type=name, amount=400,
                                        entered_by="amit@expense.test.com", proof_name="b.png", proof_type="image/png", proof_data=_photo()))
        db.commit()
    parking = next(h for h in client.get(MASTER, headers=admin).json()["heads"] if h["name"] == "Parking")
    try:
        assert client.put(f"{MASTER}/{parking['id']}", json={"heading": "operational", "name": "Toll & Parking"}, headers=admin).status_code == 200
        assert client.post(MASTER, json={"heading": "branch", "name": "Courier"}, headers=admin).status_code in (200, 201)
        with SessionLocal() as db:
            assert [(row.expense_type, row.heading) for row in (db.get(EeeTaxiBranchExpense, f"old-{n}") for n in range(3))] == [
                ("Toll & Parking", "operational"), ("Courier", "branch"), ("Others", "")]
        assert client.post(f"{API}/old-0/approve", headers=_accounts(client)).status_code == 200
    finally:
        client.put(f"{MASTER}/{parking['id']}", json={"heading": "operational", "name": "Parking"}, headers=admin)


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
