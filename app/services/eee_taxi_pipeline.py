"""EEE-Taxi invoice generation + DSC signing, driven one invoice at a time.

Nothing here runs in a background thread. On a serverless host the function
instance is suspended as soon as the HTTP response is sent, so a thread
started during a request stops getting CPU and the batch silently stalls.
The browser therefore drives the work, one short request per step:

  1. POST /batch                      -> create the batch + one row per invoice
                                         (status 'pending'), store the inputs.
  2. POST /batch/{id}/generate-next   -> generate ONE invoice PDF.
       sign_mode 'dummy' : stamp a placeholder here        -> 'done'
       sign_mode 'usb'   : store the unsigned PDF + box    -> 'awaiting_signature'
  3. For each awaiting invoice the browser has PalliaSignHelper.exe sign it
     with the USB token and uploads the result, so the PIN and the token stay
     on the user's PC.

Each generate-next call rebuilds the row it needs from the CSV stored on the
batch, because consecutive requests may land on different instances and
nothing can be kept in memory between them.

PDFs live in file storage for the same reason: a serverless disk is
per-instance and ephemeral. File paths are only a fallback for local runs.
"""
from __future__ import annotations

import io
import re
import zipfile
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from loguru import logger
from sqlalchemy.orm import Session

from app.config import settings
from app.models import EeeTaxiBatch, EeeTaxiBatchStatus, EeeTaxiInvoice, EeeTaxiInvoiceStatus
from app.services import file_store
from app.services.eee_taxi_files import invoice_file, set_invoice_file
from app.services.eee_taxi_clients import UnknownClientError, is_local, lookup_client
from app.services.eee_taxi_csv import EeeTaxiRow, financial_year, parse_eee_taxi_csv
from app.services.eee_taxi_fare_check import apply_card_fares
from app.services.eee_taxi_pdf import InvoiceContext, compute_tax, generate_eee_taxi_invoice_pdf
from app.services.eee_taxi_rates import RateCard
from app.services.eee_taxi_rental_calc import (
    apply_fare_overrides,
    calculate_rental_fare,
    parse_calc_csv,
)
from app.services.eee_taxi_signer import _find_signature_box, sign_eee_taxi_pdf_dummy
from app.services.eee_taxi_profiles import restore_rates, invoice_number
from app.services.eee_taxi_client_master import restore_client_master
from app.services.ey_rates import EyRateCard
from app.services.ey_csv import parse_ey_csv
from app.services.ey_fares import apply_ey_fares, parse_ey_overrides, fare_description
from app.services.ey_pdf import generate_ey_pdf
from app.services.eee_taxi_vehicles import vehicle_make_map, vehicle_display_name
from app.services.eee_taxi_cost_centres import get_cost_centre_state, normalize_vehicle_no
from app.utils.clock import utcnow


# ── PDF byte helpers ──────────────────────────────────────────────────────────

def unsigned_pdf_bytes(inv: EeeTaxiInvoice) -> bytes | None:
    """Unsigned PDF from storage, falling back to the file on disk."""
    data = invoice_file(inv, "pdf")
    if data:
        return data
    if inv.pdf_path and Path(inv.pdf_path).exists():
        return Path(inv.pdf_path).read_bytes()
    return None


def signed_pdf_bytes(inv: EeeTaxiInvoice) -> bytes | None:
    """Signed PDF from storage, falling back to the file on disk."""
    data = invoice_file(inv, "signed_pdf")
    if data:
        return data
    if inv.signed_pdf_path and Path(inv.signed_pdf_path).exists():
        return Path(inv.signed_pdf_path).read_bytes()
    return None


def has_signed_pdf(inv: EeeTaxiInvoice) -> bool:
    """Answered without reading the PDF: an invoice is only 'done' once its signed copy is saved."""
    return inv.status == EeeTaxiInvoiceStatus.DONE or bool(inv.signed_pdf_key) or bool(
        inv.signed_pdf_path and Path(inv.signed_pdf_path).exists()
    )


def invoice_page_bytes(data: bytes) -> bytes:
    """Extract the unsigned invoice before signing; never use on signed PDFs."""
    from pypdf import PdfReader, PdfWriter
    reader = PdfReader(io.BytesIO(data))
    if len(reader.pages) == 1:
        return data
    writer = PdfWriter()
    writer.add_page(reader.pages[0])
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def invoice_only_signed_bytes(inv: EeeTaxiInvoice) -> bytes | None:
    from pypdf import PdfReader
    invoice_only = invoice_file(inv, "signed_invoice")
    if invoice_only:
        return invoice_only
    data = signed_pdf_bytes(inv)
    if data and len(PdfReader(io.BytesIO(data)).pages) > 1:
        raise ValueError(
            f"Invoice {inv.invoice_no or inv.id} was signed with supporting pages. "
            "Regenerate and sign it again to download a separately signed invoice-only PDF."
        )
    return data


def signed_filename(inv: EeeTaxiInvoice) -> str:
    if inv.signed_pdf_path:
        return Path(inv.signed_pdf_path).name
    if inv.pdf_path:
        return f"{Path(inv.pdf_path).stem}_signed.pdf"
    safe = (inv.invoice_no or inv.id).replace("/", "-")
    return f"{safe}_signed.pdf"


def finalize_batch_status(batch: EeeTaxiBatch, db: Session) -> EeeTaxiBatchStatus:
    """Derive the batch status from its invoices and persist it.

    Called when the generation thread finishes and after every signed-PDF
    upload, so the batch flips to completed/partial as soon as the browser
    has signed the last invoice.
    """
    statuses = [status for (status,) in
                db.query(EeeTaxiInvoice.status).filter(EeeTaxiInvoice.batch_id == batch.id)]

    if any(s in (EeeTaxiInvoiceStatus.PENDING, EeeTaxiInvoiceStatus.GENERATING) for s in statuses):
        status = EeeTaxiBatchStatus.PROCESSING
    elif any(s == EeeTaxiInvoiceStatus.AWAITING_SIGNATURE for s in statuses):
        status = EeeTaxiBatchStatus.AWAITING_SIGNATURE
    else:
        done   = sum(1 for s in statuses if s == EeeTaxiInvoiceStatus.DONE)
        failed = sum(1 for s in statuses if s == EeeTaxiInvoiceStatus.FAILED)
        if failed == 0:
            status = EeeTaxiBatchStatus.COMPLETED
        elif done == 0:
            status = EeeTaxiBatchStatus.FAILED
        else:
            status = EeeTaxiBatchStatus.PARTIAL

    batch.status = status
    db.commit()
    return status


# ── Per-invoice generation ────────────────────────────────────────────────────

def batch_rates(batch: EeeTaxiBatch) -> RateCard:
    """The rate card snapshot taken when the batch started."""
    return restore_rates(batch)


def batch_rows(batch: EeeTaxiBatch, rates: RateCard) -> list[EeeTaxiRow]:
    """Rebuild the parsed, fare-adjusted rows for *batch* from its stored CSV.

    Deterministic: same CSV, same stored overrides and same rate-card snapshot
    give the same rows every time, so it does not matter which request or which
    instance asks for them.
    """
    if not batch.csv_data:
        raise RuntimeError("Batch has no stored CSV; it cannot be generated.")

    if isinstance(rates, EyRateCard):
        clients = restore_client_master(batch.client_master_snapshot, batch.client_profile or "pwc")
        _, rows = parse_ey_csv(bytes(batch.csv_data), rates, clients)
        overrides = parse_ey_overrides(bytes(batch.calc_csv_data), rows) if batch.calc_csv_data else {}
        return apply_ey_fares(rows, rates, overrides)

    clients = restore_client_master(batch.client_master_snapshot, batch.client_profile or "pwc")
    _, rows = parse_eee_taxi_csv(bytes(batch.csv_data), rates, client_master=clients)

    card_rows = set(batch.card_fare_rows or [])
    if card_rows:
        rows = apply_card_fares(rows, card_rows, rates)

    overrides: dict = {}
    if batch.calc_csv_data:
        overrides = parse_calc_csv(bytes(batch.calc_csv_data))
    rows = apply_fare_overrides(rows, overrides, rates)
    return rows


def build_invoice_pdf(
    row: EeeTaxiRow,
    invoice_no: str,
    invoice_date: date,
    rates: RateCard,
    output_dir: Path,
    client_master=None,
    cost_centres=None,
    vehicle_master=None,
) -> tuple[Path, tuple[float, float, float, float]]:
    """Render one invoice PDF and return its path and signature box."""
    if row.client_profile == "ey":
        path = output_dir / (invoice_no.replace("/", "-") + ".pdf")
        master = vehicle_make_map() if vehicle_master is None else vehicle_master
        model = master.get(normalize_vehicle_no(row.car_no), "")
        generate_ey_pdf(row, invoice_no, invoice_date, fare_description(row, rates), path,
                        client_master, vehicle_model=model)
        return path, _find_signature_box(path)
    client_gstin = row.client_gstin.strip().upper()
    try:
        buyer = lookup_client(client_gstin, client_master)
    except UnknownClientError as exc:
        raise RuntimeError(str(exc)) from exc

    local = is_local(client_gstin)
    taxable = row.tax_base + row.parking   # GST applies to trip fare + toll
    cgst, sgst, igst = compute_tax(taxable, local)
    total = row.total_amount
    if total == Decimal("0"):
        total = taxable + cgst + sgst + igst

    # Build rental breakdown for invoice particulars
    rental_kwargs: dict = {}
    if row.booking_type == "rental":
        fr = calculate_rental_fare(row, rates)
        rental_kwargs = dict(
            is_rental=True,
            rental_base_label=f"{fr.base_hours}/{fr.base_kms}",
            rental_base_fare=Decimal(str(fr.effective_package)),
            extra_hrs=fr.extra_time_hours,
            extra_hrs_charge=fr.extra_time_charge,
            extra_km_count=fr.extra_km,
            extra_km_charge_val=fr.extra_km_charge,
            night_charge_val=fr.night_charge,
            extra_hr_rate=rates.extra_hour_rate,
            extra_km_rate=rates.extra_km_rate,
            night_window_label=rates.night_label,
        )

    ctx = InvoiceContext(
        invoice_no=invoice_no,
        invoice_date=invoice_date,
        trip_date=row.trip_date,
        is_local=local,
        buyer=buyer,
        car_no=vehicle_display_name(row.car_no, vehicle_master),
        route_no=row.route_no,
        guest_name=row.guest_name,
        pickup_location=row.pickup_location,
        drop_location=row.drop_location,
        trip_fare=row.trip_fare,
        parking=row.parking,
        tax_base=row.tax_base,
        cgst=cgst,
        sgst=sgst,
        igst=igst,
        total_amount=total,
        **rental_kwargs,
    )

    safe_name = row.route_no.strip().replace("/", "-").replace("\\", "-") or invoice_no.replace("/", "-")
    pdf_path = output_dir / f"{safe_name}.pdf"
    pdf_path, sig_box = generate_eee_taxi_invoice_pdf(ctx, pdf_path)
    if sig_box is None:
        # Locate the footer signature zone here (pypdf only) so the local
        # helper stamps the right place; its own finder only knows the
        # Pallia Trans layout.
        sig_box = _find_signature_box(pdf_path)
    return pdf_path, sig_box


# A request that is cut off mid-way (serverless time limit) never reaches its
# error handler, so its invoice would stay "generating" for good. Longer than
# any request can run, so a row still being worked on is never taken twice.
STUCK_GENERATING_AFTER = timedelta(minutes=6)


def release_stuck_invoices(batch_id: str, db: Session) -> int:
    """Put invoices whose generation was interrupted back to pending."""
    cutoff = utcnow() - STUCK_GENERATING_AFTER
    released = (
        db.query(EeeTaxiInvoice)
        .filter(
            EeeTaxiInvoice.batch_id == batch_id,
            EeeTaxiInvoice.status == EeeTaxiInvoiceStatus.GENERATING,
            (EeeTaxiInvoice.generating_at.is_(None)) | (EeeTaxiInvoice.generating_at < cutoff),
        )
        .update({EeeTaxiInvoice.status: EeeTaxiInvoiceStatus.PENDING}, synchronize_session=False)
    )
    if released:
        db.commit()
        logger.warning("Batch {}: {} interrupted invoice(s) put back to pending.", batch_id, released)
    return released


def _claim_next_invoice(batch_id: str, db: Session) -> EeeTaxiInvoice | None:
    """Mark the next pending invoice as generating; only one request can win a row."""
    for _ in range(5):
        candidate = (
            db.query(EeeTaxiInvoice)
            .filter(
                EeeTaxiInvoice.batch_id == batch_id,
                EeeTaxiInvoice.status == EeeTaxiInvoiceStatus.PENDING,
            )
            .order_by(EeeTaxiInvoice.row_index)
            .first()
        )
        if candidate is None:
            return None
        claimed = (
            db.query(EeeTaxiInvoice)
            .filter(
                EeeTaxiInvoice.id == candidate.id,
                EeeTaxiInvoice.status == EeeTaxiInvoiceStatus.PENDING,
            )
            .update(
                {EeeTaxiInvoice.status: EeeTaxiInvoiceStatus.GENERATING,
                 EeeTaxiInvoice.generating_at: utcnow()},
                synchronize_session=False,
            )
        )
        db.commit()
        if claimed:
            db.refresh(candidate)
            return candidate
    return None


def generate_next_invoice(batch_id: str, db: Session) -> dict:
    """Generate the next pending invoice of a batch. Returns a progress dict.

    One invoice per call keeps every request short, so no serverless timeout
    and no reliance on work continuing after the response.
    """
    batch = db.get(EeeTaxiBatch, batch_id)
    if batch is None:
        raise LookupError("Batch not found.")

    release_stuck_invoices(batch_id, db)
    inv_rec = _claim_next_invoice(batch_id, db)
    if inv_rec is None:
        status = finalize_batch_status(batch, db)
        return {"generated": None, "remaining": 0, "batch_status": status}

    if batch.status == EeeTaxiBatchStatus.PENDING:
        batch.status = EeeTaxiBatchStatus.PROCESSING
        db.commit()

    sign_mode  = batch.sign_mode or "usb"
    invoice_no = invoice_number(
        financial_year(batch.invoice_date),
        batch.start_suffix + (inv_rec.seq if inv_rec.seq is not None else inv_rec.row_index),
        batch.client_profile or "pwc",
    )
    inv_rec.invoice_no = invoice_no
    db.commit()

    stale_keys: list[str] = []
    try:
        rates = batch_rates(batch)
        rows  = batch_rows(batch, rates)
        row   = next((r for r in rows if r.row_index == inv_rec.row_index), None)
        if row is None:
            raise RuntimeError(f"Row {inv_rec.row_index} is no longer present in the stored CSV.")

        output_dir = Path(settings.eee_taxi_output_dir) / batch_id
        output_dir.mkdir(parents=True, exist_ok=True)

        pdf_path, sig_box = build_invoice_pdf(
            row, invoice_no, batch.invoice_date, rates, output_dir,
            restore_client_master(batch.client_master_snapshot, batch.client_profile or "pwc"),
            {c.vehicle_no: c.cost_centre for c in get_cost_centre_state(db).rows},
            vehicle_make_map(db),
        )

        inv_rec.booking_type = row.booking_type
        inv_rec.pdf_path     = str(pdf_path)
        inv_rec.sig_box      = [float(v) for v in sig_box] if sig_box else None
        from app.services.eee_taxi_documents import attach_documents
        # The PDF is held on the row only while the pages are put together;
        # no_autoflush keeps those working bytes from being written to the
        # database before they go to file storage.
        with db.no_autoflush:
            inv_rec.pdf_data = pdf_path.read_bytes()
            attach_documents(inv_rec, batch, db)
            # Append supporting pages before either local dummy stamping or the
            # user's USB DSC signature. This keeps the signature over every page.
            pdf_bytes = inv_rec.pdf_data
            inv_rec.pdf_data = None
            pdf_path.write_bytes(pdf_bytes)

            if sign_mode == "dummy":
                invoice_path = output_dir / f"{pdf_path.stem}_invoice.pdf"
                invoice_path.write_bytes(invoice_page_bytes(pdf_bytes))
                stale_keys += set_invoice_file(
                    inv_rec, "signed_invoice", sign_eee_taxi_pdf_dummy(invoice_path, sig_box=sig_box).read_bytes())
                signed_path = sign_eee_taxi_pdf_dummy(pdf_path, sig_box=sig_box)
                inv_rec.signed_pdf_path = str(signed_path)
                stale_keys += set_invoice_file(inv_rec, "signed_pdf", signed_path.read_bytes())
                stale_keys += set_invoice_file(inv_rec, "pdf", None)   # signed copy supersedes it
                inv_rec.status = EeeTaxiInvoiceStatus.DONE
                logger.info("Batch {}: invoice {} done (dummy signature).", batch_id, invoice_no)
            else:
                stale_keys += set_invoice_file(inv_rec, "pdf", pdf_bytes)
                inv_rec.status = EeeTaxiInvoiceStatus.AWAITING_SIGNATURE
                logger.info("Batch {}: invoice {} generated, awaiting USB signature.", batch_id, invoice_no)
        db.commit()
        file_store.delete(stale_keys)

    except Exception as exc:
        db.rollback()
        inv_rec = db.get(EeeTaxiInvoice, inv_rec.id)
        if inv_rec is not None:
            inv_rec.status        = EeeTaxiInvoiceStatus.FAILED
            inv_rec.error_message = str(exc)[:1000]
            db.commit()
        logger.error("Batch {}: row {} failed: {}", batch_id, invoice_no, exc)

    remaining = (
        db.query(EeeTaxiInvoice)
        .filter(
            EeeTaxiInvoice.batch_id == batch_id,
            EeeTaxiInvoice.status == EeeTaxiInvoiceStatus.PENDING,
        )
        .count()
    )
    batch  = db.get(EeeTaxiBatch, batch_id)
    status = finalize_batch_status(batch, db)
    return {
        "generated":    {"id": inv_rec.id, "invoice_no": invoice_no, "status": inv_rec.status}
                        if inv_rec is not None else None,
        "remaining":    remaining,
        "batch_status": status,
    }


def archive_pdf_filename(inv: EeeTaxiInvoice, suffix: str = "") -> str:
    """Name exported PDFs by DS number (stored as route_no): "051226-NCR-0111.pdf", or with a suffix
    ("_Invoice", "_Doc") for the ZIPs that are not the one the client gets."""
    number = (inv.route_no or "").strip() or inv.invoice_no or inv.id
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", number).rstrip(" .")
    return f"{safe}_{suffix}.pdf" if suffix else f"{safe}.pdf"


def _unique_name(name: str, taken: set[str]) -> str:
    """The same DS number twice in a batch would overwrite itself inside the ZIP; the second is "-2"."""
    stem, dot, ext = name.rpartition(".")
    candidate, n = name, 1
    while candidate in taken:
        n += 1
        candidate = f"{stem}-{n}{dot}{ext}"
    taken.add(candidate)
    return candidate


def build_zip(batch_id: str, db: Session, booking_type: str | None = None, with_documents: bool = False) -> bytes:
    """Return a ZIP archive of signed PDFs in the batch.

    booking_type=None  → all invoices
    booking_type="p2p" → P2P only
    booking_type="rental" → Rental only
    """
    q = db.query(EeeTaxiInvoice).filter(
        EeeTaxiInvoice.batch_id == batch_id,
        EeeTaxiInvoice.status == EeeTaxiInvoiceStatus.DONE,
    )
    if booking_type is not None:
        q = q.filter(EeeTaxiInvoice.booking_type == booking_type)
    invoices = q.all()

    buf = io.BytesIO()
    taken: set[str] = set()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for inv in invoices:
            data = signed_pdf_bytes(inv) if with_documents else invoice_only_signed_bytes(inv)
            if data:
                # Both variants were signed separately; preserve their exact bytes. The ZIP with documents is
                # the one the client receives, so its PDFs carry the DS number alone -- "051226-NCR-0111.pdf",
                # not "..._combined.pdf" (the user, 23 Dec 2026: "client need this only"); the invoices-only
                # ZIP keeps "_Invoice" so the two files of one DS cannot be confused on a desk.
                suffix = "" if with_documents else "Invoice"
                zf.writestr(_unique_name(archive_pdf_filename(inv, suffix), taken), data)
    return buf.getvalue()


def build_documents_zip(batch_id: str, db: Session, booking_type: str | None = None) -> bytes:
    """Return one PDF per signed invoice, containing only its supporting documents."""
    from pypdf import PdfReader, PdfWriter

    query = db.query(EeeTaxiInvoice).filter(
        EeeTaxiInvoice.batch_id == batch_id,
        EeeTaxiInvoice.status == EeeTaxiInvoiceStatus.DONE,
    )
    if booking_type is not None:
        query = query.filter(EeeTaxiInvoice.booking_type == booking_type)
    invoices = query.order_by(EeeTaxiInvoice.row_index).all()
    buf = io.BytesIO()
    taken: set[str] = set()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for invoice in invoices:
            signed_data = signed_pdf_bytes(invoice)
            if not signed_data:
                continue
            reader = PdfReader(io.BytesIO(signed_data))
            if len(reader.pages) <= 1:
                continue
            writer = PdfWriter()
            for page in reader.pages[1:]:
                writer.add_page(page)
            output = io.BytesIO()
            writer.write(output)
            zf.writestr(_unique_name(archive_pdf_filename(invoice, "Doc"), taken), output.getvalue())
    return buf.getvalue()
