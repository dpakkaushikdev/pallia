import io
import zipfile
from datetime import date

from pypdf import PdfReader, PdfWriter
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import Base
from app.models import EeeTaxiBatch, EeeTaxiInvoice, EeeTaxiInvoiceStatus
from app.services.eee_taxi_pipeline import build_documents_zip, build_zip


def test_zip_exports_use_ds_number_and_preserve_pdf_content():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.add_blank_page(width=200, height=200)
    output = io.BytesIO()
    writer.write(output)
    signed_data = output.getvalue()
    invoice_writer = PdfWriter()
    invoice_writer.add_blank_page(width=100, height=100)
    invoice_output = io.BytesIO()
    invoice_writer.write(invoice_output)
    invoice_data = invoice_output.getvalue()
    with Session(engine) as db:
        batch = EeeTaxiBatch(invoice_date=date(2026, 10, 14), start_suffix=1428)
        db.add(batch)
        db.flush()
        db.add(EeeTaxiInvoice(
            batch_id=batch.id, row_index=0, route_no=" DS-12345 ",
            invoice_no="DL/HO/26-27/1428", status=EeeTaxiInvoiceStatus.DONE,
            signed_pdf_path="old-invoice-name_signed.pdf", signed_pdf_data=signed_data,
            signed_invoice_data=invoice_data,
        ))
        db.flush()
        # The ZIP with documents is the client's: its PDF is the DS number alone (the user, 23 Dec 2026:
        # "client need this only '051226-NCR-0111', remove '_combined'"); invoices-only keeps "_Invoice".
        for combined, name in [(False, "DS-12345_Invoice.pdf"), (True, "DS-12345.pdf")]:
            with zipfile.ZipFile(io.BytesIO(build_zip(batch.id, db, with_documents=combined))) as archive:
                assert archive.namelist() == [name]
                assert archive.read(archive.namelist()[0]) == (signed_data if combined else invoice_data)
                assert len(PdfReader(io.BytesIO(archive.read(archive.namelist()[0]))).pages) == (2 if combined else 1)
        with zipfile.ZipFile(io.BytesIO(build_documents_zip(batch.id, db))) as archive:
            assert archive.namelist() == ["DS-12345_Doc.pdf"]
            documents = PdfReader(io.BytesIO(archive.read("DS-12345_Doc.pdf")))
            assert len(documents.pages) == 1
            assert documents.pages[0].mediabox.width == 200
    engine.dispose()


def test_the_same_ds_number_twice_in_a_batch_does_not_overwrite_itself_in_the_zip():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    output = io.BytesIO()
    writer.write(output)
    data = output.getvalue()
    with Session(engine) as db:
        batch = EeeTaxiBatch(invoice_date=date(2026, 12, 23), start_suffix=1700)
        db.add(batch)
        db.flush()
        for n in range(2):
            db.add(EeeTaxiInvoice(batch_id=batch.id, row_index=n, route_no="DEL-GUR-5126-S7NB", invoice_no=f"DL/HO/26-27/{1700 + n}",
                                  status=EeeTaxiInvoiceStatus.DONE, signed_pdf_data=data, signed_invoice_data=data))
        db.flush()
        with zipfile.ZipFile(io.BytesIO(build_zip(batch.id, db, with_documents=True))) as archive:
            assert archive.namelist() == ["DEL-GUR-5126-S7NB.pdf", "DEL-GUR-5126-S7NB-2.pdf"]
    engine.dispose()


def test_legacy_combined_pdf_requires_resigning_for_invoice_only():
    import pytest
    from app.services.eee_taxi_pipeline import invoice_only_signed_bytes, invoice_page_bytes
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    output = io.BytesIO()
    writer.write(output)
    data = output.getvalue()
    inv = EeeTaxiInvoice(signed_pdf_data=data)
    assert invoice_only_signed_bytes(inv) == data
    assert invoice_page_bytes(data) == data
    writer.add_blank_page(width=200, height=200)
    output = io.BytesIO()
    writer.write(output)
    inv.signed_pdf_data = output.getvalue()
    with pytest.raises(ValueError, match="Regenerate and sign"):
        invoice_only_signed_bytes(inv)
    assert len(PdfReader(io.BytesIO(invoice_page_bytes(inv.signed_pdf_data))).pages) == 1
