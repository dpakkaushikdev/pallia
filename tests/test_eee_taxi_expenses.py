"""Branch expenses, cleared by the accounts side (the user, 18 Dec 2026)."""
import io
import json
from datetime import date

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.database import SessionLocal
from app.main import app
from app.models import EeeTaxiBranchExpense, EeeTaxiExpenseTypes, EeeTaxiKhataEntry, EeeTaxiNotification, User, UserRole
from app.services import eee_taxi_expenses as expenses
from app.services.auth import get_password_hash
from app.services.eee_rights import to_permissions
from app.services.eee_taxi_mis_query import ist_today

API = "/api/eee-taxi/expenses"
NOTES = "/api/eee-taxi/notifications"


def _photo() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (60, 40), "green").save(out, format="PNG")
    return out.getvalue()


@pytest.fixture()
def client():
    with TestClient(app) as c:
        with SessionLocal() as db:
            for model in (EeeTaxiBranchExpense, EeeTaxiExpenseTypes, EeeTaxiNotification):
                db.query(model).delete()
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


def _accounts(client):    # the accounts side: Edit on the Khata book clears them
    return _user(client, "nitin@expense.test.com", {"accounts.expenses": "s", "accounts.khata": "sae"})


def _send(client, headers, data=None, method="post", url=API, bill=False):
    body = {"expense_date": ist_today().isoformat(), "branch": "Vasant Kunj", "expense_type": "Staff Welfare", "amount": 1140,
            "bill_date": ist_today().isoformat(), "bill_type": "NON-GST", "remarks": "Tea and snacks", **(data or {})}
    files = {"bill": ("bill.png", _photo(), "image/png")} if bill else None
    return getattr(client, method)(url, data={"data": json.dumps(body)}, files=files, headers=headers)


def _open_khata(client, admin):
    assert client.put("/api/eee-taxi/khata/opening", json={"on": "2026-12-01", "amount": 50000}, headers=admin).status_code == 200


def test_an_expense_waits_for_the_accounts_side_who_are_told_at_once(client):
    branch, accounts = _branch(client), _accounts(client)
    made = _send(client, branch, bill=True)
    assert made.status_code == 201, made.text
    row = made.json()
    assert (row["status"], row["amount"], row["has_bill"]) == ("pending", 1140, True) and row["told"] >= 1   # every user with Edit on the khata, admins of other test files included
    # the accounts side has a note, the branch user has none yet
    theirs = client.get(NOTES, headers=accounts).json()
    assert theirs["unseen"] == 1 and theirs["notes"][0]["title"] == "Expense to clear: Rs 1,140 Staff Welfare"
    assert client.get(NOTES, headers=branch).json()["unseen"] == 0
    assert client.post(f"{NOTES}/seen", headers=accounts).json()["seen"] == 1
    # the page: the pending card, the lists the form needs
    page = client.get(API, headers=branch).json()
    assert page["cards"]["pending"] == 1 and page["cards"]["pending_amount"] == 1140 and page["khata_open"] is False
    assert "Staff Welfare" in page["lookups"]["types"] and page["lookups"]["branches"][-1] == "Maintenance"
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
    assert book["balance"] == 50000 - 1140
    mine = client.get(NOTES, headers=branch).json()
    assert mine["unseen"] == 1 and mine["notes"][0]["title"].startswith("Expense cleared")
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


def test_the_expense_types_are_a_list_an_admin_keeps(client):
    admin = _user(client, "admin@expense.test.com", None, role=UserRole.ADMIN)
    branch = _branch(client)
    assert client.get(f"{API}/types", headers=branch).json()["names"][0] == "Toll & Parking"
    assert client.put(f"{API}/types", json={"names": ["Fuel", " fuel ", "", "Toll & Parking"]}, headers=branch).status_code == 403
    saved = client.put(f"{API}/types", json={"names": ["Fuel", " fuel ", "", "Toll & Parking"]}, headers=admin)
    assert saved.status_code == 200 and saved.json()["names"] == ["Fuel", "Toll & Parking"]
    refused = _send(client, branch, {"expense_type": "Staff Welfare"})
    assert refused.status_code == 400 and "from the list" in refused.json()["detail"]
    assert _send(client, branch, {"expense_type": "Fuel"}).status_code == 201
    assert client.put(f"{API}/types", json={"names": [""]}, headers=admin).status_code == 400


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
    assert (loaded["status"], loaded["appsheet_bill"], loaded["amount"], loaded["khata_id"]) == ("approved", True, 1200, None)
    assert client.get(f"{API}/{loaded['id']}/bill", headers=branch).status_code == 404
