"""The spares stock (EEE-Taxi -> Maintenance -> Spares; the user, 21 Dec 2026: "A spares inventory too").
A part goes out against a job card, so the repair and the cab carry what it cost."""
import io
import json

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.database import SessionLocal, init_db
from app.main import app
from app.models import (EeeTaxiJobCard, EeeTaxiJobCardLine, EeeTaxiMaintFile, EeeTaxiMaintRequest, EeeTaxiMaintSettings,
                        EeeTaxiSpareDoc, EeeTaxiSpareItem, EeeTaxiSpareLine, EeeTaxiWorkshop, User, UserRole)
from app.services import eee_taxi_spares as spares
from app.services.auth import get_password_hash
from app.services.eee_taxi_mis_query import ist_today
from app.services.eee_taxi_vehicles import VehicleRow, save_vehicle_rows

API, JOBS = "/api/eee-taxi/spares", "/api/eee-taxi/maint"
CAB = "HR55AB9901"


def _jpeg() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (30, 30), (120, 120, 120)).save(out, format="JPEG")
    return out.getvalue()


def _user(db, email, role=UserRole.USER, permissions=("eee_taxi",)):
    db.query(User).filter(User.email == email).delete()
    db.add(User(email=email, hashed_password=get_password_hash("Password123"), role=role, is_active=True, permissions=list(permissions)))


@pytest.fixture()
def db():
    init_db()
    with SessionLocal() as session:
        for model in (EeeTaxiSpareLine, EeeTaxiSpareDoc, EeeTaxiSpareItem, EeeTaxiJobCardLine, EeeTaxiMaintFile,
                      EeeTaxiJobCard, EeeTaxiMaintRequest, EeeTaxiWorkshop, EeeTaxiMaintSettings):
            session.query(model).delete()
        session.query(User).filter(User.email.like("spare-%@test.com")).delete(synchronize_session=False)
        save_vehicle_rows(session, [VehicleRow(vehicle_no=CAB, make="TIGOR-EV")], "test")
        _user(session, "spare-admin@test.com", UserRole.ADMIN)
        _user(session, "spare-shop@test.com", UserRole.USER, ("eee_taxi", "r:maint.spares=sae", "r:maint.jobs=sae"))
        _user(session, "spare-look@test.com", UserRole.USER, ("eee_taxi", "r:maint.spares=s"))
        session.commit()
        yield session
        session.rollback()
        for model in (EeeTaxiSpareLine, EeeTaxiSpareDoc, EeeTaxiSpareItem, EeeTaxiJobCardLine, EeeTaxiMaintFile,
                      EeeTaxiJobCard, EeeTaxiMaintRequest, EeeTaxiWorkshop, EeeTaxiMaintSettings):
            session.query(model).delete()
        session.query(User).filter(User.email.like("spare-%@test.com")).delete(synchronize_session=False)
        session.commit()


def _login(client, email):
    reply = client.post("/api/auth/login", json={"email": email, "password": "Password123"})
    assert reply.status_code == 200, reply.text
    return {"Authorization": f"Bearer {reply.json()['access_token']}"}


def _item(page, name):
    return next(one for one in page["items"] if one["name"] == name)


def _card(client, headers):
    made = client.post(f"{JOBS}/jobs", json={"vehicle_no": CAB, "complaint": "Brakes", "category": ""}, headers=headers)
    assert made.status_code == 201, made.text
    return made.json()


def test_the_stock_starts_from_a_count_and_a_bill_adds_to_it(db):
    with TestClient(app) as client:
        shop, admin, viewer = _login(client, "spare-shop@test.com"), _login(client, "spare-admin@test.com"), _login(client, "spare-look@test.com")
        page = client.get(API, headers=viewer).json()
        assert [one["name"] for one in page["items"][:2]] == ["12V battery", "Air filter"] or len(page["items"]) == len(spares.SEED_ITEMS)
        assert page["opening"] is None
        pads, oil = _item(page, "Brake pads"), _item(page, "Engine oil")
        today = ist_today().isoformat()

        # Nothing moves before the count, and the count is an admin's.
        bill = {"doc_date": today, "bill_no": "V/1", "vendor": "Nawab motors", "lines": [{"item_id": pads["id"], "quantity": 4, "amount": 4000}]}
        refused = client.post(f"{API}/bills", data={"data": json.dumps(bill)}, files={"bill_copy": ("b.jpg", _jpeg(), "image/jpeg")}, headers=shop)
        assert refused.status_code == 400 and "opening count first" in refused.json()["detail"]
        assert client.put(f"{API}/opening", json={"doc_date": today, "lines": []}, headers=shop).status_code == 403

        got = client.put(f"{API}/opening", json={"doc_date": today, "lines": [
            {"item_id": pads["id"], "quantity": 2, "amount": 1800}, {"item_id": oil["id"], "quantity": 10, "amount": 4500}]}, headers=admin)
        assert got.status_code == 200, got.text
        page = got.json()
        assert _item(page, "Brake pads")["quantity"] == 2 and _item(page, "Brake pads")["average_cost"] == 900
        assert _item(page, "Engine oil")["average_cost"] == 450

        # A quantity with no value is refused: an issue of it would be costed at 0.
        bad = client.put(f"{API}/opening", json={"doc_date": today, "lines": [{"item_id": pads["id"], "quantity": 2, "amount": 0}]}, headers=admin)
        assert bad.status_code == 400 and "enter the value" in bad.json()["detail"]

        # A bill needs its copy and adds to the stock at its own cost; the average follows.
        no_copy = client.post(f"{API}/bills", data={"data": json.dumps(bill)}, headers=shop)
        assert no_copy.status_code == 400 and "Attach the bill" in no_copy.json()["detail"]
        got = client.post(f"{API}/bills", data={"data": json.dumps(bill)}, files={"bill_copy": ("b.jpg", _jpeg(), "image/jpeg")}, headers=shop)
        assert got.status_code == 201, got.text
        page = got.json()
        assert _item(page, "Brake pads")["quantity"] == 6 and _item(page, "Brake pads")["value"] == 5800
        assert round(_item(page, "Brake pads")["average_cost"]) == 967
        assert page["docs"][0]["has_proof"] and page["docs"][0]["vendor"] == "Nawab motors"
        assert client.get(f"{API}/docs/{page['docs'][0]['id']}/bill", headers=viewer).status_code == 200

        # The same bill twice is a double entry; a viewer adds nothing.
        again = client.post(f"{API}/bills", data={"data": json.dumps(bill)}, files={"bill_copy": ("b.jpg", _jpeg(), "image/jpeg")}, headers=shop)
        assert again.status_code == 400 and "in the list already" in again.json()["detail"]
        assert client.post(f"{API}/bills", data={"data": json.dumps(bill)}, files={"bill_copy": ("b.jpg", _jpeg(), "image/jpeg")}, headers=viewer).status_code == 403


def test_parts_go_out_against_a_job_card_and_land_on_its_cost(db):
    with TestClient(app) as client:
        shop, admin = _login(client, "spare-shop@test.com"), _login(client, "spare-admin@test.com")
        today = ist_today().isoformat()
        page = client.get(API, headers=shop).json()
        pads = _item(page, "Brake pads")
        client.put(f"{API}/opening", json={"doc_date": today, "lines": [{"item_id": pads["id"], "quantity": 4, "amount": 3600}]}, headers=admin)
        card = _card(client, shop)

        # More than the stock, and a card that is closed, are refused with the reason.
        too_many = {"doc_date": today, "job_card_id": card["id"], "lines": [{"item_id": pads["id"], "quantity": 9}]}
        refused = client.post(f"{API}/issues", data={"data": json.dumps(too_many)}, headers=shop)
        assert refused.status_code == 400 and "only 4 in stock" in refused.json()["detail"]

        issue = {"doc_date": today, "job_card_id": card["id"], "remarks": "Front axle", "lines": [{"item_id": pads["id"], "quantity": 2}]}
        got = client.post(f"{API}/issues", data={"data": json.dumps(issue)}, headers=shop)
        assert got.status_code == 201, got.text
        page = got.json()
        assert _item(page, "Brake pads")["quantity"] == 2 and _item(page, "Brake pads")["value"] == 1800
        out = page["docs"][0]
        assert (out["kind"], out["job_number"], out["vehicle_no"], out["amount"]) == ("issue", card["number"], CAB, 1800.0)

        # The card carries the parts and their cost beside its own lines.
        board = client.get(JOBS, headers=shop).json()
        shown = next(one for one in board["jobs"] if one["id"] == card["id"])
        assert shown["spares_total"] == 1800 and shown["cost_total"] == 0 and shown["total_cost"] == 1800
        assert shown["spares"][0]["item"] == "Brake pads" and shown["spares"][0]["quantity"] == 2
        lines = client.put(f"{JOBS}/jobs/{card['id']}/lines", json={"lines": [{"kind": "labour", "description": "Fitting", "quantity": 1, "amount": 500}]}, headers=shop)
        assert lines.json()["cost_total"] == 500 and lines.json()["total_cost"] == 2300   # the parts survive a change of lines

        # A card that parts went out against is not deleted: they would stay out of the stock with no card to stand on.
        held = client.delete(f"{JOBS}/jobs/{card['id']}", headers=admin)
        assert held.status_code == 400 and "Parts from the stores" in held.json()["detail"]

        # A closed card takes no more parts.
        client.post(f"{JOBS}/jobs/{card['id']}/status", json={"status": "closed", "verdict": "good"}, headers=shop)
        shut = client.post(f"{API}/issues", data={"data": json.dumps(issue)}, headers=shop)
        assert shut.status_code == 400 and "is closed" in shut.json()["detail"]

        # Taking the issue back puts the parts in the stock again (Delete on the page).
        page = client.delete(f"{API}/docs/{out['id']}", headers=admin).json()
        assert _item(page, "Brake pads")["quantity"] == 4 and _item(page, "Brake pads")["value"] == 3600


def test_the_last_pieces_out_take_the_value_left_and_a_used_bill_cannot_go(db):
    with TestClient(app) as client:
        shop, admin = _login(client, "spare-shop@test.com"), _login(client, "spare-admin@test.com")
        today = ist_today().isoformat()
        page = client.get(API, headers=shop).json()
        oil = _item(page, "Engine oil")
        client.put(f"{API}/opening", json={"doc_date": today, "lines": [{"item_id": oil["id"], "quantity": 3, "amount": 1000}]}, headers=admin)
        bill = {"doc_date": today, "bill_no": "V/7", "vendor": "Sab motors", "lines": [{"item_id": oil["id"], "quantity": 2, "amount": 900}]}
        page = client.post(f"{API}/bills", data={"data": json.dumps(bill)}, files={"bill_copy": ("b.jpg", _jpeg(), "image/jpeg")}, headers=shop).json()
        doc_id = page["docs"][0]["id"]
        assert _item(page, "Engine oil")["quantity"] == 5 and _item(page, "Engine oil")["value"] == 1900

        card = _card(client, shop)
        issue = {"doc_date": today, "job_card_id": card["id"], "lines": [{"item_id": oil["id"], "quantity": 5}]}
        page = client.post(f"{API}/issues", data={"data": json.dumps(issue)}, headers=shop).json()
        # All five out: the stock is empty and keeps no paisa behind.
        assert _item(page, "Engine oil")["quantity"] == 0 and _item(page, "Engine oil")["value"] == 0
        gone = client.delete(f"{API}/docs/{doc_id}", headers=admin)
        assert gone.status_code == 400 and "has since been issued" in gone.json()["detail"]

        # One item's movements read back: the count, the bill in, the issue out.
        moves = client.get(f"{API}/items/{oil['id']}/movements", headers=_login(client, "spare-look@test.com")).json()["movements"]
        assert sorted(one["kind"] for one in moves) == ["bill", "issue", "opening"]


def test_the_item_master_is_the_pages_own_and_an_item_that_moved_is_switched_off(db):
    with TestClient(app) as client:
        shop, admin, viewer = _login(client, "spare-shop@test.com"), _login(client, "spare-admin@test.com"), _login(client, "spare-look@test.com")
        page = client.get(API, headers=viewer).json()
        assert client.post(f"{API}/items", json={"name": "Clutch plate", "category": "Part"}, headers=viewer).status_code == 403
        got = client.post(f"{API}/items", json={"name": "Clutch plate", "category": "Part", "unit": "set", "part_no": "CP-44", "low_stock": 1}, headers=shop)
        assert got.status_code == 201, got.text
        plate = _item(got.json(), "Clutch plate")
        assert (plate["unit"], plate["part_no"], plate["quantity"]) == ("set", "CP-44", 0)
        assert "named Clutch plate already" in client.post(f"{API}/items", json={"name": "clutch plate", "category": "Part"}, headers=shop).json()["detail"]
        bad = client.post(f"{API}/items", json={"name": "Wheel", "category": "Gadget"}, headers=shop)
        assert bad.status_code == 422 and "The kind is one of" in str(bad.json()["detail"])

        # An item that has never moved may go; one on a count is switched off instead.
        assert client.delete(f"{API}/items/{plate['id']}", headers=shop).status_code == 200
        today = ist_today().isoformat()
        pads = _item(page, "Brake pads")
        client.put(f"{API}/opening", json={"doc_date": today, "lines": [{"item_id": pads["id"], "quantity": 1, "amount": 900}]}, headers=admin)
        refused = client.delete(f"{API}/items/{pads['id']}", headers=shop)
        assert refused.status_code == 400 and "switch it off" in refused.json()["detail"]
        off = client.put(f"{API}/items/{pads['id']}", json={"name": "Brake pads", "category": "Part", "unit": "set", "active": False}, headers=shop)
        assert _item(off.json(), "Brake pads")["active"] is False
