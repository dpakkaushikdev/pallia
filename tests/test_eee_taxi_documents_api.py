import io

import pytest

from tests.conftest import make_user
from fastapi.testclient import TestClient
from PIL import Image
from pypdf import PdfWriter

from app.database import SessionLocal
from app.main import app
from app.models import EeeTaxiDocumentEntry

URL = "/api/eee-taxi/documents"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as client:
        make_user("admin@test.com")
        yield client
        with SessionLocal() as db:
            for entry in db.query(EeeTaxiDocumentEntry).all():
                db.delete(entry)
            db.commit()


@pytest.fixture(scope="module")
def admin(client):
    response = client.post("/api/auth/login", json={"email": "admin@test.com", "password": "Password123"})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def create(client, admin, profile="ey", route="DS-101"):
    response = client.post(URL, json={"client_profile": profile, "route_no": route}, headers=admin)
    assert response.status_code == 200, response.text
    return response.json()


def png():
    output = io.BytesIO()
    Image.new("RGB", (40, 20), "blue").save(output, "PNG")
    return output.getvalue()


def blank_pdf():   # a one-page PDF for a document to be appended to (the documents go on before DSC signing)
    from pypdf import PdfWriter
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def upload(client, admin, entry, category="ds", data=None, name="screenshot.png"):
    return client.post(f"{URL}/{entry['id']}/files", data={"category": category},
                       files={"file": (name, data if data is not None else png(), "application/octet-stream")}, headers=admin)


def test_documents_require_eee_permission(client, admin):
    assert client.get(URL).status_code == 401
    client.post("/api/auth/register", json={"email": "document-outsider@test.com", "password": "Password123",
                "role": "user", "permissions": ["api"]}, headers=admin)
    login = client.post("/api/auth/login", json={"email": "document-outsider@test.com", "password": "Password123"}).json()
    headers = {"Authorization": f"Bearer {login['access_token']}"}
    assert client.get(URL, headers=headers).status_code == 403
    assert client.post(URL, json={"client_profile": "ey", "route_no": "DS-X"}, headers=headers).status_code == 403
    entry = create(client, admin)
    assert upload(client, headers, entry).status_code == 403


def test_client_categories_and_shared_route_number_stay_separate(client, admin):
    ey = create(client, admin)
    pwc = create(client, admin, "pwc")
    assert ey["id"] != pwc["id"]
    assert ey["categories"] == ["ds", "parking", "toll_mcd", "gps", "email_screenshot"]
    assert pwc["categories"] == ["ds", "parking", "toll_mcd", "gps"]
    assert upload(client, admin, pwc, "email_screenshot").status_code == 400
    assert upload(client, admin, pwc, "invoice").status_code == 400
    assert create(client, admin, route=" ds-101 ")["id"] == ey["id"]


@pytest.mark.parametrize("body", [{"client_profile": "tata", "route_no": "A"},
                                     {"client_profile": "ey", "route_no": " "},
                                     {"client_profile": "ey", "route_no": "A" * 65}])
def test_invalid_entry_is_rejected(client, admin, body):
    assert client.post(URL, json=body, headers=admin).status_code == 422


def test_screenshot_persists_and_duplicate_paste_is_idempotent(client, admin):
    entry = create(client, admin)
    response = upload(client, admin, entry)
    assert response.status_code == 200, response.text
    doc = response.json()["files"][0]
    assert doc["content_type"] == "image/png"
    assert "ds" not in response.json()["missing"]
    assert len(upload(client, admin, entry).json()["files"]) == 1
    reopened = client.get(f"{URL}/{entry['id']}", headers=admin).json()
    assert reopened["files"][0]["id"] == doc["id"]
    url = f"{URL}/{entry['id']}/files/{doc['id']}"
    assert client.get(url).status_code == 401
    download = client.get(url, headers=admin)
    assert download.content == png()
    assert download.headers["content-type"] == "image/png"
    assert "attachment" in download.headers["content-disposition"]
    assert "inline" in client.get(url + "?inline=true", headers=admin).headers["content-disposition"]


def test_saved_duplicate_requires_saved_entries_edit_and_draft_can_cancel(client, admin):
    entry=create(client,admin,route="DUPLICATE-CANCEL")
    uploaded=upload(client,admin,entry)
    assert client.post(f"{URL}/{entry['id']}/save",json={},headers=admin).status_code == 200
    duplicate=client.post(URL,json={"client_profile":"ey","route_no":"duplicate-cancel"},headers=admin)
    assert duplicate.status_code == 409
    assert "Duplicate entry" in duplicate.json()["detail"]
    assert "Saved document entries" in duplicate.json()["detail"]
    assert client.get(f"{URL}/{entry['id']}",headers=admin).json()["files"][0]["id"] == uploaded.json()["files"][0]["id"]
    assert client.post(f"{URL}/{entry['id']}/cancel",headers=admin).status_code == 409
    draft=create(client,admin,route="DRAFT-CANCEL")
    upload(client,admin,draft)
    assert client.post(f"{URL}/{draft['id']}/cancel",headers=admin).json()["cancelled"] == draft["id"]
    assert client.get(f"{URL}/{draft['id']}",headers=admin).status_code == 404
    audit_events=client.get(f"{URL}/{draft['id']}/audit",headers=admin).json()["events"]
    assert "cancelled" in [event["action"] for event in audit_events]


def test_attachment_cannot_be_downloaded_under_another_entry(client, admin):
    ey = create(client, admin)
    pwc = create(client, admin, "pwc")
    file_id = upload(client, admin, ey).json()["files"][0]["id"]
    url = f"{URL}/{pwc['id']}/files/{file_id}"
    assert client.get(url, headers=admin).status_code == 404
    assert client.delete(url, headers=admin).status_code == 404


def test_multiple_receipts_pdf_and_remove(client, admin):
    entry = create(client, admin, route="DS-RECEIPTS")
    output = io.BytesIO()
    writer = PdfWriter(); writer.add_blank_page(width=300, height=400); writer.write(output)
    pdf = upload(client, admin, entry, "toll_mcd", output.getvalue(), "../receipt.pdf")
    assert pdf.status_code == 200
    image = upload(client, admin, entry, "toll_mcd")
    assert image.status_code == 200
    assert len(image.json()["files"]) == 2
    assert pdf.json()["files"][0]["filename"] == "receipt.pdf"
    for file in image.json()["files"]:
        removed = client.delete(f"{URL}/{entry['id']}/files/{file['id']}", headers=admin)
        assert removed.status_code == 200
    assert "toll_mcd" in removed.json()["missing"]


def test_bad_or_oversize_files_are_rejected(client, admin):
    entry = create(client, admin)
    assert upload(client, admin, entry, data=b"<html>not an image</html>").status_code == 400
    assert upload(client, admin, entry, data=b"%PDF-broken").status_code == 400
    assert upload(client, admin, entry, data=b"x" * (4 * 1024 * 1024 + 1)).status_code == 413
    assert upload(client, admin, entry, category="unknown").status_code == 400


def test_search_filters_client_and_escapes_wildcards(client, admin):
    ey = create(client, admin, route="DS%_100")
    upload(client, admin, ey)
    assert client.post(f"{URL}/{ey['id']}/save", json={}, headers=admin).status_code == 200
    create(client, admin, "pwc", "DS%_100")
    result = client.get(URL, params={"client_profile": "ey", "search": "%_"}, headers=admin).json()
    assert result["total"] == 1
    assert result["entries"][0]["id"] == ey["id"]


def test_save_edit_and_audit(client, admin):
    entry = create(client, admin, route="SAVE-EDIT")
    assert client.post(f"{URL}/{entry['id']}/save", json={}, headers=admin).status_code == 400
    upload(client, admin, entry)
    assert client.get(URL, params={"search":"SAVE-EDIT"}, headers=admin).json()["total"] == 0
    saved = client.post(f"{URL}/{entry['id']}/save", json={}, headers=admin).json()
    assert saved["status"] == "ready" and saved["edit_protected"]
    assert upload(client, admin, entry, "gps").status_code == 200   # a saved entry is changed by the right alone
    update = {"client_profile":"ey", "route_no":"SAVE-EDIT-NEW"}
    edited=client.put(f"{URL}/{entry['id']}", json=update, headers=admin).json()
    assert edited["edited_by"] == "admin@test.com" and edited["edited_at"] and edited["status"] == "draft"
    assert client.post(f"{URL}/{entry['id']}/save", headers=admin).status_code == 200
    events=client.get(f"{URL}/{entry['id']}/audit",headers=admin).json()["events"]
    assert "edited" in [event["action"] for event in events]


def test_ten_rows_count_and_date_filters(client, admin):
    from datetime import date, datetime
    for index in range(12):
        entry=create(client, admin, "pwc", f"PAGE-{index:02}")
        upload(client, admin, entry)
        client.post(f"{URL}/{entry['id']}/save",json={},headers=admin).raise_for_status()
        with SessionLocal() as db:
            record = db.get(EeeTaxiDocumentEntry, entry["id"])
            record.document_date = date(2026, 10, 9)
            record.updated_at = datetime(2026, 10, 15, 12)
            db.commit()
    params={"search":"PAGE-","client_profile":"pwc","document_date_from":"2026-10-09","document_date_to":"2026-10-09"}
    first=client.get(URL,params=params,headers=admin).json()
    assert first["total"] == 12 and len(first["entries"]) == 10 and first["total_all"] >= 12
    second=client.get(URL,params={**params,"offset":10},headers=admin).json()
    assert len(second["entries"]) == 2
    assert not set(e["id"] for e in first["entries"]) & set(e["id"] for e in second["entries"])
    assert client.get(URL,params={**params,"document_date_to":"2026-10-08"},headers=admin).status_code == 400
    assert client.get(URL,params={"search":"PAGE-","document_date_to":"2026-10-08"},headers=admin).json()["total"] == 0


def test_invoice_document_copy_survives_bulk_cleanup(client, admin):
    import zipfile
    from datetime import date
    from app.models import EeeTaxiBatch, EeeTaxiInvoice, EeeTaxiInvoiceStatus, EeeTaxiDocumentFile
    from app.services.eee_taxi_documents import attach_documents
    from app.services.eee_taxi_pipeline import build_zip
    ey=create(client,admin,"ey","ZIP-ROUTE")
    pwc=create(client,admin,"pwc","ZIP-ROUTE")
    for entry in [ey,pwc]:
        upload(client,admin,entry)
        client.post(f"{URL}/{entry['id']}/save",json={},headers=admin).raise_for_status()
    with SessionLocal() as db:
        batch=EeeTaxiBatch(invoice_date=date(2026,10,9),start_suffix=1,client_profile="ey",created_by="admin@test.com")
        db.add(batch);db.flush()
        invoice=EeeTaxiInvoice(batch_id=batch.id,row_index=0,route_no=" zip-route ",invoice_no="EEE/001",status=EeeTaxiInvoiceStatus.DONE,pdf_data=blank_pdf(),signed_pdf_data=b"%PDF-signed-unchanged",signed_invoice_data=b"%PDF-signed-unchanged")
        db.add(invoice);db.flush();attach_documents(invoice,batch,db);db.commit()
        batch_id=batch.id
        assert db.get(EeeTaxiDocumentEntry,ey["id"]).used_revision == 1
        assert db.get(EeeTaxiDocumentEntry,pwc["id"]).used_revision == 0
    body={"ids":[ey["id"],pwc["id"]]}
    assert client.post(URL+"/bulk-delete",json=body,headers=admin).status_code == 409
    assert client.get(f"{URL}/{ey['id']}",headers=admin).status_code == 200
    deleted=client.post(URL+"/bulk-delete",json={**body,"ids":[ey["id"]]},headers=admin)
    assert deleted.status_code == 200 and deleted.json()["freed_bytes"] == len(png())
    with SessionLocal() as db:
        assert db.query(EeeTaxiDocumentFile).filter_by(entry_id=ey["id"]).count() == 0
        for with_docs in [False,True]:
            archive=zipfile.ZipFile(io.BytesIO(build_zip(batch_id,db,with_documents=with_docs)))
            [pdf_name]=archive.namelist()   # since d2673c7 the documents are pages of the signed PDF, not files beside it
            assert pdf_name == ('zip-route.pdf' if with_docs else 'zip-route_Invoice.pdf')   # the client's ZIP carries the DS number alone (23 Dec 2026)
            assert archive.read(pdf_name) == b"%PDF-signed-unchanged"   # signed bytes kept exactly, the entry's deletion notwithstanding
        db.delete(db.get(EeeTaxiBatch,batch_id));db.commit()
    assert "deleted" in [event["action"] for event in client.get(f"{URL}/{ey['id']}/audit",headers=admin).json()["events"]]


def test_document_startup_migration_keeps_old_saved_entries():
    from sqlalchemy import create_engine, inspect, text
    from app.migrations.legacy import bring_to_baseline
    engine=create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE eee_taxi_document_entries (id VARCHAR(32) PRIMARY KEY, route_no VARCHAR(64))"))
        connection.execute(text("INSERT INTO eee_taxi_document_entries VALUES ('old', 'DS-OLD')"))
        connection.execute(text("CREATE TABLE eee_taxi_invoices (id VARCHAR(32) PRIMARY KEY)"))
    bring_to_baseline(engine)
    bring_to_baseline(engine)
    with engine.connect() as connection:
        row=connection.execute(text("SELECT route_no,is_saved,edit_protected,revision,used_revision FROM eee_taxi_document_entries")).one()
        assert tuple(row) == ('DS-OLD',1,1,1,0)
        assert 'document_zip_data' in {column['name'] for column in inspect(connection).get_columns('eee_taxi_invoices')}
    engine.dispose()


def test_history_thirty_latest_all_statuses_date_filter_and_bulk_delete(client, admin):
    from datetime import date, datetime, timedelta
    from app.models import EeeTaxiDocumentFile
    from hashlib import sha256
    ids=[]
    with SessionLocal() as db:
        for index in range(32):
            entry=EeeTaxiDocumentEntry(client_profile="pwc",route_no=f"HISTORY-{index:02}",document_date=date(2026,10,9),created_by="admin@test.com",is_saved=True,edit_protected=True,updated_at=datetime(2026,10,9,6)+timedelta(minutes=index),revision=1,used_revision=1 if index%2 else 0)
            entry.files.append(EeeTaxiDocumentFile(category="ds",filename="ds.png",content_type="image/png",size=len(png()),sha256=sha256(png()).hexdigest(),data=png(),uploaded_by="admin@test.com"))
            db.add(entry);db.flush();ids.append(entry.id)
        db.commit()
    params={"search":"HISTORY-","limit":30,"document_date_from":"2026-10-09","document_date_to":"2026-10-09"}
    result=client.get(URL,params=params,headers=admin)
    assert result.status_code == 200,result.text
    data=result.json()
    assert data["total"] == 32 and data["page_size"] == 30 and len(data["entries"]) == 30
    assert data["entries"][0]["route_no"] == "HISTORY-31"
    assert {entry["status"] for entry in data["entries"]} == {"ready","used"}
    assert len(client.get(URL,params={**params,"offset":30},headers=admin).json()["entries"]) == 2
    assert client.get(URL,params={**params,"used":True},headers=admin).json()["total"] == 16
    assert client.get(URL,params={**params,"used":False},headers=admin).json()["total"] == 16
    assert client.get(URL,params={**params,"document_date_from":"2026-10-10","document_date_to":"2026-10-10"},headers=admin).json()["total"] == 0
    body={"ids":ids[-3:],"used_only":False}
    assert client.post(URL+"/bulk-delete",json=body,headers=admin).json()["deleted"] == 3
    assert client.get(URL,params=params,headers=admin).json()["total"] == 29


@pytest.mark.parametrize("has_documents", [False, True])
def test_separately_signed_invoice_and_combined_exports(client, admin, has_documents):
    import zipfile
    from datetime import date
    from pypdf import PdfReader
    from app.models import EeeTaxiBatch, EeeTaxiInvoice, EeeTaxiInvoiceStatus
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    output = io.BytesIO()
    writer.write(output)
    invoice_data = output.getvalue()
    writer.add_blank_page(width=200, height=200)
    output = io.BytesIO()
    writer.write(output)
    combined_data = output.getvalue() if has_documents else invoice_data
    with SessionLocal() as db:
        batch = EeeTaxiBatch(invoice_date=date(2026, 10, 15), start_suffix=1)
        db.add(batch)
        db.flush()
        invoice = EeeTaxiInvoice(batch_id=batch.id, row_index=0, route_no="ZIP-SIGNED",
            status=EeeTaxiInvoiceStatus.AWAITING_SIGNATURE, pdf_data=combined_data)
        db.add(invoice)
        db.commit()
        base = f"/api/eee-taxi/batch/{batch.id}"
        invoice_url = f"{base}/invoice/{invoice.id}"
    response = client.get(invoice_url + "/unsigned?invoice_only=true", headers=admin)
    assert response.status_code == 200
    assert response.headers["X-Has-Supporting-Documents"] == str(has_documents).lower()
    assert len(PdfReader(io.BytesIO(response.content)).pages) == 1
    assert client.get(invoice_url + "/unsigned", headers=admin).content == combined_data
    response = client.post(invoice_url + "/signed", headers=admin,
        files={"file": ("combined.pdf", combined_data, "application/pdf")})
    assert response.status_code == (400 if has_documents else 200)
    if not has_documents:
        with SessionLocal() as db:
            inv = db.get(EeeTaxiInvoice, invoice.id)
            inv.status = EeeTaxiInvoiceStatus.AWAITING_SIGNATURE
            db.commit()
    response = client.post(invoice_url + "/signed", headers=admin, files={
        "file": ("combined.pdf", combined_data, "application/pdf"),
        "invoice_file": ("invoice.pdf", invoice_data, "application/pdf")})
    assert response.status_code == 200, response.text
    for url, name, expected in [
        ("/download-all", "ZIP-SIGNED_Invoice.pdf", invoice_data),
        ("/download-all?with_documents=true", "ZIP-SIGNED.pdf", combined_data),
    ]:
        response = client.get(base + url, headers=admin)
        assert response.status_code == 200, response.text
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            assert archive.namelist() == [name]
            assert archive.read(name) == expected
    response = client.get(base + "/download-documents", headers=admin)
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        if not has_documents:
            assert archive.namelist() == []
            return
        reader = PdfReader(io.BytesIO(archive.read("ZIP-SIGNED_Doc.pdf")))
        assert len(reader.pages) == 1
        assert reader.pages[0].mediabox.width == 200


def test_the_ticks_alone_say_who_changes_and_who_deletes_a_saved_entry(client, admin):
    """No password (the user, 31 Dec 2026): a reader reads, Edit changes a saved entry, and only Delete deletes."""
    entry = create(client, admin, route="TICKS-ONLY")
    upload(client, admin, entry)
    client.post(f"{URL}/{entry['id']}/save", headers=admin).raise_for_status()
    file_id = client.get(f"{URL}/{entry['id']}", headers=admin).json()["files"][0]["id"]
    who = {}
    for name, ticks in (("reader", "s"), ("editor", "se"), ("deleter", "sd")):
        email = make_user(f"docs-{name}@test.com", role="user", permissions=["eee_taxi", f"r:billing.documents={ticks}"])
        token = client.post("/api/auth/login", json={"email": email, "password": "Password123"}).json()["access_token"]
        who[name] = {"Authorization": f"Bearer {token}"}
    change = {"client_profile": "ey", "route_no": "TICKS-ONLY", "document_date": "2026-12-30"}
    codes = {name: (client.get(f"{URL}/{entry['id']}", headers=h).status_code, client.put(f"{URL}/{entry['id']}", json=change, headers=h).status_code)
             for name, h in who.items()}
    assert codes == {"reader": (200, 403), "editor": (200, 200), "deleter": (200, 403)}
    for name in ("reader", "editor"):
        assert client.delete(f"{URL}/{entry['id']}/files/{file_id}", headers=who[name]).status_code == 403
        assert client.post(f"{URL}/bulk-delete", json={"ids": [entry["id"]], "used_only": False}, headers=who[name]).status_code == 403
    assert client.delete(f"{URL}/{entry['id']}/files/{file_id}", headers=who["deleter"]).status_code == 200
    assert client.post(f"{URL}/bulk-delete", json={"ids": [entry["id"]], "used_only": False}, headers=who["deleter"]).json()["deleted"] == 1
