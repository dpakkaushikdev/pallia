"""Masters -> Vehicle master (18 Dec 2026): AppSheet's fields on the row, the cab's papers by the page rights, its live
picture from the fleet store, the place of its position looked up once a spot, the AppSheet loader, and the Masters
page's dashboards."""
import io
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook
from PIL import Image

from app.models import EeeTaxiVehicle
from app.database import SessionLocal
from app.main import app
from app.models import EeeTaxiMisTrip, EeeTaxiVehicleDoc, EeeTaxiVehicleMaster, EeeTaxiVehicleState, User, UserRole
from app.services import eee_taxi_fleet as fleet
from app.services.auth import get_password_hash
from app.services.eee_rights import to_permissions
from app.services.eee_taxi_mis_query import ist_today
from app.services.eee_taxi_vehicles import VehicleRow, date_of, parse_vehicle_csv, save_vehicle_rows, tidy_date
from scripts import load_vehicle_master as loader

API = "/api/eee-taxi/vehicles"
ONE, TWO = "DL52GD3006", "HR55AW7250"
CABS = [VehicleRow(vehicle_no=ONE, make="TIGOR-EV", availability="Available", registration_date="17/01/2023"),
        VehicleRow(vehicle_no=TWO, make="CITREON -EC3", availability="Not Available", insurance_expiry="03/02/2026")]


def _photo(tone="green") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (400, 300), tone).save(out, format="PNG")
    return out.getvalue()


@pytest.fixture()
def client():
    with TestClient(app) as c:
        with SessionLocal() as db:
            for model in (EeeTaxiVehicleDoc, EeeTaxiVehicleState, EeeTaxiMisTrip, EeeTaxiVehicleMaster, EeeTaxiVehicle):
                db.query(model).delete()
            db.query(User).filter(User.email.like("%@vm.test.com")).delete(synchronize_session=False)
            db.commit()
            save_vehicle_rows(db, CABS, "test")
        yield c


def _user(client, email, rights, role=UserRole.USER):
    with SessionLocal() as db:
        db.query(User).filter(User.email == email).delete()
        db.add(User(email=email, hashed_password=get_password_hash("Password123"), role=role, is_active=True,
                    full_name=email.split("@")[0].title(), permissions=to_permissions(rights) if rights else ["eee_taxi"]))
        db.commit()
    token = client.post("/api/auth/login", json={"email": email, "password": "Password123"}).json()["access_token"]
    return {"Authorization": "Bearer " + token}


def _state(**fields):
    with SessionLocal() as db:
        db.merge(EeeTaxiVehicleState(**{"vehicle_no": ONE, "lat": 28.422036, "lng": 77.014188, "speed": 0.0, "ignition": False,
                                          "seen_at": datetime.utcnow() - timedelta(minutes=3), "soc": 61, "charging": True,
                                          "odometer": 177775.7, "source": "poll", **fields}))
        db.commit()


def test_the_row_takes_appsheet_fields_tidies_dates_and_carries_the_live_picture(client):
    assert tidy_date("2027-02-03") == "03/02/2027" and tidy_date("3-2-2027") == "03/02/2027" and tidy_date("3/2/27") == "03/02/2027"
    assert tidy_date("Jan 2027") == "Jan 2027" and date_of("") is None and date_of("16/01/2027") == date(2027, 1, 16)
    row = VehicleRow(vehicle_no="dl 52 gd 3006", make="TIGOR-EV", insurance_expiry="2027-02-03", customer="AD-HOC", dispatcher="A")
    assert (row.vehicle_no, row.insurance_expiry, row.customer, row.dispatcher, row.tax_expiry) == (ONE, "03/02/2027", "AD-HOC", "A", "")
    # the CSV import and the Excel export know the new columns
    rows = parse_vehicle_csv(b"Vehicle Number Plate,Make,Insurance Exp,Fitness Exp,Customer,Dispatcher\nDL52GD3006,TIGOR-EV,2027-02-03,,TATA-PLAY,B\n")
    assert (rows[0].insurance_expiry, rows[0].customer, rows[0].dispatcher) == ("03/02/2027", "TATA-PLAY", "B")
    _state()
    user = _user(client, "office@vm.test.com", {"masters.vehicles": "s"})
    light = client.get(API, headers=user).json()
    assert "live" not in light and light["rows"][0]["vehicle_no"] == ONE
    full = client.get(API, params={"full": "true"}, headers=user).json()
    live = full["live"][ONE]
    assert (live["status"], live["soc"], live["charging"], live["odometer"]) == ("parked", 61, True, 177775.7)
    assert full["live"][TWO]["status"] == "no_signal" and full["rental"] == {} and full["docs"] == {}
    assert [k["key"] for k in full["kinds"] if k["required"]] == ["rc", "insurance", "fitness", "tax"]
    sheet = load_workbook(io.BytesIO(client.get(f"{API}/export", headers=user).content)).active
    assert "Fitness Exp" in [c.value for c in sheet[1]] and "Customer" in [c.value for c in sheet[1]]


def test_a_cabs_papers_one_a_kind_by_the_page_rights(client):
    adder = _user(client, "adder@vm.test.com", {"masters.vehicles": "sa"})
    editor = _user(client, "editor@vm.test.com", {"masters.vehicles": "sae"})
    admin = _user(client, "admin@vm.test.com", None, role=UserRole.ADMIN)
    add = lambda headers, kind, plate=ONE: client.post(f"{API}/{plate}/docs", headers=headers, data={"kind": kind}, files={"file": (f"{kind}.png", _photo(), "image/png")})
    made = add(adder, "insurance")
    assert made.status_code == 201, made.text
    doc = made.json()["docs"][0]
    assert (doc["kind"], doc["pdf"], doc["added_by"]) == ("insurance", False, "adder@vm.test.com") and "Insurance" not in made.json()["missing"]
    assert add(adder, "insurance").status_code == 409          # one a kind
    assert add(adder, "aadhaar").status_code == 400            # not a cab's paper
    assert add(adder, "rc", plate="UP16BT1234").status_code == 404
    assert add(adder, "other").status_code == 201 and add(adder, "other").status_code == 201   # "other" may be several
    # the master's full read lists the papers; the file opens for See, is not kept by the browser
    full = client.get(API, params={"full": "true"}, headers=adder).json()
    assert [d["kind"] for d in full["docs"][ONE]] == ["insurance", "other", "other"]
    got = client.get(f"{API}/{ONE}/docs/{doc['id']}", headers=adder)
    assert got.status_code == 200 and got.headers["content-type"].startswith("image/") and "no-store" in got.headers["cache-control"]
    # Replace is Edit, Remove is Delete
    put = lambda headers: client.put(f"{API}/{ONE}/docs/{doc['id']}", headers=headers, files={"file": ("new.png", _photo("blue"), "image/png")})
    assert put(adder).status_code == 403
    changed = put(editor)
    assert changed.status_code == 200 and changed.json()["docs"][0]["id"] != doc["id"]
    new_id = changed.json()["docs"][0]["id"]
    assert client.delete(f"{API}/{ONE}/docs/{new_id}", headers=editor).status_code == 403
    assert client.delete(f"{API}/{ONE}/docs/{new_id}", headers=admin).status_code == 204
    assert client.get(f"{API}/{ONE}/docs/{new_id}", headers=adder).status_code == 404
    assert "Insurance" in client.get(f"{API}/{ONE}/docs", headers=adder).json()["missing"]
    # A plate typed wrongly and corrected takes its papers with it: they were left behind under the old number.
    row = next(found for found in client.get(API, headers=admin).json()["rows"] if found["vehicle_no"] == ONE)
    fixed = client.put(f"{API}/rows", json={"was": ONE, "row": {**row, "vehicle_no": "DL52GD3007"}}, headers=admin)
    assert fixed.status_code == 200, fixed.text
    assert [d["kind"] for d in client.get(f"{API}/DL52GD3007/docs", headers=admin).json()["docs"]] == ["other", "other"]
    assert client.put(f"{API}/rows", json={"was": "DL52GD3007", "row": row}, headers=admin).status_code == 200
    assert len(client.get(f"{API}/{ONE}/docs", headers=admin).json()["docs"]) == 2


def test_the_place_of_a_position_is_looked_up_once_a_spot(client, monkeypatch):
    calls = []
    monkeypatch.setattr(fleet, "_geocode", lambda lat, lng: calls.append((lat, lng)) or "Sector 74, Gurugram")
    _state()
    user = _user(client, "office@vm.test.com", {"masters.vehicles": "s"})
    assert client.get(f"{API}/{TWO}/place", headers=user).json()["place"] == ""     # no position at all
    first = client.get(f"{API}/{ONE}/place", headers=user).json()
    assert first["place"] == "Sector 74, Gurugram" and first["lat"] == 28.422036 and len(calls) == 1
    assert client.get(f"{API}/{ONE}/place", headers=user).json()["place"] == "Sector 74, Gurugram" and len(calls) == 1
    with SessionLocal() as db:   # the master's own read carries the place kept for the spot
        assert fleet.page(db)["cabs"][0]["place"] == "Sector 74, Gurugram"
    _state(lat=28.431)   # about a kilometre on: the place is looked up again
    assert client.get(f"{API}/{ONE}/place", headers=user).json()["place"] and len(calls) == 2
    monkeypatch.setattr(fleet, "_geocode", lambda lat, lng: calls.append((lat, lng)) or "")
    _state(lat=28.44)    # a lookup that fails keeps nothing, so it is tried again next time
    assert client.get(f"{API}/{ONE}/place", headers=user).json()["place"] == "" and len(calls) == 3
    assert client.get(f"{API}/{ONE}/place", headers=user).json()["place"] == "" and len(calls) == 4


def test_the_loader_takes_appsheets_fields_and_papers_without_touching_make_or_availability(client, tmp_path):
    book = Workbook()
    sheet = book.active
    sheet.title = "Vehicle Master"
    sheet.append(["Vehicle ID", "Vehicle Number Plate", "Availability", "Pollution Expiry", "Make", "Regn Date", "Chassis no.", "Engine no.",
                  "Fitness Exp", "Insurance Exp", "Insurance Doc.", "RC Doc.", "Fitness Doc", "Vehicle Tax", "Tax Expiry ", "Dispatcher", "Customer"])
    sheet.append(["3c815b53", "DL52GD3006", "Not Available", None, "TIGOR- XR", datetime(2023, 1, 17), "MAT562005NKPA9667", "TZ180XS72CN22080450",
                  datetime(2027, 1, 16), datetime(2027, 2, 3), "Vehicle Master_Files_/3c815b53.Insurance Doc..114103.pdf",
                  "Vehicle Master_Files_/3c815b53.RC Doc..114103.pdf", None, None, datetime(2027, 3, 31), "A", "AD-HOC"])
    sheet.append(["3c815b54", "UP16BT1234", "Available", None, "TIGOR- XR", datetime(2023, 3, 9), "X", "Y", datetime(2027, 3, 8), datetime(2026, 1, 3),
                  None, None, None, None, None, "B", "TATA-PLAY"])
    path = tmp_path / "Appsheet.xlsx"
    book.save(path)
    theirs = loader.read_rows(str(path))
    assert theirs[ONE]["tax_expiry"] == "31/03/2027" and theirs[ONE]["files"] == {"rc": "Vehicle Master_Files_/3c815b53.RC Doc..114103.pdf",
                                                                                  "insurance": "Vehicle Master_Files_/3c815b53.Insurance Doc..114103.pdf"}
    rows, report = loader.merge(CABS, theirs)
    one = rows[0]
    assert (one.fitness_expiry, one.insurance_expiry, one.tax_expiry, one.dispatcher, one.customer) == ("16/01/2027", "03/02/2027", "31/03/2027", "A", "AD-HOC")
    assert (one.make, one.availability, one.registration_date, one.chassis_no) == ("TIGOR-EV", "Available", "17/01/2023", "MAT562005NKPA9667")
    assert report["not_in_ours"] == ["UP16BT1234"] and report["not_in_appsheet"] == [TWO] and len(report["changed"]) == 1
    assert report["availability_differs"] == [f"{ONE}: ours Available, AppSheet Not Available"]
    assert loader.merge(rows, theirs)[1]["changed"] == []   # run again: nothing more to take
    # the papers, by file name anywhere under the folder, each once
    folder = tmp_path / "Vehicle Master_Files_" / "deeper"
    folder.mkdir(parents=True)
    (folder / "3c815b53.Insurance Doc..114103.pdf").write_bytes(_photo())   # named .pdf, but it is the photo AppSheet took
    with SessionLocal() as db:
        done = loader.load_files(db, theirs, loader.file_index(str(tmp_path)), write=True, plates={ONE, TWO})
        assert (done["named"], done["loaded"], done["not_in_folder"], done["already"]) == (2, 1, 1, 0)
        again = loader.load_files(db, theirs, loader.file_index(str(tmp_path)), write=True, plates={ONE, TWO})
        assert (again["loaded"], again["already"], again["not_in_folder"]) == (0, 1, 1)
        doc = db.query(EeeTaxiVehicleDoc).one()
        assert (doc.vehicle_no, doc.kind, doc.created_by, doc.proof_type.split("/")[0]) == (ONE, "insurance", "load_vehicle_master", "image")
    user = _user(client, "office@vm.test.com", {"masters.vehicles": "s"})
    listed = client.get(f"{API}/{ONE}/docs", headers=user).json()
    assert listed["docs"][0]["appsheet"] is True and "RC" in listed["missing"]


def test_the_masters_summary_counts_the_months_trips_by_client_and_the_cost_centres(client):
    today = ist_today()
    with SessionLocal() as db:
        for company, fare, kind in (("PWC", "1800", "Rental"), ("PWC", "900", "P2P"), ("Decathlon", "600", "Km to Km")):
            db.add(EeeTaxiMisTrip(company_name=company, trip_date=today, data={"company_name": company, "trip_fare": fare, "trip_type": kind, "total_kms": "40"}, created_by="test"))
        db.add(EeeTaxiMisTrip(company_name="PWC", trip_date=today.replace(day=1) - timedelta(days=1), data={"company_name": "PWC", "trip_fare": "5000"}, created_by="test"))
        db.commit()
    assert client.get("/api/eee-taxi/masters/summary", headers=_user(client, "guard@vm.test.com", {"ops.in_out": "sa"})).status_code == 403
    body = client.get("/api/eee-taxi/masters/summary", headers=_user(client, "office@vm.test.com", {"masters.rates": "s"})).json()
    pwc = body["cards"]["pwc"]
    assert (pwc["client"], pwc["trips"], pwc["fare"], pwc["avg"], pwc["types"]) == ("PWC", 2, 2700, 1350, {"Rental": 1, "P2P": 1})
    assert body["cards"]["decathlon"]["trips"] == 1 and body["cards"]["ey"]["trips"] == 0 and body["month"] == today.isoformat()[:7]
    assert body["cost_centres"]["cabs"] == 2 and set(body["entities"]) == {"pwc", "ey"}
    assert body["entities"]["pwc"]["local"] + body["entities"]["pwc"]["other"] == body["entities"]["pwc"]["entities"]


def test_the_dispatchers_are_a_list_kept_on_the_master_and_offered_on_a_cab(client):
    """The user, 18 Dec 2026: "Dispatcher is the name of dispatcher under which the cab is assigned keep the column
    with a drop down of dispatcher names to select from"."""
    user = _user(client, "office@vm.test.com", {"masters.vehicles": "sae"})
    assert client.get(API, headers=user).json()["dispatchers"] == []
    body = {"names": ["Munesh Singh", " Sunil Yadav ", "munesh singh", "", "Vinod"]}
    saved = client.put(f"{API}/dispatchers", json=body, headers=user)
    assert saved.status_code == 200, saved.text
    assert saved.json()["dispatchers"] == ["Munesh Singh", "Sunil Yadav", "Vinod"]   # trimmed, blanks and repeats dropped
    assert client.get(API, headers=user).json()["dispatchers"] == ["Munesh Singh", "Sunil Yadav", "Vinod"]
    # a cab keeps the dispatcher it is given, and See alone cannot change the list
    rows = [dict(row.model_dump(), dispatcher="Munesh Singh") if row.vehicle_no == ONE else row.model_dump() for row in CABS]
    kept = client.put(API, json={"rows": rows}, headers=user)
    assert kept.status_code == 200 and kept.json()["rows"][0]["dispatcher"] == "Munesh Singh"
    seer = _user(client, "seer@vm.test.com", {"masters.vehicles": "s"})
    assert client.put(f"{API}/dispatchers", json=body, headers=seer).status_code == 403

def test_the_download_takes_every_cab_or_only_those_in_service(client):
    """The user, 19 Dec 2026: "there should be a option to download excel for active inactiver vehicles".
    It used to send the whole master whatever the page was showing."""
    head = _user(client, "exp@vm.test.com", None, role=UserRole.ADMIN)

    def plates(only=""):
        answer = client.get(f"{API}/export" + (f"?only={only}" if only else ""), headers=head)
        assert answer.status_code == 200, answer.text
        sheet = load_workbook(io.BytesIO(answer.content)).active
        titles = [cell.value for cell in sheet[1]]
        column = titles.index("Vehicle No") if "Vehicle No" in titles else 0
        return {row[column].value for row in sheet.iter_rows(min_row=2) if row[column].value}

    assert plates() == {ONE, TWO}
    # IN/OUT is the guard's gate alone (the user, 22 Dec 2026): with no entry every cab is IN, whatever the
    # master's old typed Availability says (TWO is "Not Available" there and is IN all the same).
    assert plates("in") == {ONE, TWO} and plates("out") == set()
    from app.models import EeeTaxiGateEntry
    from app.services.eee_taxi_driver_entries import now_ist
    with SessionLocal() as db:
        db.add(EeeTaxiGateEntry(vehicle_no=TWO, status="out", out_at=now_ist(), driver_name="BOBY"))
        db.commit()
    assert plates("in") == {ONE} and plates("out") == {TWO}
    assert plates("available") == {ONE} and plates("unavailable") == {TWO}   # the older names still work
    # The file is named for what is in it, so two downloads do not overwrite each other.
    named = client.get(f"{API}/export?only=out", headers=head).headers["content-disposition"]
    assert "out" in named.lower()
    assert client.get(f"{API}/export?only=nonsense", headers=head).status_code == 422
    with SessionLocal() as db:
        db.query(EeeTaxiGateEntry).filter(EeeTaxiGateEntry.vehicle_no == TWO).delete()
        db.commit()
