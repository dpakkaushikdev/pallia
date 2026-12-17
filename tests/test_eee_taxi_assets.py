"""EEE-Taxi -> Operations -> Uniform & Kit: the driver asset inventory (items, opening count, bills, issues)."""
import io
import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.database import SessionLocal
from app.main import app
from app.models import EeeTaxiAssetDoc, EeeTaxiAssetItem, EeeTaxiAssetLine, EeeTaxiDriverMaster, User, UserRole
from app.services.auth import get_password_hash
from app.services.eee_taxi_assets import import_history
from app.services.eee_taxi_driver_entries import now_ist
from app.services.eee_taxi_drivers import DriverRow

API = "/api/eee-taxi/assets"
DRIVERS = [DriverRow(driver_id="d1", name="TEST DRIVER", truein_id="EEED/VK/9001", status="Active"),
           DriverRow(driver_id="d2", name="LEFT DRIVER", truein_id="EEED/VK/9002", status="Deactive")]
TODAY = now_ist().date()
EARLIER = (TODAY - timedelta(days=5)).isoformat()


def _photo() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (60, 40), "red").save(out, format="PNG")
    return out.getvalue()


@pytest.fixture()
def client():
    with TestClient(app) as c:
        with SessionLocal() as db:
            db.query(EeeTaxiAssetLine).delete()
            db.query(EeeTaxiAssetDoc).delete()
            db.query(EeeTaxiAssetItem).delete()
            db.query(EeeTaxiDriverMaster).delete()
            db.add(EeeTaxiDriverMaster(id=1, rows=[driver.model_dump() for driver in DRIVERS]))
            db.commit()
        yield c


def _headers(client, email="asset-user@test.com", role=UserRole.USER):
    with SessionLocal() as db:
        db.query(User).filter(User.email == email).delete()
        db.add(User(email=email, hashed_password=get_password_hash("Password123"), role=role, is_active=True, permissions=["eee_taxi"]))
        db.commit()
    token = client.post("/api/auth/login", json={"email": email, "password": "Password123"}).json()["access_token"]
    return {"Authorization": "Bearer " + token}


def _admin(client):
    return _headers(client, "asset-admin@test.com", UserRole.ADMIN)


def _item(body, name):
    return next(item for item in body["items"] if item["name"] == name)


def _open(client, admin, shirts=10, value=3000, day=EARLIER):
    shirt = _item(client.get(API, headers=admin).json(), "Shirt")["id"]
    made = client.put(f"{API}/opening", json={"doc_date": day, "lines": [{"item_id": shirt, "quantity": shirts, "amount": value}]}, headers=admin)
    assert made.status_code == 200, made.text
    return shirt


def _bill(client, headers, lines, day=None, photo=True):
    data = {"doc_date": day or TODAY.isoformat(), "bill_no": "131", "vendor": "IND CRAFT", "remarks": "", "lines": lines}
    files = {"bill_copy": ("bill.png", _photo(), "image/png")} if photo else None
    return client.post(f"{API}/bills", data={"data": json.dumps(data)}, files=files, headers=headers)


def _issue(client, headers, lines, driver="EEED/VK/9001", day=None):
    data = {"doc_date": day or TODAY.isoformat(), "driver_id": driver, "vehicle_no": "dl 1 ab 1234", "remarks": "", "lines": lines}
    return client.post(f"{API}/issues", data={"data": json.dumps(data)}, headers=headers)


def test_the_master_starts_with_appsheets_items(client):
    body = client.get(API, headers=_headers(client)).json()

    assert len(body["items"]) == 16 and body["opening"] is None
    assert _item(body, "Shirt")["category"] == "Uniform" and _item(body, "Torch")["category"] == "Car kit"
    assert body["lookups"]["drivers"] == [{"id": "EEED/VK/9001", "name": "TEST DRIVER", "mobile": "", "photo": None}]


def test_nothing_moves_before_the_opening_count(client):
    headers = _headers(client)
    shirt = _item(client.get(API, headers=headers).json(), "Shirt")["id"]

    bill = _bill(client, headers, [{"item_id": shirt, "quantity": 5, "amount": 1500}])

    assert bill.status_code == 400 and "opening count" in bill.json()["detail"]


def test_only_an_admin_sets_the_opening_count_and_changes_the_master(client):
    headers = _headers(client)
    shirt = _item(client.get(API, headers=headers).json(), "Shirt")["id"]

    opening = client.put(f"{API}/opening", json={"doc_date": EARLIER, "lines": [{"item_id": shirt, "quantity": 1, "amount": 1}]}, headers=headers)
    item = client.post(f"{API}/items", json={"name": "Cap", "category": "Uniform"}, headers=headers)

    assert opening.status_code == 403 and item.status_code == 403


def test_a_bill_adds_to_stock_at_the_average_cost_and_needs_its_copy(client):
    admin, headers = _admin(client), _headers(client)
    shirt = _open(client, admin)   # 10 at 300

    no_copy = _bill(client, headers, [{"item_id": shirt, "quantity": 10, "amount": 4000}], photo=False)
    made = _bill(client, headers, [{"item_id": shirt, "quantity": 10, "amount": 4000}])
    body = made.json()

    assert no_copy.status_code == 400 and "bill" in no_copy.json()["detail"]
    assert made.status_code == 201, made.text
    held = _item(body, "Shirt")
    assert (held["quantity"], held["value"], held["average_cost"]) == (20, 7000.0, 350.0)
    bill = body["docs"][0]
    assert bill["kind"] == "bill" and bill["has_proof"]
    copy = client.get(f"{API}/docs/{bill['id']}/bill", headers=headers)
    assert copy.status_code == 200 and copy.content[:4] in (b"\x89PNG", b"\xff\xd8\xff\xe0")


def test_an_issue_is_costed_at_the_average_and_cannot_take_more_than_the_stock(client):
    admin, headers = _admin(client), _headers(client)
    shirt = _open(client, admin, shirts=3, value=1000)

    too_many = _issue(client, headers, [{"item_id": shirt, "quantity": 4}])
    one = _issue(client, headers, [{"item_id": shirt, "quantity": 1}])
    rest = _issue(client, headers, [{"item_id": shirt, "quantity": 2}])

    assert too_many.status_code == 400 and "only 3 in stock" in too_many.json()["detail"]
    assert one.status_code == 201, one.text
    issued = one.json()["docs"][0]
    assert (issued["driver_name"], issued["vehicle_no"], issued["amount"]) == ("TEST DRIVER", "DL1AB1234", 333.33)
    held = _item(rest.json(), "Shirt")
    assert (held["quantity"], held["value"]) == (0, 0.0)   # the last ones out take the value left
    assert rest.json()["docs"][0]["amount"] == 666.67


def test_an_issue_is_to_a_working_driver_and_not_before_the_opening_count(client):
    admin, headers = _admin(client), _headers(client)
    shirt = _open(client, admin)

    left = _issue(client, headers, [{"item_id": shirt, "quantity": 1}], driver="EEED/VK/9002")
    unknown = _issue(client, headers, [{"item_id": shirt, "quantity": 1}], driver="EEED/VK/0000")
    before = _issue(client, headers, [{"item_id": shirt, "quantity": 1}], day=(TODAY - timedelta(days=9)).isoformat())

    assert left.status_code == 400 and "Deactive" in left.json()["detail"]
    assert unknown.status_code == 400 and "driver master" in unknown.json()["detail"]
    assert before.status_code == 400 and "before the opening count" in before.json()["detail"]


def test_the_opening_count_cannot_leave_less_than_was_issued(client):
    admin, headers = _admin(client), _headers(client)
    shirt = _open(client, admin, shirts=5, value=1500)
    _issue(client, headers, [{"item_id": shirt, "quantity": 4}])

    lower = client.put(f"{API}/opening", json={"doc_date": EARLIER, "lines": [{"item_id": shirt, "quantity": 3, "amount": 900}]}, headers=admin)
    later = client.put(f"{API}/opening", json={"doc_date": TODAY.isoformat(), "lines": [{"item_id": shirt, "quantity": 9, "amount": 900}]}, headers=admin)
    fixed = client.put(f"{API}/opening", json={"doc_date": EARLIER, "lines": [{"item_id": shirt, "quantity": 6, "amount": 1800}]}, headers=admin)

    assert lower.status_code == 400 and "issued" in lower.json()["detail"]
    assert fixed.status_code == 200 and _item(fixed.json(), "Shirt")["quantity"] == 2
    # The issue is dated today, so an opening count of today is allowed; one after it would not be.
    assert later.status_code == 200


def test_a_bill_already_issued_from_cannot_be_removed(client):
    admin, headers = _admin(client), _headers(client)
    shirt = _open(client, admin, shirts=0, value=0)
    bill = _bill(client, headers, [{"item_id": shirt, "quantity": 2, "amount": 600}]).json()["docs"][0]
    _issue(client, headers, [{"item_id": shirt, "quantity": 2}])

    by_user = client.delete(f"{API}/docs/{bill['id']}", headers=headers)
    by_admin = client.delete(f"{API}/docs/{bill['id']}", headers=admin)

    assert by_user.status_code == 403
    assert by_admin.status_code == 400 and "issued" in by_admin.json()["detail"]


def test_appsheet_history_shows_but_does_not_change_the_stock(client):
    admin = _admin(client)
    shirt = _open(client, admin, shirts=10, value=3000)
    found = [{"source_id": "abc12345", "kind": "issue", "doc_date": TODAY - timedelta(days=400), "driver_id": "EEED/VK/9001",
              "driver_name": "TEST DRIVER", "lines": [(shirt, 2, 700)]}]

    with SessionLocal() as db:
        first = import_history(db, found, "AppSheet load")
        again = import_history(db, found, "AppSheet load")
        db.commit()
    body = client.get(API, headers=admin).json()

    assert first["added"] == 1 and again == {"added": 0, "updated": 0, "same": 1, "real": 0}
    assert _item(body, "Shirt")["quantity"] == 10
    assert body["docs"][0]["history"] and body["docs"][0]["amount"] == 700.0

    # An issue AppSheet recorded after the opening count is real (the user, 16 Dec 2026): it moves the stock, is
    # costed at the average cost here (not AppSheet's 700), and a later run leaves it alone.
    opening_day = TODAY - timedelta(days=3)
    late = [{"source_id": "late00001", "kind": "issue", "doc_date": TODAY - timedelta(days=1), "driver_id": "EEED/VK/9001",
             "driver_name": "TEST DRIVER", "lines": [(shirt, 2, 700)]}]
    with SessionLocal() as db:
        third = import_history(db, found + late, "AppSheet load", real_after=opening_day)
        db.commit()
        late[0]["lines"] = [(shirt, 5, 999)]   # AppSheet changed its mind: the real issue here does not follow
        fourth = import_history(db, found + late, "AppSheet load", real_after=opening_day)
        db.commit()
    body = client.get(API, headers=admin).json()
    real = next(doc for doc in body["docs"] if doc["kind"] == "issue" and not doc["history"])

    assert third == {"added": 1, "updated": 0, "same": 1, "real": 1} and fourth == {"added": 0, "updated": 0, "same": 2, "real": 0}
    assert _item(body, "Shirt")["quantity"] == 8 and not real["history"] and real["amount"] == 600.0   # 2 at the average 300


def test_a_quantity_needs_its_value_so_no_issue_is_costed_at_zero(client):
    admin, headers = _admin(client), _headers(client)
    shirt = _item(client.get(API, headers=admin).json(), "Shirt")["id"]

    free = client.put(f"{API}/opening", json={"doc_date": EARLIER, "lines": [{"item_id": shirt, "quantity": 50, "amount": 0}]}, headers=admin)
    _open(client, admin)
    free_bill = _bill(client, headers, [{"item_id": shirt, "quantity": 5, "amount": 0}])

    assert free.status_code == 400 and "value" in free.json()["detail"]
    assert free_bill.status_code == 400 and "amount" in free_bill.json()["detail"]


def test_the_same_bill_is_not_taken_twice(client):
    admin, headers = _admin(client), _headers(client)
    shirt = _open(client, admin)
    lines = [{"item_id": shirt, "quantity": 5, "amount": 1500}]

    first = _bill(client, headers, lines)
    again = _bill(client, headers, lines)
    other_day = _bill(client, headers, lines, day=EARLIER)

    assert first.status_code == 201 and again.status_code == 400 and "already" in again.json()["detail"]
    assert other_day.status_code == 201   # a shop numbers its bills 0001 again and again


def test_a_bill_whose_value_was_partly_issued_cannot_be_removed(client):
    admin, headers = _admin(client), _headers(client)
    shirt = _open(client, admin, shirts=10, value=1000)
    bill = _bill(client, headers, [{"item_id": shirt, "quantity": 10, "amount": 10000}]).json()["docs"][0]
    _issue(client, headers, [{"item_id": shirt, "quantity": 10}])   # 10 left, worth 5,500

    removed = client.delete(f"{API}/docs/{bill['id']}", headers=admin)

    assert removed.status_code == 400 and "value below 0" in removed.json()["detail"]
