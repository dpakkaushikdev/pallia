"""EEE-Taxi -> Operations -> Driver Debit Credit: penalties, advances and credits against a driver."""
import io
import json
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from tests.conftest import clear_drivers, seed_drivers
from app.database import SessionLocal
from app.main import app
from app.models import EeeTaxiDebitCreditType, EeeTaxiDriverEntry, User, UserRole
from app.services.auth import get_password_hash
from app.services.eee_taxi_driver_entries import DEFAULT_TYPES, TO_RECOVER, entries_by_driver, import_rows, now_ist
from app.services.eee_taxi_drivers import DriverRow

API = "/api/eee-taxi/driver-entries"
DRIVERS = [DriverRow(driver_id="d1", name="TEST DRIVER", truein_id="EEED/VK/9001", mobile="9000000001", status="Active",
                     email="driver1@test.com"),
           DriverRow(driver_id="d2", name="NO MAIL", truein_id="EEED/VK/9002", mobile="9000000002", status="Active")]
TODAY = now_ist().date()
NO_UNIFORM, MAINTENANCE, SALARY_ADVANCE, ARREAR, OPERATION_ADVANCE = "1010", "1020", "1019", "1023", "1024"
HALF_DAY = "1022"   # a Not Fixed debit of Driver Debit Credit; Maintenance (1020) is entered on its own page


def _photo() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (60, 40), "red").save(out, format="PNG")
    return out.getvalue()


def _data(**more) -> dict:
    return {"entry_date": TODAY.isoformat(), "branch": "Vasant Kunj", "driver_id": "EEED/VK/9001", "reason_code": NO_UNIFORM,
            "amount": 0, "remarks": "Cab no 7247", **more}


def _send(client, headers, data, method="post", url=API, photo=True):
    files = {"evidence": ("proof.png", _photo(), "image/png")} if photo else None
    return getattr(client, method)(url, data={"data": json.dumps(data)}, files=files, headers=headers)


@pytest.fixture()
def client():
    with TestClient(app) as c:
        with SessionLocal() as db:
            db.query(EeeTaxiDriverEntry).delete()
            db.query(EeeTaxiDebitCreditType).delete()
            clear_drivers(db)
            seed_drivers(db, [driver.model_dump() for driver in DRIVERS])
            db.commit()
        yield c


def _headers(client, email="ops-user@test.com", role=UserRole.USER):
    with SessionLocal() as db:
        db.query(User).filter(User.email == email).delete()
        db.add(User(email=email, hashed_password=get_password_hash("Password123"), role=role, is_active=True,
                    permissions=["eee_taxi"]))
        db.commit()
    token = client.post("/api/auth/login", json={"email": email, "password": "Password123"}).json()["access_token"]
    return {"Authorization": "Bearer " + token}


def test_the_form_is_given_the_drivers_and_the_debit_credit_master(client):
    body = client.get(API, headers=_headers(client)).json()

    assert body["rows"] == [] and body["lookups"]["branches"] == ["Vasant Kunj", "Carterpuri"]
    assert [driver["id"] for driver in body["lookups"]["drivers"]] == ["EEED/VK/9002", "EEED/VK/9001"]   # by name
    assert len(body["lookups"]["types"]) == len(DEFAULT_TYPES)
    assert body["lookups"]["types"][10] == {"code": NO_UNIFORM, "amount_type": "Debit", "sub_type": "Fixed", "name": "No Uniform",
                                            "amount": 200, "active": True, "affects_quality": False, "maintenance": False, "section": ""}
    # Debits of 200 and the salary advance do not cost the quality incentive; the other debits do; no credit does.
    costly = {line["name"] for line in body["lookups"]["types"] if line["affects_quality"]}
    assert {"Duty Declined", "Drinking", "Vehicle Cleanliness", "Maintenance"} <= costly
    assert not costly & {"No Uniform", "Late Reporting", "Salary Advance", "Operation Advance", "Arrear", "Challan"}


def test_the_list_is_the_dates_asked_for_with_what_still_stands_outside_them(client):
    """The user, 23 Dec 2026: the list loaded whole was 826 KB an open and grows. The page asks for the dates in its
    From and To boxes; what is still open or Recoverable outside them comes apart, as ``open_rows``, for the figures
    that are a position (Outstanding by driver, Cash pending now, Recoverable) and never for the list."""
    headers = _headers(client)
    within = _send(client, headers, _data(remarks="this week")).json()
    long_ago = (TODAY - timedelta(days=40)).isoformat()
    open_outside = _send(client, headers, _data(entry_date=long_ago, remarks="open, outside")).json()
    settled_outside = _send(client, headers, _data(entry_date=long_ago, remarks="settled, outside")).json()
    recover_outside = _send(client, headers, _data(entry_date=long_ago, remarks="recoverable, outside")).json()
    with SessionLocal() as db:
        db.get(EeeTaxiDriverEntry, settled_outside["id"]).settled_in = "sub-1"
        db.get(EeeTaxiDriverEntry, recover_outside["id"]).settled_as = TO_RECOVER
        db.commit()

    body = client.get(API, params={"date_from": (TODAY - timedelta(days=7)).isoformat(), "date_to": TODAY.isoformat()}, headers=headers).json()

    assert [row["id"] for row in body["rows"]] == [within["id"]]
    assert {row["id"] for row in body["open_rows"]} == {open_outside["id"], recover_outside["id"]}
    assert {row["status"] for row in body["open_rows"]} == {"open", "recoverable"}
    everything = client.get(API, headers=headers).json()   # no dates: everything in the list, nothing apart
    assert len(everything["rows"]) == 4 and everything["open_rows"] == []
    assert client.get(API, params={"date_from": TODAY.isoformat(), "date_to": long_ago}, headers=headers).status_code == 400


def test_a_fixed_debit_takes_the_masters_amount_and_keeps_its_evidence(client):
    headers = _headers(client)

    made = _send(client, headers, _data(amount=999))
    row = made.json()
    proof = client.get(f"{API}/{row['id']}/evidence", headers=headers)

    assert made.status_code == 201
    assert (row["amount_type"], row["sub_type"], row["reason"], row["amount"]) == ("Debit", "Fixed", "No Uniform", 200)
    assert (row["driver_name"], row["driver_id"], row["branch"], row["issues"]) == ("TEST DRIVER", "EEED/VK/9001", "Vasant Kunj", [])
    assert row["entry_at"].startswith(TODAY.isoformat()) and row["entered_by"] == "ops-user@test.com"
    assert row["evidence"] == {"name": "proof.png"} and proof.status_code == 200 and proof.content[:4] in (b"\x89PNG", b"\xff\xd8\xff\xe0")
    assert client.get(API, headers=headers).json()["rows"][0]["id"] == row["id"]


def test_an_entry_needs_evidence_a_driver_from_the_master_and_a_line_of_the_master(client):
    headers = _headers(client)

    no_proof = _send(client, headers, _data(), photo=False)
    not_a_file = client.post(API, data={"data": json.dumps(_data())}, files={"evidence": ("x.png", b"not a photo")}, headers=headers)
    stranger = _send(client, headers, _data(driver_id="EEED/VK/0000"))
    no_line = _send(client, headers, _data(reason_code="9999"))
    no_amount = _send(client, headers, _data(reason_code=HALF_DAY, amount=0))
    tomorrow = _send(client, headers, _data(entry_date=(TODAY + timedelta(days=1)).isoformat()))
    branch = _send(client, headers, _data(branch="Noida"))

    assert (no_proof.status_code, "evidence" in no_proof.json()["detail"]) == (400, True)
    assert not_a_file.status_code == 400
    assert (stranger.status_code, "driver master" in stranger.json()["detail"]) == (400, True)
    assert (no_line.status_code, "debit credit master" in no_line.json()["detail"]) == (400, True)
    assert (no_amount.status_code, "amount" in no_amount.json()["detail"]) == (400, True)
    assert (tomorrow.status_code, "future" in tomorrow.json()["detail"]) == (400, True)
    assert (branch.status_code, "branch" in branch.json()["detail"]) == (400, True)
    assert client.get(API, headers=headers).json()["rows"] == []


def test_a_not_fixed_line_takes_the_typed_amount_and_an_advance_its_date(client):
    headers = _headers(client)
    with SessionLocal() as db:      # HR gives the salary advance (31 Dec 2026): an account that sees the Salary page
        hr = db.query(User).filter(User.email == "ops-hr@test.com").first() or User(email="ops-hr@test.com")
        hr.hashed_password, hr.role, hr.is_active, hr.permissions = get_password_hash("Password123"), UserRole.USER, True, ["eee_taxi", "eee_hr"]
        db.add(hr)
        db.commit()
    token = client.post("/api/auth/login", json={"email": "ops-hr@test.com", "password": "Password123"}).json()["access_token"]

    advance = _send(client, {"Authorization": "Bearer " + token}, _data(reason_code=SALARY_ADVANCE, amount=2500, advance_date="2026-12-01")).json()
    arrear = _send(client, headers, _data(reason_code=ARREAR, amount=2000, advance_date="2026-12-01")).json()
    # The advance a dispatcher gives (airport parking and the like) is its own line; HR gives the salary advance.
    parking = _send(client, headers, _data(reason_code=OPERATION_ADVANCE, amount=270, advance_date="2026-12-02")).json()

    assert (advance["reason"], advance["amount"], advance["advance_date"]) == ("Salary Advance", 2500, "2026-12-01")
    assert (parking["reason"], parking["amount_type"], parking["amount"], parking["advance_date"]) == ("Operation Advance", "Debit", 270, "2026-12-02")
    assert (arrear["amount_type"], arrear["amount"], arrear["advance_date"]) == ("Credit", 2000, "")


def test_changing_an_entry_keeps_its_evidence_and_only_an_admin_removes_it(client):
    headers, admin = _headers(client), _headers(client, "ops-admin@test.com", UserRole.ADMIN)
    made = _send(client, headers, _data()).json()
    url = f"{API}/{made['id']}"

    changed = _send(client, headers, _data(reason_code=HALF_DAY, amount=1500, driver_id="EEED/VK/9002", remarks="Red light"),
                    method="put", url=url, photo=False)
    fixed_changed = _send(client, headers, _data(reason_code=HALF_DAY, amount=1500, driver_id="EEED/VK/9002"), method="put", url=url, photo=False)
    refused = client.delete(url, headers=headers)
    removed = client.delete(url, headers=admin)

    row = changed.json()
    assert changed.status_code == 200 and fixed_changed.status_code == 200
    assert (row["reason"], row["amount"], row["driver_name"], row["remarks"], row["evidence"]) == ("Half Day Deduction", 1500, "NO MAIL", "Red light", {"name": "proof.png"})
    assert (refused.status_code, removed.status_code) == (403, 204)
    assert client.get(API, headers=headers).json()["rows"] == []


def test_a_minus_amount_is_not_taken_and_an_admin_removes_a_wrong_entry_instead(client):
    headers, admin = _headers(client), _headers(client, "ops-admin@test.com", UserRole.ADMIN)
    with SessionLocal() as db:   # as AppSheet had them: a minus debit undoing a penalty
        db.add(EeeTaxiDriverEntry(id="minus-entry", entry_at=datetime.combine(TODAY, datetime.min.time()), branch="Vasant Kunj",
                                  driver_id="EEED/VK/9001", driver_name="TEST DRIVER", amount_type="Debit", sub_type="Fixed",
                                  reason_code="1008", reason="Duty Declined", amount=-1000, source="appsheet", created_by="AppSheet load"))
        db.commit()

    typed = _send(client, headers, _data(reason_code=HALF_DAY, amount=-500))
    saved_again = _send(client, headers, _data(reason_code="1008", amount=-1000), method="put", url=f"{API}/minus-entry", photo=False)
    removed = client.delete(f"{API}/minus-entry", headers=admin)

    assert typed.status_code == 400 and saved_again.status_code == 400
    assert saved_again.json()["detail"] == "A minus amount is not taken. To undo a wrong entry, an admin deletes it."
    assert removed.status_code == 204


def test_only_an_admin_changes_the_debit_credit_master_and_a_line_switched_off_is_not_offered(client):
    headers, admin = _headers(client), _headers(client, "ops-admin@test.com", UserRole.ADMIN)
    line = {"amount_type": "Debit", "sub_type": "Fixed", "name": "Mobile On Duty", "amount": 300, "active": True}

    refused = client.post(f"{API}/types", json=line, headers=headers)
    added = client.post(f"{API}/types", json=line, headers=admin)
    twice = client.post(f"{API}/types", json=line, headers=admin)
    no_amount = client.post(f"{API}/types", json={**line, "name": "Other Fixed", "amount": None}, headers=admin)
    code = added.json()["saved"]["code"]
    used = _send(client, headers, _data(reason_code=code)).json()
    off = client.put(f"{API}/types/{code}", json={**line, "amount": 500, "active": False}, headers=admin)
    after = _send(client, headers, _data(reason_code=code))
    kept = _send(client, headers, _data(reason_code=code, amount=300, remarks="Still the old amount"), method="put",
                 url=f"{API}/{used['id']}", photo=False)

    assert (refused.status_code, added.status_code, twice.status_code, no_amount.status_code) == (403, 201, 400, 400)
    assert code == "1030" and (used["reason"], used["amount"]) == ("Mobile On Duty", 300)     # 1029 is the Maintenance Advance
    assert off.status_code == 200 and after.status_code == 400
    assert kept.status_code == 200 and (kept.json()["amount"], kept.json()["remarks"]) == (300, "Still the old amount")


def test_appsheet_rows_are_added_once_and_a_row_changed_here_is_left_alone(client):
    headers = _headers(client)
    values = {"source_id": "7b3a0b32", "entry_at": datetime(2026, 12, 7, 10, 12, 8), "branch": "Vasant Kunj",
              "driver_id": "EEED/VK/9001", "driver_code": "d1", "driver_name": "TEST DRIVER", "amount_type": "Debit",
              "sub_type": "Fixed", "reason_code": "1014", "reason": "Chewing tobocco & Smoking", "amount": 150,
              "advance_date": None, "remarks": "Cab no -7247", "entered_by_name": "Munesh Singh",
              "source_evidence": "Driver Debit_Images/7b3a0b32.Evidence.044303.jpg"}
    gone = {**values, "source_id": "old00001", "driver_id": None, "driver_code": "x9", "driver_name": "LEFT LONG AGO",
            "reason_code": "1025", "reason": "Bench", "amount": 500}
    with SessionLocal() as db:
        first = import_rows(db, [values, gone], "AppSheet load")
        db.commit()
        second = import_rows(db, [{**values, "remarks": "Cab no 7247"}, gone], "AppSheet load")
        db.commit()
    rows = {row["reason"]: row for row in client.get(API, headers=headers).json()["rows"]}
    old = rows["Chewing tobocco & Smoking"]
    edited = _send(client, headers, _data(reason_code="1014", amount=150, remarks="Checked"), method="put",
                   url=f"{API}/{old['id']}", photo=False)
    with SessionLocal() as db:
        third = import_rows(db, [{**values, "remarks": "From the sheet again"}], "AppSheet load")
        db.commit()

    assert first == {"added": 2, "updated": 0, "same": 0, "left_alone": 0}
    assert second == {"added": 0, "updated": 1, "same": 1, "left_alone": 0}
    assert (old["amount"], old["remarks"], old["entered_by"], old["evidence"], old["in_appsheet"]) == (150, "Cab no 7247", "Munesh Singh", None, True)
    assert rows["Bench"]["issues"] == ["Driver not in the driver master"] and rows["Bench"]["driver_name"] == "LEFT LONG AGO"
    assert edited.status_code == 200 and (edited.json()["amount"], edited.json()["remarks"]) == (150, "Checked")
    assert third == {"added": 0, "updated": 0, "same": 0, "left_alone": 1}
    assert date.fromisoformat(old["entry_at"][:10]) == date(2026, 12, 7)


def test_an_entry_of_a_driver_who_has_left_is_marked_recoverable_and_stays_off_the_salary(client):
    headers = _headers(client)
    left = {"source_id": "adv|2611|EEED/TP/0140|nodate", "entry_at": datetime(2026, 11, 1), "branch": "Vasant Kunj",
            "driver_id": "EEED/VK/9002", "driver_name": "NO MAIL", "amount_type": "Debit", "sub_type": "Not Fixed",
            "reason_code": SALARY_ADVANCE, "reason": "Salary Advance", "amount": 3500, "remarks": "Left in October",
            "settled_as": TO_RECOVER}
    paid = {**left, "source_id": "adv|2611|EEED/VK/9001|261125", "driver_id": "EEED/VK/9001", "driver_name": "TEST DRIVER", "amount": 4000}
    del paid["settled_as"]

    with SessionLocal() as db:
        client.get(API, headers=headers)   # the master is seeded on the first read
        report = import_rows(db, [left, paid], "HR advance sheet", source="hr-sheet")
        db.commit()
        on_salary = entries_by_driver(db, "2026-11")
    rows = {row["driver_name"]: row for row in client.get(API, headers=headers).json()["rows"]}

    assert report["added"] == 2
    assert (rows["NO MAIL"]["status"], rows["NO MAIL"]["source"]) == ("recoverable", "hr-sheet")
    assert rows["TEST DRIVER"]["status"] == "open"
    # Only the driver with pay has it on the November salary sheet; the other is to be recovered from him.
    assert [(key, [entry["amount"] for entry in entries]) for key, entries in on_salary.items()] == [("EEEDVK9001", [4000])]
    # A Recoverable (or Debited) entry is locked for a user, even one with the Delete tick, and an admin may still
    # remove it (the user, 16 Dec 2026). The plain old tick has no Delete on this page at all: refused before that.
    assert client.delete(f"{API}/{rows['NO MAIL']['id']}", headers=headers).status_code == 403
    with SessionLocal() as db:
        db.query(User).filter(User.email == "ops-deleter@test.com").delete()
        db.add(User(email="ops-deleter@test.com", hashed_password=get_password_hash("Password123"), role=UserRole.USER, is_active=True,
                    permissions=["eee_taxi", "r:ops.debit_credit=saed"]))
        db.commit()
    deleter = {"Authorization": "Bearer " + client.post("/api/auth/login", json={"email": "ops-deleter@test.com", "password": "Password123"}).json()["access_token"]}
    refused = client.delete(f"{API}/{rows['NO MAIL']['id']}", headers=deleter)
    assert refused.status_code == 400 and "An admin can" in refused.json()["detail"]
    # An admin corrects such an entry where it stands: moved to another month, that month's salary would take it again.
    boss = _headers(client, "ops-admin@test.com", UserRole.ADMIN)
    fixed = dict(branch="Vasant Kunj", driver_id="EEED/VK/9002", reason_code=SALARY_ADVANCE, amount=3500, advance_date="2026-11-01")
    moved = _send(client, boss, {**fixed, "entry_date": "2026-12-02", "remarks": "moved"}, method="put", url=f"{API}/{rows['NO MAIL']['id']}", photo=False)
    assert moved.status_code == 400 and "salary month cannot change" in moved.json()["detail"], moved.text
    assert client.delete(f"{API}/{rows['NO MAIL']['id']}", headers=boss).status_code == 204
    assert [row["driver_name"] for row in client.get(API, headers=headers).json()["rows"]] == ["TEST DRIVER"]


def test_a_maintenance_debit_is_entered_on_its_own_page_and_taken_in_its_debit_month(client):
    headers, maintenance = _headers(client), API + "?section=maintenance"
    accident = _data(reason_code="1006", debit_month="2027-01", remarks="Front bumper")   # First Accident, Fixed 1,500

    wrong_page = _send(client, headers, accident)                          # not from Driver Debit Credit
    not_ours = _send(client, headers, _data(debit_month="2027-01"), url=maintenance)   # No Uniform is not a maintenance debit
    old_month = _send(client, headers, {**accident, "debit_month": "2026-10"}, url=maintenance)
    saved = _send(client, headers, accident, url=maintenance)
    waiting = _send(client, headers, _data(reason_code=MAINTENANCE, amount=3000, debit_month=""), url=maintenance)

    assert (wrong_page.status_code, "Maintenance Debit" in wrong_page.json()["detail"]) == (400, True)
    assert (not_ours.status_code, "Driver Debit Credit" in not_ours.json()["detail"]) == (400, True)
    assert (old_month.status_code, "November 2026" in old_month.json()["detail"]) == (400, True)
    assert saved.status_code == 201 and waiting.status_code == 201
    first = saved.json()
    assert (first["reason"], first["amount"], first["section"], first["debit_month"], first["salary_month"]) == (
        "First Accident", 1500, "maintenance", "2027-01", "2027-01")
    assert (waiting.json()["debit_month"], waiting.json()["salary_month"], waiting.json()["status"]) == ("", "", "open")
    # Each page lists its own entries, and offers the whole master with each line marked.
    here = client.get(maintenance, headers=headers).json()
    assert len(here["rows"]) == 2 and client.get(API, headers=headers).json()["rows"] == []
    marked = {line["name"] for line in here["lookups"]["types"] if line["maintenance"]}
    assert marked == {"First Accident", "Second Accident", "Third Accident", "Accident/Incident", "Maintenance"}
    # It comes off the salary of its debit month, not of the month it is dated in; with no debit month, off none.
    with SessionLocal() as db:
        in_january, this_month = entries_by_driver(db, "2027-01"), entries_by_driver(db, TODAY.strftime("%Y-%m"))
    assert [entry["amount"] for entry in in_january["EEEDVK9001"]] == [1500] and this_month == {}
    # The debit month can be set later, and the entry does not move to the other page.
    moved = _send(client, headers, {**accident, "reason_code": MAINTENANCE, "amount": 3000, "debit_month": "2027-02"}, "put",
                  f"{API}/{waiting.json()['id']}?section=maintenance", photo=False)
    other_page = _send(client, headers, _data(), "put", f"{API}/{first['id']}", photo=False)
    assert (moved.status_code, moved.json()["debit_month"]) == (200, "2027-02")
    assert (other_page.status_code, "Maintenance Debit" in other_page.json()["detail"]) == (400, True)


def test_a_uniform_and_kit_debit_has_its_own_page_under_operations(client):
    headers, uniform = _headers(client), API + "?section=uniform"
    kit = _data(reason_code="1025", amount=2500, debit_month="2027-01", remarks="2 shirts, 2 pants, medical box 900")

    wrong_page = _send(client, headers, kit)
    on_maintenance = _send(client, headers, kit, url=API + "?section=maintenance")
    unknown = _send(client, headers, kit, url=API + "?section=cash")
    saved = _send(client, headers, kit, url=uniform)

    assert [found.status_code for found in (wrong_page, on_maintenance, unknown, saved)] == [400, 400, 400, 201]
    assert "Uniform & Kit" in wrong_page.json()["detail"] and "Uniform & Kit" in on_maintenance.json()["detail"]
    row = saved.json()
    assert (row["reason"], row["amount"], row["section"], row["debit_month"]) == ("Uniform & Kit", 2500, "uniform", "2027-01")
    here = client.get(uniform, headers=headers).json()
    assert len(here["rows"]) == 1 and client.get(API, headers=headers).json()["rows"] == []
    assert client.get(API + "?section=maintenance", headers=headers).json()["rows"] == []
    line = next(found for found in here["lookups"]["types"] if found["code"] == "1025")
    assert (line["section"], line["affects_quality"]) == ("uniform", False)   # a charge for the kit, not a penalty
    with SessionLocal() as db:
        month = entries_by_driver(db, "2027-01")
    assert [(entry["amount"], entry["kind"]) for entry in month["EEEDVK9001"]] == [(2500, "uniform")]


def test_cash_pending_has_a_line_a_platform_and_each_is_its_own_kind_on_the_salary(client):
    headers, cash = _headers(client), API + "?section=cash"
    lines = {line["name"]: line for line in client.get(cash, headers=headers).json()["lookups"]["types"] if line["section"] == "cash"}
    assert set(lines) == {"MMT Cash Pending", "Uber Cash Pending", "Rapido Cash Pending"} and not any(line["affects_quality"] for line in lines.values())

    for name, amount in (("MMT Cash Pending", 900), ("Uber Cash Pending", 1200), ("Rapido Cash Pending", 300)):
        saved = _send(client, headers, _data(reason_code=lines[name]["code"], amount=amount, debit_month="2027-01"), url=cash)
        assert (saved.status_code, saved.json()["section"]) == (201, "cash")
    refused = _send(client, headers, _data(reason_code=lines["MMT Cash Pending"]["code"], amount=900))
    back = _send(client, headers, _data(reason_code=lines["Uber Cash Pending"]["code"], amount=-400, debit_month="2027-01"), url=cash).json()
    assert (back["amount_type"], back["amount"]) == ("Credit", 400)   # a minus amount on Cash Pending is cash owed to the driver

    assert (refused.status_code, "Cash Pending" in refused.json()["detail"]) == (400, True)
    with SessionLocal() as db:
        month = entries_by_driver(db, "2027-01")
    assert sorted((entry["kind"], entry["amount"] if entry["amount_type"] == "Debit" else -entry["amount"]) for entry in month["EEEDVK9001"]) == [("cash_mmt", 900), ("cash_rapido", 300), ("cash_uber", -400), ("cash_uber", 1200)]



# ---- small pictures for the list (9 Dec 2026): made once when the photo is saved, kept by the phone ----

def _big_photo() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (1600, 1200), "navy").save(out, format="JPEG")
    return out.getvalue()


def test_an_entry_gives_a_small_picture_of_its_photo_for_the_list(client):
    headers = _headers(client)
    made = client.post(API, data={"data": json.dumps(_data())}, files={"evidence": ("proof.jpg", _big_photo(), "image/jpeg")},
                       headers=headers).json()

    small = client.get(f"{API}/{made['id']}/thumb", headers=headers)

    assert made["thumb"]   # the list says a small picture is there, and under which version
    assert small.status_code == 200 and small.headers["content-type"] == "image/jpeg"
    with Image.open(io.BytesIO(small.content)) as picture:
        assert max(picture.size) == 160
    assert len(small.content) < 6000
    # The phone keeps it: the address changes when the photo does, so it never asks twice.
    assert small.headers["cache-control"] == "private, max-age=31536000, immutable"


def test_an_entry_with_a_pdf_or_no_photo_has_no_small_picture(client):
    headers = _headers(client)
    pdf = io.BytesIO()
    Image.new("RGB", (60, 40), "white").save(pdf, format="PDF")
    made = client.post(API, data={"data": json.dumps(_data())}, files={"evidence": ("bill.pdf", pdf.getvalue(), "application/pdf")},
                       headers=headers)
    assert made.status_code == 201, made.text
    assert made.json()["thumb"] == ""
    assert client.get(f"{API}/{made.json()['id']}/thumb", headers=headers).status_code == 404


def test_a_new_photo_changes_the_small_pictures_address(client):
    headers = _headers(client)
    made = _send(client, headers, _data()).json()
    changed = client.put(f"{API}/{made['id']}", data={"data": json.dumps(_data(amount=made["amount"]))},
                         files={"evidence": ("other.jpg", _big_photo(), "image/jpeg")}, headers=headers).json()
    assert changed["thumb"] and changed["thumb"] != made["thumb"]


def test_the_excel_is_the_entries_shown_in_the_order_shown_and_only_of_the_page_asking(client):
    """The user, 24 Dec 2026: "download the Drivers Debit Report filter based". The page posts the ids its filters
    let through, in its order; the sheet has those and nothing else, and another page's entry is left out."""
    from openpyxl import load_workbook

    headers = _headers(client)
    first = _send(client, headers, _data()).json()["id"]
    second = _send(client, headers, _data(driver_id="EEED/VK/9002", reason_code=HALF_DAY, amount=250, remarks="Half day")).json()["id"]
    third = _send(client, headers, _data(reason_code=ARREAR, amount=2000)).json()["id"]
    other = _send(client, headers, _data(reason_code=MAINTENANCE, amount=900, debit_month=TODAY.strftime("%Y-%m")), url=f"{API}?section=maintenance").json()["id"]

    resp = client.post(f"{API}/export", headers=headers, json={"ids": [third, first, other, "no-such-id"], "period": "1 Dec 2026 to 24 Dec 2026",
                                                                 "filters": 'Search "cab"'})

    assert resp.status_code == 200 and resp.headers["content-disposition"].startswith('attachment; filename="Driver_Debit_Credit_')
    book = load_workbook(io.BytesIO(resp.content))
    sheet = book["Driver Debit Credit"]
    heads = [cell.value for cell in sheet[1]]
    assert heads[:9] == ["Date", "Time", "Driver", "Driver ID", "Branch", "Type", "Sub type", "For", "Amount"]
    rows = [[cell.value for cell in row] for row in sheet.iter_rows(min_row=2, max_row=3)]
    assert [r[7] for r in rows] == ["Arrear", "No Uniform"]            # the order posted, the maintenance debit left out
    assert [r[5] for r in rows] == ["Credit", "Debit"] and rows[0][8] == 2000 and rows[0][12] == "Not credited"
    assert sheet["A5"].value == "Total of 2 entries" and sheet["I5"].value == "=SUM(I2:I3)"
    assert sheet["A6"].value == "Debits" and sheet["A7"].value == "Credits" and sheet["I7"].value == 2000
    about = {row[0]: row[1] for row in book["About"].iter_rows(values_only=True)}
    assert about["Period"] == "1 Dec 2026 to 24 Dec 2026" and about["Filters"] == 'Search "cab"' and about["Entries"] == "2"
    assert second   # entered and not asked for: not in the sheet
    assert sheet.max_row == 7

    # See on the page is enough; See on another page alone is not.
    see_only = _headers(client, "dc-see@test.com")
    with SessionLocal() as db:
        db.query(User).filter(User.email == "dc-see@test.com").update({"permissions": ["eee_taxi", "r:ops.debit_credit=s"]})
        db.query(User).filter(User.email == "ops-user@test.com").update({"permissions": ["eee_taxi", "r:maint.debit=s"]})
        db.commit()
    assert client.post(f"{API}/export", headers=see_only, json={"ids": [first]}).status_code == 200
    assert client.post(f"{API}/export", headers=headers, json={"ids": [first]}).status_code == 403
    assert client.post(f"{API}/export?section=maintenance", headers=headers, json={"ids": [other]}).status_code == 200
