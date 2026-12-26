"""EEE-Taxi -> HR -> Driver Hiring: each driver's supporting documents and the details Truein does not hold."""
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.models import EeeTaxiDriver
from tests.conftest import seed_drivers
from app.database import SessionLocal
from app.main import app
from app.models import EeeTaxiDriverDoc, EeeTaxiDriverFile, EeeTaxiDriverMaster, User, UserRole
from app.services.auth import get_password_hash
from app.services.eee_taxi_drivers import DriverRow
from app.services.eee_taxi_hiring import REQUIRED

API = "/api/eee-taxi/hr/hiring"
ONE, LEFT = "EEED/VK/9001", "EEED/VK/9002"
DRIVERS = [DriverRow(driver_id="d1", name="TEST DRIVER", truein_id=ONE, mobile="9000000001", status="Active", department="ETS", dl_number="DL0420110000001"),
           DriverRow(driver_id="d2", name="LEFT DRIVER", truein_id=LEFT, mobile="9000000002", status="Deactive")]
DETAILS = {"aadhaar_no": "1234 5678 9012", "dl_issue_date": "2020-01-15", "pan_no": "abcde1234f", "bank_name": "HDFC Bank",
           "bank_branch": "Vasant Kunj", "account_no": "50100123456789", "ifsc": "hdfc0001234", "account_holder": "Test Driver",
           "emergency_aadhaar": "", "proposal_date": "2019-12-20"}


def _photo(tone="red") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (400, 300), tone).save(out, format="PNG")
    return out.getvalue()


@pytest.fixture()
def client():
    with TestClient(app) as c:
        with SessionLocal() as db:
            for model in (EeeTaxiDriverDoc, EeeTaxiDriverFile, EeeTaxiDriverMaster, EeeTaxiDriver):
                db.query(model).delete()
            seed_drivers(db, [driver.model_dump() for driver in DRIVERS])
            db.commit()
        yield c


def _headers(client, email="hiring-hr@test.com", permissions=("eee_taxi", "eee_hr")):
    with SessionLocal() as db:
        db.query(User).filter(User.email == email).delete()
        db.add(User(email=email, hashed_password=get_password_hash("Password123"), role=UserRole.USER, is_active=True,
                    permissions=list(permissions)))
        db.commit()
    token = client.post("/api/auth/login", json={"email": email, "password": "Password123"}).json()["access_token"]
    return {"Authorization": "Bearer " + token}


def _add(client, headers, kind, driver=ONE, tone="red"):
    return client.post(f"{API}/docs", headers=headers, data={"driver": driver, "kind": kind},
                       files={"file": (f"{kind}.png", _photo(tone), "image/png")})


def test_every_driver_of_the_master_has_a_file_and_starts_with_every_required_document_missing(client):
    headers = _headers(client)

    body = client.get(API, headers=headers).json()

    rows = {row["truein_id"]: row for row in body["rows"]}
    assert set(rows) == {ONE, LEFT} and body["rows"][0]["truein_id"] == ONE   # the Active driver first
    assert rows[ONE]["missing"] == list(REQUIRED) and rows[ONE]["docs"] == [] and rows[ONE]["active"]
    assert not rows[LEFT]["active"] and rows[LEFT]["missing"] == list(REQUIRED)   # a driver who left keeps his file
    assert [doc["key"] for doc in body["docs"] if doc["required"]] == list(REQUIRED)


def test_a_document_is_added_seen_changed_and_a_required_one_stops_counting_as_missing(client):
    headers = _headers(client)

    made = _add(client, headers, "pan")
    again = _add(client, headers, "pan")

    assert made.status_code == 201 and "pan" not in made.json()["missing"] and len(made.json()["missing"]) == len(REQUIRED) - 1
    assert again.status_code == 409 and "Use Change" in again.json()["detail"]   # one a kind
    doc = made.json()["docs"][0]
    assert (doc["kind"], doc["image"], doc["from_appsheet"]) == ("pan", True, False)
    full = client.get(f"{API}/docs/{doc['id']}?inline=true", headers=headers)
    small = client.get(f"{API}/docs/{doc['id']}/thumb", headers=headers)
    assert full.status_code == 200 and full.headers["cache-control"] == "private, no-store"
    assert small.status_code == 200 and small.headers["cache-control"] == "private, no-store" and len(small.content) < len(full.content) + 2000

    changed = client.put(f"{API}/docs/{doc['id']}", headers=headers, files={"file": ("new.png", _photo("blue"), "image/png")})

    assert changed.status_code == 200 and changed.json()["id"] != doc["id"] and changed.json()["kind"] == "pan"
    assert client.get(f"{API}/docs/{doc['id']}", headers=headers).status_code == 404
    listed = {row["truein_id"]: row for row in client.get(API, headers=headers).json()["rows"]}
    assert [d["kind"] for d in listed[ONE]["docs"]] == ["pan"] and "pan" not in listed[ONE]["missing"]


def test_additional_documents_can_be_several_and_only_a_driver_of_the_master_has_a_file(client):
    headers = _headers(client)

    first, second = _add(client, headers, "additional"), _add(client, headers, "additional", tone="green")
    unknown = _add(client, headers, "pan", driver="EEED/VK/0000")
    odd = _add(client, headers, "passport")
    not_a_photo = client.post(f"{API}/docs", headers=headers, data={"driver": ONE, "kind": "pan"}, files={"file": ("a.txt", b"hello", "text/plain")})

    assert first.status_code == 201 and second.status_code == 201 and len(second.json()["docs"]) == 2
    assert second.json()["missing"] == list(REQUIRED)   # an optional document fills no gap
    assert unknown.status_code == 404 and "added in Truein first" in unknown.json()["detail"]
    assert odd.status_code == 400 and not_a_photo.status_code == 400


def test_the_typed_details_are_checked_and_kept_with_truein_s_record(client):
    headers = _headers(client)

    saved = client.put(f"{API}/details?driver={ONE}", headers=headers, json=DETAILS)
    bad = [client.put(f"{API}/details?driver={ONE}", headers=headers, json={**DETAILS, **change}) for change in (
        {"aadhaar_no": "12345"}, {"pan_no": "ABC"}, {"ifsc": "HDFC123"}, {"account_no": "12AB"}, {"dl_issue_date": "2999-01-01"},
        {"proposal_date": "2999-01-01"}, {"proposal_date": "20 Dec 2019"})]

    assert saved.status_code == 200
    body = client.get(f"{API}/driver?driver={ONE}", headers=headers).json()
    assert body["details"] == {**DETAILS, "aadhaar_no": "123456789012", "pan_no": "ABCDE1234F", "ifsc": "HDFC0001234"}
    assert body["driver"]["name"] == "TEST DRIVER" and body["updated_by"] == "hiring-hr@test.com"
    assert [r.status_code for r in bad] == [422] * 7
    assert "proposal date is still to come" in bad[5].text
    row = next(r for r in client.get(API, headers=headers).json()["rows"] if r["truein_id"] == ONE)
    assert (row["details_filled"], row["details_total"]) == (9, 10)
    assert "aadhaar_no" not in row   # the list carries no personal number
    # The two columns of 24 Dec 2026 ride on the list: the licence number from Truein, the proposal date typed here.
    assert (row["proposal_date"], row["dl_number"]) == ("2019-12-20", "DL0420110000001")


def test_the_page_has_its_own_right(client):
    """HR's old tick gives See, Add and Edit; removing a document needs the Delete tick; no HR tick, no page."""
    hr = _headers(client)
    ops = _headers(client, "hiring-ops@test.com", ("eee_taxi",))
    see_only = _headers(client, "hiring-see@test.com", ("eee_taxi", "eee_hr", "r:hr.hiring=s"))
    all_four = _headers(client, "hiring-all@test.com", ("eee_taxi", "eee_hr", "r:hr.hiring=saed"))
    doc = _add(client, hr, "police").json()["docs"][0]

    assert client.get(API, headers=ops).status_code == 403
    assert client.get(API, headers=see_only).status_code == 200
    assert _add(client, see_only, "pan").status_code == 403
    assert client.put(f"{API}/details?driver={ONE}", headers=see_only, json=DETAILS).status_code == 403
    assert client.delete(f"{API}/docs/{doc['id']}", headers=hr).status_code == 403
    assert client.delete(f"{API}/docs/{doc['id']}", headers=all_four).status_code == 204
    assert client.get(API, headers=hr).json()["rows"][0]["docs"] == []


# --- AppSheet's Driver Master: scripts/load_driver_hiring ---

def _sheet_row(**cells):
    return {"Driver ID": "a1", "Name": "TEST DRIVER", "Mobile": "9000000001", "Status": "Active", "_truein_id": ONE,
            "Aadhar Number": "123456789012", "IFSC": "hdfc0001234", "Account Holder Name": "Test Driver", **cells}


def test_the_loader_keeps_the_cells_that_look_right_and_names_the_ones_it_leaves_out():
    from scripts.load_driver_hiring import clean_details

    data, dropped = clean_details(_sheet_row(**{"Aadhar Number": "#N/A", "Emergency Contact Aadhar": "12345",
                                                "Driver Licenese Issue Date": "2019-03-04 00:00:00"}))

    assert (data.aadhaar_no, data.ifsc, data.account_holder, data.dl_issue_date) == ("", "HDFC0001234", "Test Driver", "2019-03-04")
    assert len(dropped) == 2 and dropped[0].startswith("Aadhar Number")


def test_the_loader_never_overwrites_details_hr_saved_in_the_web_app(client):
    from app.services.eee_taxi_mis import id_key
    from scripts.load_driver_hiring import load_details

    found = {id_key(ONE): _sheet_row()}
    with SessionLocal() as db:
        first = load_details(db, found)
        db.commit()
        again = load_details(db, found)
    assert (first["saved"], again["same"]) == (1, 1)

    headers = _headers(client)
    assert client.put(f"{API}/details", headers=headers, params={"driver": ONE}, json=DETAILS).status_code == 200
    with SessionLocal() as db:
        third = load_details(db, found)
        db.commit()
        kept = db.get(EeeTaxiDriverFile, id_key(ONE))
        assert (third["changed_here"], kept.bank_name, kept.account_holder) == (1, "HDFC Bank", "Test Driver")


def test_the_loader_puts_each_photo_of_the_folder_on_its_driver_once(client, tmp_path):
    from app.services.eee_taxi_mis import id_key
    from scripts.load_driver_hiring import load_photos, photo_index

    (tmp_path / "Driver Master_Images").mkdir()
    (tmp_path / "Driver Master_Images" / "a1.Driver Image.064516.png").write_bytes(_photo())
    (tmp_path / "Driver Master_Images" / "a1.PAN CARD Img.111111.png").write_bytes(b"not a picture")
    found = {id_key(ONE): _sheet_row(**{"Driver Image": "Driver Master_Images/a1.Driver Image.064516.png",
                                        "PAN CARD Img": "Driver Master_Images/a1.PAN CARD Img.111111.png",
                                        "Police Verification": "Driver Master_Images/a1.Police Verification.222222.jpg"})}
    photos = photo_index(str(tmp_path))

    with SessionLocal() as db:
        check = load_photos(db, found, photos, write=False)
        assert db.query(EeeTaxiDriverDoc).count() == 0
        first = load_photos(db, found, photos, write=True)
        again = load_photos(db, found, photos, write=True)

    assert (check["loaded"], first["named"], first["loaded"], first["not_in_folder"], len(first["unreadable"])) == (1, 3, 1, 1, 1)
    assert (again["loaded"], again["already"]) == (0, 1)
    headers = _headers(client)
    file = client.get(f"{API}/driver", headers=headers, params={"driver": ONE}).json()
    assert [doc["kind"] for doc in file["docs"]] == ["photo"]
    assert client.get(f"{API}/docs/{file['docs'][0]['id']}/thumb", headers=headers).status_code == 200


def test_a_document_s_small_picture_is_never_kept_by_the_browser_and_a_kind_cannot_be_on_a_file_twice(client):
    from sqlalchemy.exc import IntegrityError
    from app.services.eee_taxi_mis import id_key

    headers = _headers(client)
    doc = _add(client, headers, "pan").json()["docs"][0]

    thumb = client.get(f"{API}/docs/{doc['id']}/thumb", headers=headers)
    changed = client.put(f"{API}/docs/{doc['id']}", headers=headers, files={"file": ("pan.png", _photo("blue"), "image/png")})

    assert thumb.status_code == 200 and "no-store" in thumb.headers["cache-control"]
    assert changed.status_code == 200 and changed.json()["id"] != doc["id"]
    with SessionLocal() as db:
        db.add(EeeTaxiDriverDoc(driver_key=id_key(ONE), kind="pan"))
        with pytest.raises(IntegrityError):
            db.flush()


# ── The driver's photo outside HR: Driver master and the trip form's Driver Name list (10 Dec 2026) ──
PHOTO_API = "/api/eee-taxi/drivers/photos"


def test_the_driver_master_and_the_trip_form_carry_only_the_photo_s_id(client):
    headers = _headers(client)
    photo = _add(client, headers, "photo").json()["docs"][0]["id"]
    _add(client, headers, "aadhaar_front")

    master = client.get("/api/eee-taxi/drivers", headers=headers).json()
    lookups = client.get("/api/eee-taxi/mis/lookups", headers=headers).json()

    assert master["photos"] == {ONE: photo}   # no picture inside the master, and no other document
    by_id = {driver["truein_id"]: driver for driver in lookups["drivers"]}
    assert by_id[ONE]["photo"] == photo and by_id[LEFT]["photo"] is None


def test_a_photo_kept_as_a_pdf_is_not_offered(client):
    headers = _headers(client)
    client.post(f"{API}/docs", headers=headers, data={"driver": ONE, "kind": "photo"},
                files={"file": ("photo.pdf", b"%PDF-1.4\n%%EOF\n", "application/pdf")})

    assert client.get("/api/eee-taxi/drivers", headers=headers).json()["photos"] == {}


def test_the_photo_route_gives_out_the_driver_photo_only_and_lets_the_browser_keep_it(client):
    headers = _headers(client)
    photo = _add(client, headers, "photo").json()["docs"][0]["id"]
    aadhaar = [doc["id"] for doc in _add(client, headers, "aadhaar_front").json()["docs"] if doc["kind"] == "aadhaar_front"][0]

    small = client.get(f"{PHOTO_API}/{photo}", headers=headers)
    other = client.get(f"{PHOTO_API}/{aadhaar}", headers=headers)

    assert small.status_code == 200 and small.headers["content-type"] == "image/jpeg"
    assert small.headers["cache-control"] == "private, max-age=31536000, immutable"   # Change gives a new id
    assert other.status_code == 404 and other.content != small.content
    assert client.get(f"{PHOTO_API}/no-such-doc", headers=headers).status_code == 404


def test_a_dispatcher_without_hr_sees_the_photo_and_nothing_else_of_the_file(client):
    from app.services.eee_rights import to_permissions
    hr = _headers(client)
    photo = _add(client, hr, "photo").json()["docs"][0]["id"]
    dispatcher = _headers(client, "photo-dispatcher@test.com", to_permissions({"mis.trips": "sae"}))
    # Cash Collection picks drivers from the shared list with photos (15 Dec 2026), so its users see the photo too;
    # a user with a page that never picks a driver does not.
    stranger = _headers(client, "photo-stranger@test.com", to_permissions({"billing.invoices": "s"}))
    assert client.get(f"{PHOTO_API}/{photo}", headers=_headers(client, "photo-cashier@test.com", to_permissions({"ops.cash_collection": "s"}))).status_code == 200

    assert client.get(f"{PHOTO_API}/{photo}", headers=dispatcher).status_code == 200
    assert client.get(f"{API}/docs/{photo}/thumb", headers=dispatcher).status_code == 403   # the HR route stays HR's
    assert client.get(f"{PHOTO_API}/{photo}", headers=stranger).status_code == 403


def test_the_licence_and_emergency_contact_are_typed_on_the_file_and_kept_on_the_drivers_own_row(client):
    """The user, 26 Dec 2026: "DL, DL expiry, Emergency contact, Emergency Number, Relationship to be under our
    control". They are boxes of the hiring form, saved on the driver's row, and only a box that was sent is written."""
    headers = _headers(client)

    saved = client.put(f"{API}/details?driver={LEFT}", headers=headers, json={
        **DETAILS, "dl_number": "hr-26 2020 0001111", "dl_expiry": "2031-04-05", "emergency_contact_name": "Kin Two",
        "emergency_contact_number": "+91 90000 00009", "emergency_contact_relationship": "Brother"})
    assert saved.status_code == 200, saved.text
    driver = saved.json()["driver"]
    assert (driver["dl_number"], driver["dl_expiry"]) == ("HR2620200001111", "05/04/2031")
    assert (driver["emergency_contact_name"], driver["emergency_contact_number"], driver["emergency_contact_relationship"]) == ("Kin Two", "9000000009", "Brother")
    rows = {row["truein_id"]: row for row in client.get(API, headers=headers).json()["rows"]}
    assert rows[LEFT]["dl_number"] == "HR2620200001111"

    # A save that names none of the five leaves them; one box alone changes that box alone.
    assert client.put(f"{API}/details?driver={LEFT}", headers=headers, json=DETAILS).json()["driver"]["dl_number"] == "HR2620200001111"
    one = client.put(f"{API}/details?driver={LEFT}", headers=headers, json={**DETAILS, "emergency_contact_number": ""}).json()["driver"]
    assert (one["emergency_contact_number"], one["emergency_contact_name"], one["dl_expiry"]) == ("", "Kin Two", "05/04/2031")

    for wrong in ({"emergency_contact_number": "12345"}, {"dl_expiry": "31/02/2030"}, {"dl_number": "<b>"}):
        assert client.put(f"{API}/details?driver={LEFT}", headers=headers, json={**DETAILS, **wrong}).status_code == 422, wrong


def test_an_aadhaar_typed_as_the_govt_id_in_truein_shows_on_a_file_that_has_none(client):
    """Truein keeps one government ID a person. HR typed a driver's Aadhaar there and the hiring form showed nothing."""
    headers = _headers(client)
    with SessionLocal() as db:
        db.query(EeeTaxiDriver).filter_by(driver_id="d2").update({"id_type": "aadhaar", "id_number": "999900009999"})
        db.commit()

    file = client.get(f"{API}/driver?driver={LEFT}", headers=headers).json()
    assert file["details"]["aadhaar_no"] == "999900009999" and file["from_truein"] == ["aadhaar_no"]
    rows = {row["truein_id"]: row for row in client.get(API, headers=headers).json()["rows"]}
    assert rows[LEFT]["details_filled"] == 1 and rows[ONE]["details_filled"] == 0

    # Typed on the file, the file's own number is the one shown, and nothing is borrowed any more.
    kept = client.put(f"{API}/details?driver={LEFT}", headers=headers, json={**DETAILS, "aadhaar_no": "1111 2222 3333"}).json()
    assert kept["details"]["aadhaar_no"] == "111122223333" and kept["from_truein"] == []
