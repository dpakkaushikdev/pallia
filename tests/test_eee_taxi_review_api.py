"""Review before numbering: preview, removed trips, no gaps, no duplicate numbers, admin delete."""
from __future__ import annotations

import pytest

from tests.conftest import make_user
from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.main import app  # conftest.py points DATABASE_URL at a temp DB first
from app.models import EeeTaxiBatch, EeeTaxiCostCentre, EeeTaxiInvoice, User, UserRole
from app.services.auth import get_password_hash
from tests.test_eee_taxi_tally_api import HEADER, P2P_UNMAPPED_CAR, RENTAL

CSV = (HEADER + RENTAL + P2P_UNMAPPED_CAR).encode()


def _clear() -> None:
    with SessionLocal() as db:
        db.query(EeeTaxiInvoice).delete()
        db.query(EeeTaxiBatch).delete()
        db.query(EeeTaxiCostCentre).delete()
        db.commit()


def _login(client: TestClient, email: str, password: str = "Password123") -> dict:
    make_user(email, password, role="user")
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.fixture()
def client():
    with TestClient(app) as c:
        _clear()
        with SessionLocal() as db:
            db.add(EeeTaxiCostCentre(vehicle_no="HR55BB4906", cost_centre="HR55BB4906"))
            db.commit()
        yield c
        _clear()


@pytest.fixture()
def admin(client):
    headers = _login(client, "admin@test.com")
    with SessionLocal() as db:
        db.query(User).filter(User.email == "admin@test.com").update({User.role: UserRole.ADMIN})
        db.commit()
    return headers


def _files(extra: dict | None = None) -> tuple[dict, dict]:
    data = {"invoice_date": "2026-10-05", "start_suffix": "1388", "sign_mode": "dummy", **(extra or {})}
    return {"csv_file": ("trips.csv", CSV, "text/csv")}, data


def test_preview_shows_breakdown_and_warnings(client, admin):
    resp = client.post("/api/eee-taxi/preview", files={"csv_file": ("trips.csv", CSV, "text/csv")}, headers=admin)
    assert resp.status_code == 200, resp.text
    rental, p2p = resp.json()["rows"]
    assert rental["route_no"] == "GGN-0QRT" and rental["warnings"] == []
    assert float(rental["total"]) == float(rental["fare"]) + float(rental["toll"]) + float(rental["gst"])
    assert any("HR55AX1267 has no Tally cost centre" in w for w in p2p["warnings"])


def test_missing_header_is_named_on_preview(client, admin):
    bad = HEADER.replace("Guest Name,", "") + RENTAL
    resp = client.post("/api/eee-taxi/preview", files={"csv_file": ("t.csv", bad.encode(), "text/csv")}, headers=admin)
    assert resp.status_code == 400
    assert "Guest Name" in resp.json()["detail"]


def test_removed_trip_leaves_no_gap_in_numbers(client, admin):
    files, data = _files({"exclude_rows": "0"})
    resp = client.post("/api/eee-taxi/batch", files=files, data=data, headers=admin)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["total_rows"] == 1
    assert body["first_invoice"] == body["last_invoice"] == "DL/HO/26-27/1388"

    gen = client.post(f"/api/eee-taxi/batch/{body['batch_id']}/generate-next", headers=admin)
    assert gen.status_code == 200, gen.text
    with SessionLocal() as db:
        [inv] = db.query(EeeTaxiInvoice).all()
        # Row 1 of the CSV, but the first kept trip, so it takes the first number.
        assert (inv.row_index, inv.seq, inv.invoice_no, inv.route_no) == (1, 0, "DL/HO/26-27/1388", "GGN-OYFS")


def test_numbers_already_used_are_refused(client, admin):
    files, data = _files()
    first = client.post("/api/eee-taxi/batch", files=files, data=data, headers=admin).json()
    client.post(f"/api/eee-taxi/batch/{first['batch_id']}/generate-next", headers=admin)

    files, data = _files()
    resp = client.post("/api/eee-taxi/batch", files=files, data=data, headers=admin)
    assert resp.status_code == 409
    assert "DL/HO/26-27/1388" in resp.json()["detail"]


def test_only_admin_can_delete_an_invoice(client, admin):
    files, data = _files({"exclude_rows": "1"})
    batch = client.post("/api/eee-taxi/batch", files=files, data=data, headers=admin).json()
    with SessionLocal() as db:
        [inv] = db.query(EeeTaxiInvoice).all()
        inv_id = inv.id

    with SessionLocal() as db:
        if not db.query(User).filter(User.email == "clerk@test.com").first():
            db.add(User(email="clerk@test.com", hashed_password=get_password_hash("Password123"),
                        role=UserRole.USER, is_active=True, permissions=["eee_taxi"]))
            db.commit()
    regular = _login(client, "clerk@test.com")
    assert client.delete(f"/api/eee-taxi/tally/invoices/{inv_id}", headers=regular).status_code == 403

    assert client.delete(f"/api/eee-taxi/tally/invoices/{inv_id}", headers=admin).status_code == 200
    with SessionLocal() as db:
        assert db.get(EeeTaxiInvoice, inv_id) is None
        assert db.get(EeeTaxiBatch, batch["batch_id"]) is None  # last invoice gone, so the batch goes too


@pytest.mark.parametrize("extension", ["csv", "xlsx"])
def test_upload_review_document_availability_is_optional_and_client_specific(client, admin, extension):
    import csv
    import io
    from PIL import Image
    from openpyxl import Workbook
    from app.models import EeeTaxiDocumentEntry
    image=io.BytesIO()
    Image.new("RGB",(10,10),"blue").save(image,"PNG")
    document_ids=[]
    def document(profile,route,saved=True):
        created=client.post("/api/eee-taxi/documents",json={"client_profile":profile,"route_no":route},headers=admin)
        assert created.status_code == 200,created.text
        entry_id=created.json()["id"];document_ids.append(entry_id)
        assert client.post(f"/api/eee-taxi/documents/{entry_id}/files",data={"category":"ds"},files={"file":("ds.png",image.getvalue(),"image/png")},headers=admin).status_code == 200
        if saved:
            assert client.post(f"/api/eee-taxi/documents/{entry_id}/save",json={},headers=admin).status_code == 200
        return entry_id
    upload_bytes=CSV
    if extension == "xlsx":
        workbook=Workbook()
        for row in csv.reader(io.StringIO(CSV.decode())):
            workbook.active.append(row)
        buffer=io.BytesIO();workbook.save(buffer);upload_bytes=buffer.getvalue()
    def preview():
        response=client.post("/api/eee-taxi/preview",files={"csv_file":("trips."+extension,upload_bytes)},headers=admin)
        assert response.status_code == 200,response.text
        return response.json()["rows"]
    try:
        # No source documents: calculate and the full review still succeed.
        calculated=client.post("/api/eee-taxi/calculate",files={"csv_file":("trips."+extension,upload_bytes)},headers=admin)
        assert calculated.status_code == 200,calculated.text
        baseline=preview()
        assert [row["document_status"] for row in baseline] == ["NA","NA"]
        assert baseline[0]["missing_documents"] == ["DS","Parking","Toll / MCD","GPS"]
        assert baseline[1]["missing_documents"] == []
        document("pwc"," ggn-0qrt ")
        document("ey","GGN-OYFS")
        document("pwc","GGN-OYFS",saved=False)
        rows=preview()
        assert rows[0]["document_status"] == "Available" and rows[0]["document_count"] == 1
        assert rows[0]["missing_documents"] == ["Parking","Toll / MCD","GPS"]
        assert rows[1]["document_status"] == "NA" and rows[1]["document_count"] == 0
        assert rows[0]["warnings"] == baseline[0]["warnings"]
        assert rows[1]["warnings"] == baseline[1]["warnings"]
        # Generate the NA row too: documents never become a prerequisite.
        batch=client.post("/api/eee-taxi/batch",files={"csv_file":("trips."+extension,upload_bytes)},data={"invoice_date":"2026-10-09","start_suffix":"1550","sign_mode":"dummy","exclude_rows":"0"},headers=admin)
        assert batch.status_code == 200,batch.text
        generated=client.post(f"/api/eee-taxi/batch/{batch.json()['batch_id']}/generate-next",headers=admin)
        assert generated.status_code == 200 and generated.json()["generated"]["status"] == "done",generated.text
    finally:
        with SessionLocal() as db:
            for entry_id in document_ids:
                entry=db.get(EeeTaxiDocumentEntry,entry_id)
                if entry is not None: db.delete(entry)
            db.commit()


def test_numbers_of_a_batch_not_yet_generated_are_refused(client, admin):
    files, data = _files()
    assert client.post("/api/eee-taxi/batch", files=files, data=data, headers=admin).status_code == 200

    files, data = _files()
    resp = client.post("/api/eee-taxi/batch", files=files, data=data, headers=admin)
    assert resp.status_code == 409
    assert "DL/HO/26-27/1388" in resp.json()["detail"]


def test_invoice_cut_off_while_generating_is_generated_again(client, admin):
    from datetime import datetime, timedelta
    from app.models import EeeTaxiInvoiceStatus
    files, data = _files({"exclude_rows": "1"})
    batch_id = client.post("/api/eee-taxi/batch", files=files, data=data, headers=admin).json()["batch_id"]
    with SessionLocal() as db:
        inv = db.query(EeeTaxiInvoice).filter(EeeTaxiInvoice.batch_id == batch_id).one()
        inv.status = EeeTaxiInvoiceStatus.GENERATING
        inv.generating_at = datetime.utcnow()
        db.query(EeeTaxiBatch).filter(EeeTaxiBatch.id == batch_id).update({"status": "PROCESSING"})
        db.commit()

    # Still inside the time a request may take: left alone.
    assert client.post(f"/api/eee-taxi/batch/{batch_id}/generate-next", headers=admin).json()["generated"] is None
    with SessionLocal() as db:
        inv = db.query(EeeTaxiInvoice).filter(EeeTaxiInvoice.batch_id == batch_id).one()
        assert inv.status == EeeTaxiInvoiceStatus.GENERATING
        inv.generating_at = datetime.utcnow() - timedelta(minutes=30)
        db.commit()

    # The batch page puts it back to pending, so the browser asks for it again.
    shown = client.get(f"/api/eee-taxi/batch/{batch_id}", headers=admin).json()
    assert [i["status"] for i in shown["invoices"]] == ["pending"]
    done = client.post(f"/api/eee-taxi/batch/{batch_id}/generate-next", headers=admin).json()
    assert done["generated"]["status"] == "done"


def test_a_fare_changed_in_the_calculated_csv_is_billed_and_an_unchanged_file_changes_nothing(client, admin):
    """Until 31 Dec 2026 the PWC file had no Row column, so the re-upload found no trip and every edit was dropped
    without a word. The column is the fare with Toll/MCD in it, and the invoice adds the toll itself."""
    import csv as csv_module
    import io

    def review(calc: bytes | None = None):
        files = {"csv_file": ("trips.csv", CSV, "text/csv")}
        if calc is not None:
            files["calc_csv"] = ("calc.csv", calc, "text/csv")
        return client.post("/api/eee-taxi/preview", files=files, headers=admin)

    before = review().json()["rows"]
    made = client.post("/api/eee-taxi/calculate", files={"csv_file": ("trips.csv", CSV, "text/csv")}, headers=admin)
    assert made.status_code == 200, made.text
    lines = list(csv_module.reader(io.StringIO(made.content.decode("utf-8-sig"))))
    head = lines[0]
    assert "Row" in head
    same = review(made.content)
    assert same.status_code == 200 and same.json()["rows"] == before            # uploaded as downloaded: nothing moves

    fare_at = head.index("Calc_Trip_Fare")
    lines[1][fare_at] = str(float(lines[1][fare_at]) + 200)                      # the first trip, 200 more
    out = io.StringIO()
    csv_module.writer(out, lineterminator="\r\n").writerows(lines)
    after = review(out.getvalue().encode("utf-8-sig")).json()["rows"]
    assert float(after[0]["fare"]) == float(before[0]["fare"]) + 200
    assert float(after[0]["toll"]) == float(before[0]["toll"])                   # the toll is not counted a second time
    assert float(after[0]["total"]) == float(after[0]["fare"]) + float(after[0]["toll"]) + float(after[0]["gst"])
    assert after[1] == before[1]                                                 # the trip nobody touched

    # A file that is not the calculated CSV is refused in words, where it used to be taken and ignored.
    stray = review(CSV)
    assert stray.status_code == 400 and "Download the calculated CSV again" in stray.json()["detail"]
