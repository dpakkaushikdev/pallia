"""Maintenance: issues and job cards (EEE-Taxi -> Maintenance -> Job cards; the user, 21 Dec 2026: "A driver or
dispatcher can file an issue, Maintenance Manager Chandra Mandal is the incharge of maintenance he will approve
or decline the request")."""
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.database import SessionLocal, init_db
from app.main import app
from app.models import (EeeTaxiCashRequest, EeeTaxiKhataEntry, EeeTaxiJobCard, EeeTaxiJobCardLine, EeeTaxiMaintFile, EeeTaxiMaintRequest, EeeTaxiMaintSettings,
                        EeeTaxiMechanic, EeeTaxiNotification, EeeTaxiUserGroup, EeeTaxiWorkshop, User, UserRole)
from app.services import eee_taxi_maintenance as maint
from app.services import eee_user_groups
from app.services.auth import get_password_hash
from app.services.eee_taxi_drivers import DriverRow, save_driver_rows
from app.services.eee_taxi_vehicles import VehicleRow, save_vehicle_rows

DRIVER = DriverRow(driver_id="m1", name="Mechanic Driver", truein_id="EEED/VK/9801", mobile="9000009801", status="Active",
                   department="ETS", email="maint9801@example.com")
API, ME, NOTES = "/api/eee-taxi/maint", "/api/eee-taxi/me", "/api/eee-taxi/notifications"
CAB = "HR55AB9801"


def _jpeg() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (40, 40), (90, 90, 200)).save(out, format="JPEG")
    return out.getvalue()


def _user(db, email, role=UserRole.USER, permissions=("eee_taxi",), **more):
    db.query(User).filter(User.email == email).delete()
    db.add(User(email=email, hashed_password=get_password_hash("Password123"), role=role, is_active=True, permissions=list(permissions), **more))


def _clear(session):
    session.query(EeeTaxiKhataEntry).filter(EeeTaxiKhataEntry.wallet == "maint").delete()
    session.query(EeeTaxiCashRequest).filter(EeeTaxiCashRequest.wallet == "maint").delete()
    for model in (EeeTaxiJobCardLine, EeeTaxiMaintFile, EeeTaxiJobCard, EeeTaxiMaintRequest, EeeTaxiWorkshop, EeeTaxiMechanic, EeeTaxiMaintSettings,
                  EeeTaxiNotification):
        session.query(model).delete()
    session.query(User).filter(User.email.like("maint-%@test.com") | (User.email == "maint9801@example.com")).delete(synchronize_session=False)


@pytest.fixture()
def db():
    init_db()
    with SessionLocal() as session:
        _clear(session)
        save_driver_rows(session, [DRIVER], "test")
        save_vehicle_rows(session, [VehicleRow(vehicle_no=CAB, make="TIGOR-EV"), VehicleRow(vehicle_no="HR55AB9802", make="CITREON -EC3")], "test")
        eee_user_groups.seed(session)
        driver_type = session.query(EeeTaxiUserGroup).filter(EeeTaxiUserGroup.name == "Driver").first()
        _user(session, "maint-admin@test.com", UserRole.ADMIN)
        # Chandra, the maintenance manager: Edit on Job cards. A dispatcher: no page of Maintenance at all.
        _user(session, "maint-chandra@test.com", UserRole.USER, ("eee_taxi", "r:maint.jobs=sae"))
        _user(session, "maint-dispatcher@test.com", UserRole.USER, ("eee_taxi", "r:mis.trips=sae"))
        _user(session, "maint-viewer@test.com", UserRole.USER, ("eee_taxi", "r:maint.jobs=s"))
        _user(session, "maint-accounts@test.com", UserRole.USER, ("eee_taxi", "r:accounts.approve=e"))
        _user(session, "maint9801@example.com", UserRole.USER, ("eee_taxi", f"g:{driver_type.id}"),
              driver_id=DRIVER.truein_id, driver_password="Password123", full_name=DRIVER.name)
        session.commit()
        yield session
        session.rollback()
        _clear(session)
        session.commit()


def _login(client, email):
    reply = client.post("/api/auth/login", json={"email": email, "password": "Password123"})
    assert reply.status_code == 200, reply.text
    return {"Authorization": f"Bearer {reply.json()['access_token']}"}


def _file(client, headers, url=f"{API}/requests", photos=1, **data):
    body = {"vehicle_no": CAB, "category": "Breakdown", "complaint": "Brakes squeal and the pedal goes soft", **data}
    files = [("photos", (f"p{i}.jpg", _jpeg(), "image/jpeg")) for i in range(photos)]
    import json
    return client.post(url, data={"data": json.dumps(body)}, files=files, headers=headers)


def _notes(client, headers):
    return client.get(NOTES, headers=headers).json()


# ---- issues ----

def test_a_dispatcher_files_an_issue_and_the_maintenance_manager_is_told(db):
    with TestClient(app) as client:
        dispatcher = _login(client, "maint-dispatcher@test.com")
        chandra = _login(client, "maint-chandra@test.com")
        viewer = _login(client, "maint-viewer@test.com")
        assert client.get(API, headers=dispatcher).status_code == 403       # no page of Maintenance
        got = _file(client, dispatcher, photos=2, driver_id="EEED/VK/9801")
        assert got.status_code == 201, got.text
        issue = got.json()
        assert issue["status"] == "pending" and issue["driver_name"] == "Mechanic Driver" and len(issue["photos"]) == 2
        assert issue["told"] >= 2            # Chandra and every admin (other suites leave admins behind); the viewer has See alone
        mine = _notes(client, chandra)
        assert mine["unseen"] == 1 and mine["notes"][0]["kind"] == "maint_request" and CAB in mine["notes"][0]["title"]
        assert _notes(client, viewer)["unseen"] == 0

        # A cab not of ours, an empty complaint, a category not on the list: refused.
        assert "vehicle master" in _file(client, dispatcher, vehicle_no="DL1ZZ0000").json()["detail"]
        assert "wrong" in _file(client, dispatcher, complaint="").json()["detail"]
        assert "category" in _file(client, dispatcher, category="Tyres").json()["detail"]

        # The viewer sees it on the page; the photo's small picture is served to him.
        page = client.get(API, headers=viewer).json()
        assert [one["id"] for one in page["requests"]] == [issue["id"]] and page["jobs"] == []
        assert page["category_lists"]["In-House"] == maint.SEED_CATEGORIES and page["category_lists"]["Outside"][2] == maint.AMC and [w["name"] for w in page["workshops"]] == maint.SEED_WORKSHOPS
        thumb = client.get(f"{API}/photos/{issue['photos'][0]['id']}/thumb", headers=viewer)
        assert thumb.status_code == 200 and thumb.headers["content-type"] == "image/jpeg"
        # Deciding is the manager's, not the viewer's.
        assert client.post(f"{API}/requests/{issue['id']}/decline", json={"note": "No"}, headers=viewer).status_code == 403


def test_approving_opens_a_job_card_with_the_photos_and_tells_the_filer(db):
    with TestClient(app) as client:
        dispatcher = _login(client, "maint-dispatcher@test.com")
        chandra = _login(client, "maint-chandra@test.com")
        issue = _file(client, dispatcher, photos=1, odometer=48210).json()
        got = client.post(f"{API}/requests/{issue['id']}/approve", json={"note": "Send to Triumph"}, headers=chandra)
        assert got.status_code == 200, got.text
        job = got.json()["job"]
        assert job["number"].startswith("JC-") and job["number"].endswith("-0001")
        assert (job["vehicle_no"], job["status"], job["status_label"], job["odometer"], job["category"]) == (CAB, "open", "Open", 48210, "Breakdown")
        assert job["complaint"] == issue["complaint"] and job["request_id"] == issue["id"]
        assert got.json()["request"]["status"] == "approved" and got.json()["request"]["job_card_id"] == job["id"]
        # The filer is told; the issue's photo is the card's too.
        mine = _notes(client, dispatcher)
        assert mine["unseen"] == 1 and "taken up" in mine["notes"][0]["title"] and "Send to Triumph" in mine["notes"][0]["text"]
        page = client.get(API, headers=chandra).json()
        assert len(page["jobs"][0]["photos"]) == 1 and page["jobs"][0]["photos"][0]["id"] == issue["photos"][0]["id"]
        # Decided once.
        assert "already" in client.post(f"{API}/requests/{issue['id']}/approve", headers=chandra).json()["detail"]
        # The next card takes the next number.
        second = client.post(f"{API}/jobs", json={"vehicle_no": "HR55AB9802", "complaint": "Scheduled service at 50,000 km",
                                                   "category": "Scheduled Service", "type": "Outside"}, headers=chandra).json()
        assert second["number"].endswith("-0002")


def test_declining_needs_a_reason_and_tells_the_filer(db):
    with TestClient(app) as client:
        dispatcher = _login(client, "maint-dispatcher@test.com")
        chandra = _login(client, "maint-chandra@test.com")
        issue = _file(client, dispatcher, photos=0).json()
        assert "why" in client.post(f"{API}/requests/{issue['id']}/decline", json={"note": ""}, headers=chandra).json()["detail"]
        got = client.post(f"{API}/requests/{issue['id']}/decline", json={"note": "Checked yesterday, the pads are new"}, headers=chandra)
        assert got.status_code == 200 and got.json()["status"] == "declined" and got.json()["decided_by"] == "maint-chandra@test.com"
        mine = _notes(client, dispatcher)
        assert "declined" in mine["notes"][0]["title"] and "pads are new" in mine["notes"][0]["text"]


def test_a_driver_reports_a_problem_from_his_own_app_and_sees_what_became_of_it(db):
    with TestClient(app) as client:
        me = _login(client, "maint9801@example.com")
        chandra = _login(client, "maint-chandra@test.com")
        assert client.get(API, headers=me).status_code == 403          # the business's page is not his
        offered = client.get(f"{ME}/issues", headers=me).json()
        assert offered["issues"] == [] and CAB in offered["cabs"] and "Breakdown" in offered["categories"]
        got = _file(client, me, url=f"{ME}/issues", photos=1, complaint="AC blows warm air")
        assert got.status_code == 201, got.text
        issue = got.json()
        assert issue["driver_id"] == "EEED/VK/9801" and issue["raised_by"] == "maint9801@example.com" and issue["told"] >= 1
        # He sees his own, with the photo; the manager's queue has it with his name.
        mine = client.get(f"{ME}/issues", headers=me).json()["issues"]
        assert len(mine) == 1 and mine[0]["status"] == "pending" and mine[0]["job"] is None if "job" in mine[0] else True
        thumb = client.get(f"{ME}/issues/{issue['id']}/photos/{issue['photos'][0]['id']}/thumb", headers=me)
        assert thumb.status_code == 200
        queue = client.get(API, headers=chandra).json()["requests"]
        assert queue[0]["driver_name"] == "Mechanic Driver" and queue[0]["complaint"] == "AC blows warm air"
        # Approved: he is told on his own home and his list says which card.
        client.post(f"{API}/requests/{issue['id']}/approve", headers=chandra)
        home = client.get(f"{ME}/home", headers=me).json()
        assert any("taken up" in note["title"] for note in home["notifications"])
        mine = client.get(f"{ME}/issues", headers=me).json()["issues"]
        assert mine[0]["status"] == "approved" and mine[0]["job"]["number"].startswith("JC-") and mine[0]["job"]["status_label"] == "Open"


# ---- job cards ----

def test_a_job_card_moves_through_its_life_with_lines_a_bill_and_days_off_road(db):
    with TestClient(app) as client:
        chandra = _login(client, "maint-chandra@test.com")
        viewer = _login(client, "maint-viewer@test.com")
        shops = client.get(f"{API}/lookups", headers=chandra).json()["workshops"]
        triumph = next(w for w in shops if w["name"] == "Triumph auto")
        got = client.post(f"{API}/jobs", json={"vehicle_no": CAB, "complaint": "Front bumper cracked in a knock", "category": "Accident Incident",
                                                "type": "Outside", "workshop_id": triumph["id"], "driver_id": "EEED/VK/9801"}, headers=chandra)
        assert got.status_code == 201, got.text
        job = got.json()
        assert job["workshop_name"] == "Triumph auto" and job["driver_name"] == "Mechanic Driver" and job["days_off_road"] == 0
        assert client.post(f"{API}/jobs", json={"vehicle_no": CAB, "complaint": "x"}, headers=viewer).status_code == 403

        # Lines: parts, labour and other; the total follows. A wrong kind is refused.
        lines = [{"kind": "part", "description": "Bumper", "quantity": 1, "amount": 4200},
                 {"kind": "labour", "description": "Fitting and paint", "quantity": 1, "amount": 1800},
                 {"kind": "other", "description": "Towing", "quantity": 1, "amount": 500}]
        got = client.put(f"{API}/jobs/{job['id']}/lines", json={"lines": lines}, headers=chandra)
        assert got.status_code == 200 and got.json()["cost_total"] == 6500 and [one["kind"] for one in got.json()["lines"]] == ["part", "labour", "other"]
        bad = client.put(f"{API}/jobs/{job['id']}/lines", json={"lines": [{"kind": "tip", "description": "x", "amount": 1}]}, headers=chandra)
        assert bad.status_code == 400

        # The bill with its copy.
        import json
        got = client.put(f"{API}/jobs/{job['id']}/bill", data={"data": json.dumps({"bill_no": "TA/0931", "bill_date": "2026-12-20", "bill_amount": 6500,
                                                                                    "gst": True, "standing": ""})},
                         files={"bill_copy": ("bill.jpg", _jpeg(), "image/jpeg")}, headers=chandra)
        assert got.status_code == 200, got.text
        assert got.json()["bill_no"] == "TA/0931" and got.json()["bill_state"] == "draft" and got.json()["has_bill_copy"]
        assert client.get(f"{API}/jobs/{job['id']}/bill?inline=true", headers=viewer).status_code == 200
        # With a workshop's bill on it the card stays Outside work: In-House, the bill would be on no list to pay.
        inhouse = client.put(f"{API}/jobs/{job['id']}", json={"vehicle_no": CAB, "complaint": "Front bumper cracked in a knock",
                                                             "category": "Accident Incident", "type": "In-House"}, headers=chandra)
        assert inhouse.status_code == 400 and "stays Outside work" in inhouse.json()["detail"]

        # Open -> At workshop -> Ready -> Closed with a verdict; the times are stamped once.
        for status in ("workshop", "ready"):
            got = client.post(f"{API}/jobs/{job['id']}/status", json={"status": status}, headers=chandra)
            assert got.status_code == 200 and got.json()["status"] == status
        assert got.json()["at_workshop_at"] and got.json()["ready_at"]
        assert client.post(f"{API}/jobs/{job['id']}/status", json={"status": "closed", "verdict": "fine"}, headers=chandra).status_code == 400
        got = client.post(f"{API}/jobs/{job['id']}/status", json={"status": "closed", "verdict": "good", "note": "Back on the road"}, headers=chandra)
        assert got.json()["status"] == "closed" and got.json()["closed_by"] == "maint-chandra@test.com" and got.json()["verdict"] == "good"
        assert "Back on the road" in got.json()["remarks"]
        # Closed: nothing changes until it is reopened.
        assert "closed" in client.put(f"{API}/jobs/{job['id']}/lines", json={"lines": lines}, headers=chandra).json()["detail"]
        got = client.post(f"{API}/jobs/{job['id']}/status", json={"status": "open"}, headers=chandra)
        assert got.json()["closed_at"] is None and got.json()["verdict"] == ""
        # The page lists it; a wrong period is refused.
        assert client.get(API, params={"date_from": "2026-12-10", "date_to": "2026-12-01"}, headers=viewer).status_code == 400
        page = client.get(API, headers=viewer).json()
        assert page["jobs"][0]["number"] == job["number"] and page["jobs"][0]["cost_total"] == 6500


def test_removing_a_card_gives_the_issue_back_and_the_masters_are_kept_on_the_page(db):
    with TestClient(app) as client:
        admin = _login(client, "maint-admin@test.com")
        chandra = _login(client, "maint-chandra@test.com")
        issue = _file(client, chandra, photos=1).json()
        job = client.post(f"{API}/requests/{issue['id']}/approve", headers=chandra).json()["job"]
        assert client.delete(f"{API}/jobs/{job['id']}", headers=chandra).status_code == 403     # Edit, no Delete
        assert client.delete(f"{API}/jobs/{job['id']}", headers=admin).status_code == 204
        page = client.get(API, headers=chandra).json()
        assert page["jobs"] == [] and page["requests"][0]["status"] == "pending" and len(page["requests"][0]["photos"]) == 1

        # The categories and the workshops are lists kept here, by Edit on the page.
        got = client.put(f"{API}/categories", json={"names": ["Running Repair", " running repair ", "Tyres", ""]}, headers=chandra)
        assert got.status_code == 200 and got.json()["categories"] == ["Running Repair", "Tyres"]
        shops = client.get(f"{API}/lookups", headers=chandra).json()["workshops"]
        keep = [dict(w) for w in shops[:2]] + [{"name": "New Garage", "phone": "9811111111"}]
        keep[0]["active"] = False
        got = client.put(f"{API}/workshops", json={"items": keep}, headers=chandra)
        assert got.status_code == 200, got.text
        names = [w["name"] for w in got.json()["workshops"]]
        assert names == [shops[0]["name"], shops[1]["name"], "New Garage"] and got.json()["workshops"][0]["active"] is False
        assert [w["name"] for w in client.get(f"{API}/lookups", headers=chandra).json()["workshops"]] == [shops[1]["name"], "New Garage"]
        # A workshop on a card cannot be removed, only switched off.
        card = client.post(f"{API}/jobs", json={"vehicle_no": CAB, "complaint": "Service", "workshop_id": shops[1]["id"]}, headers=chandra).json()
        assert card["workshop_name"] == shops[1]["name"]
        refused = client.put(f"{API}/workshops", json={"items": [{"name": "New Garage"}]}, headers=chandra)
        assert refused.status_code == 400 and "switch it off" in refused.json()["detail"]
        assert client.put(f"{API}/workshops", json={"items": keep}, headers=_login(client, "maint-viewer@test.com")).status_code == 403



def test_a_card_is_in_house_with_a_mechanic_or_outside_with_a_workshop_and_its_times_are_typed(db):
    """The user, 30 Dec 2026: the work type comes first; an In-House card is given to a mechanic of a master, an Outside
    one to a workshop with its own categories (Scheduled Service (AMC)); the start and the end are typed, and the
    repair time is the two apart."""
    from datetime import datetime, timedelta
    with TestClient(app) as client:
        admin = _login(client, "maint-admin@test.com")
        got = client.put(f"{API}/mechanics", json={"items": [{"name": "Ramesh", "phone": "9811111111"}]}, headers=admin)
        assert got.status_code == 200, got.text
        ramesh = got.json()["mechanics"][0]["id"]
        look = client.get(f"{API}/lookups", headers=admin).json()
        assert [m["name"] for m in look["mechanics"]] == ["Ramesh"] and maint.AMC in look["category_lists"]["Outside"]
        assert maint.AMC not in look["category_lists"]["In-House"]
        ist = datetime.utcnow() + timedelta(minutes=330)
        started = (ist - timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M")
        body = {"vehicle_no": CAB, "complaint": "Brake noise", "type": "In-House", "mechanic_id": ramesh, "category": "Running Repair",
                "started_at": started}
        # an In-House card takes no AMC category; an Outside one does
        assert "In-House" in client.post(f"{API}/jobs", json={**body, "category": maint.AMC}, headers=admin).json()["detail"]
        card = client.post(f"{API}/jobs", json=body, headers=admin).json()
        assert card["mechanic_name"] == "Ramesh" and card["workshop_name"] == "" and 4.9 <= card["repair_hours"] <= 5.1
        later = (ist + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M")
        assert "later than now" in client.post(f"{API}/jobs/{card['id']}/status", json={"status": "closed", "verdict": "good", "at": later},
                                                headers=admin).json()["detail"]
        early = (ist - timedelta(hours=6)).strftime("%Y-%m-%dT%H:%M")
        assert "before it started" in client.post(f"{API}/jobs/{card['id']}/status", json={"status": "closed", "verdict": "good", "at": early},
                                                   headers=admin).json()["detail"]
        ended = (ist - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M")
        closed = client.post(f"{API}/jobs/{card['id']}/status", json={"status": "closed", "verdict": "good", "at": ended}, headers=admin).json()
        assert closed["status"] == "closed" and 2.9 <= closed["repair_hours"] <= 3.1
        outside = client.post(f"{API}/jobs", json={"vehicle_no": CAB, "complaint": "Service", "type": "Outside", "category": maint.AMC,
                                                   "mechanic_id": ramesh}, headers=admin).json()
        assert outside["category"] == maint.AMC and outside["mechanic_name"] == ""          # a mechanic is In-House work alone
        got = client.put(f"{API}/mechanics", json={"items": []}, headers=admin)
        assert got.status_code == 400 and "switch it off" in got.json()["detail"]


def test_two_cards_opened_at_once_take_two_numbers_and_the_form_saves_once(db, monkeypatch):
    """30 Dec 2026: on a slow line the user pressed Open the card again and again; nine cards of one entry were opened
    and seven presses failed with a 500, as cards opened together took the same number. The second now takes the next
    number, and the page's form sends one save at a time."""
    from pathlib import Path
    with TestClient(app) as client:
        admin = _login(client, "maint-admin@test.com")
        body = {"vehicle_no": CAB, "complaint": "Brake noise", "type": "Outside", "category": "Running Repair"}
        first = client.post(f"{API}/jobs", json=body, headers=admin).json()
        real, calls = maint._next_number, []

        def stale(session, when):  # the first read sees the number another request has just taken
            calls.append(1)
            return first["number"] if len(calls) == 1 else real(session, when)
        monkeypatch.setattr(maint, "_next_number", stale)
        second = client.post(f"{API}/jobs", json=body, headers=admin)
        assert second.status_code == 201, second.text
        assert second.json()["number"] != first["number"] and len(calls) == 2
    page = Path("app/static/eee_maint.js").read_text(encoding="utf-8")
    assert "mjOneAtATime(form);" in page.split("function mjModal", 1)[1].split("\n}\n", 1)[0]
    assert "button.disabled = true" in page and "if (busy || !handler) return;" in page


def test_an_outside_bill_is_paid_from_the_maintenance_wallet_or_by_the_accounts_with_its_proof(db):
    """The user, 30 Dec 2026: once an Outside card is closed its bill can still be attached; the maintenance manager pays it
    from his wallet with the proof, or sends it to Account pay, and the accounts manager pays it with the proof. The wallet
    is loaded when he asks."""
    import json
    with TestClient(app) as client:
        chandra = _login(client, "maint-chandra@test.com")
        accounts = _login(client, "maint-accounts@test.com")
        dispatcher = _login(client, "maint-dispatcher@test.com")
        body = {"vehicle_no": CAB, "complaint": "Clutch", "type": "Outside", "category": "Running Repair"}
        first = client.post(f"{API}/jobs", json=body, headers=chandra).json()
        second = client.post(f"{API}/jobs", json=body, headers=chandra).json()
        client.post(f"{API}/jobs/{first['id']}/status", json={"status": "closed", "verdict": "good"}, headers=chandra)

        def bill(card, headers=chandra, proof=True, copy=True, **more):
            data = {"bill_no": "B-1", "bill_date": "2026-12-29", "bill_amount": 2400.4, "standing": "", **more}
            files = {}
            if copy:
                files["bill_copy"] = ("bill.jpg", _jpeg(), "image/jpeg")
            if proof:
                files["pay_proof"] = ("paid.jpg", _jpeg(), "image/jpeg")
            return client.put(f"{API}/jobs/{card['id']}/bill", data={"data": json.dumps(data)}, files=files, headers=headers)

        # Paid from the wallet: needs the proof, and a wallet that holds it.
        assert "proof" in bill(first, proof=False, pay_mode="self", paid_on="2026-12-29").json()["detail"]
        assert "holds Rs 0" in bill(first, pay_mode="self", paid_on="2026-12-29").json()["detail"]
        # He asks, the accounts load it (their own Pay, with a proof), and it is in the maintenance wallet, not the cash in hand.
        asked = client.post(f"{API}/wallet/ask", json={"amount": 5000, "reason": "Workshop bills this week"}, headers=chandra)
        assert asked.status_code == 201, asked.text
        assert client.post(f"{API}/wallet/ask", json={"amount": 5000, "reason": "x x x"}, headers=dispatcher).status_code == 403
        paid = client.post(f"/api/eee-taxi/khata/requests/{asked.json()['id']}/pay", data={"paid_on": "2026-12-29"},
                           files={"proof": ("p.jpg", _jpeg(), "image/jpeg")}, headers=accounts)
        assert paid.status_code == 200, paid.text
        assert client.get(f"{API}/wallet", headers=chandra).json()["balance"] == 5000
        # A closed card still takes its bill; paid from the wallet, the wallet goes down at once.
        got = bill(first, pay_mode="self", paid_on="2026-12-29", pay_ref="HPY-77")
        assert got.status_code == 200, got.text
        assert got.json()["bill_state"] == "paid" and got.json()["has_pay_proof"] and got.json()["bill_paid_by"] == "maint-chandra@test.com"
        wallet = client.get(f"{API}/wallet", headers=chandra).json()
        assert wallet["balance"] == 5000 - 2400 and wallet["lines"][0]["ref_type"] == "bill"
        assert "paid" in bill(first, pay_mode="account").json()["detail"]   # kept as it is

        # Account pay: needs the copy; the accounts manager is told, sees the bills without the Job cards page, and pays it.
        assert "copy" in bill(second, copy=False, proof=False, pay_mode="account").json()["detail"]
        got = bill(second, proof=False, pay_mode="account")
        assert got.json()["bill_state"] == "to_pay"
        listed = client.get(f"{API}/bills", headers=accounts)
        assert listed.status_code == 200 and [b["number"] for b in listed.json()["bills"] if b["bill_state"] == "to_pay"] == [second["number"]]
        assert client.get(f"{API}/bills", headers=dispatcher).status_code == 403
        assert client.get(f"{API}/jobs/{second['id']}/bill?inline=true", headers=accounts).status_code == 200
        url = f"{API}/jobs/{second['id']}/bill/pay"
        assert client.post(url, data={"paid_on": "2026-12-30"}, files={"proof": ("p.jpg", _jpeg(), "image/jpeg")}, headers=chandra).status_code == 403
        assert client.post(url, data={"paid_on": "2026-12-30"}, headers=accounts).status_code == 400
        got = client.post(url, data={"paid_on": "2026-12-30", "pay_ref": "NEFT 12"}, files={"proof": ("p.jpg", _jpeg(), "image/jpeg")}, headers=accounts)
        assert got.status_code == 200, got.text
        assert got.json()["bill_state"] == "paid" and got.json()["bill_pay_ref"] == "NEFT 12"
        assert client.get(f"{API}/jobs/{second['id']}/bill/payment", headers=chandra).status_code == 200
        assert client.get(f"{API}/wallet", headers=chandra).json()["balance"] == 2600   # the account paid it, not the wallet
        # A card whose bill he paid from the wallet is not deleted by an ordinary admin.
        admin = _login(client, "maint-admin@test.com")
        assert "super admin" in client.delete(f"{API}/jobs/{first['id']}", headers=admin).json()["detail"]
