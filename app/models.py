"""ORM models for the billing pipeline.

Hierarchy:
    Invoice
      - has an invoice_suffix and invoice_date
      - has one or more LR rows
      - generates one Excel + one PDF
    LR  (Lorry Receipt — one uploaded image)
      - belongs to an Invoice
      - holds OCR text + extracted fields + confirmed fields
      - confirmed_fields includes a list of "do_rows", one per Delivery Order No.
        Each do_row carries its own total_amount, so a single LR with N DO#s
        produces N rows in the final Excel.
"""
from __future__ import annotations

import enum
import uuid
from decimal import Decimal
from datetime import date, datetime

from sqlalchemy import false as sql_false
from sqlalchemy import JSON, Boolean, Date, DateTime, Enum, Float, ForeignKey, Index, Integer, LargeBinary, Numeric, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.utils.clock import utcnow


def _new_id() -> str:
    return uuid.uuid4().hex


# ---------- Invoice ----------

# ---------- Users / Auth ----------

class UserRole(str, enum.Enum):
    ADMIN = "admin"
    USER = "user"


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    full_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    hashed_password: Mapped[str] = mapped_column(String(256), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, native_enum=False, length=16),
        default=UserRole.USER,
        nullable=False,
        index=True,
    )
    # List of module slugs the user can access, e.g. ["billing", "api"].
    # Admins bypass this check entirely — any non-null list applies to regular users.
    permissions: Mapped[list | None] = mapped_column(JSON, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # The super admin (the user, 28 Dec 2026): the one admin who changes the cash in hand (``eee_taxi_approvals``).
    is_super: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, server_default=sql_false())
    last_login: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # A driver's own login (the user, 15 Dec 2026): the Truein ID of the driver this account is, and his password
    # as the admin set it or he changed it, readable by an admin (the user: "admin can always see a driver
    # password, don't hide from admin"). An account with a driver_id opens the driver's own pages only.
    driver_id: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    driver_password: Mapped[str | None] = mapped_column(String(128), nullable=True)
    # Wrong passwords in a row and the lock they earn (18 Dec 2026): LOCK_AFTER of them lock the account for LOCK_MINUTES.
    failed_logins: Mapped[int] = mapped_column(Integer, default=0, nullable=False, server_default="0")
    locked_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow
    )

    api_events: Mapped[list["ApiUsageEvent"]] = relationship(back_populates="user")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<User {self.email} role={self.role} active={self.is_active}>"


class ApiUsageEvent(Base):
    __tablename__ = "api_usage_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    path: Mapped[str] = mapped_column(String(256), nullable=False)
    method: Mapped[str] = mapped_column(String(10), nullable=False)
    status_code: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)   # how long the request took (24 Dec 2026)
    # The reference a failed request shows the user, and where the code broke: never the error's own words, which can
    # quote what was being saved (Q-7, 24 Dec 2026).
    request_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    error: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)

    user: Mapped[User | None] = relationship(back_populates="api_events")


# ---------- External API Event ----------

class ExternalApiEvent(Base):
    """One row per call made to an external AI/API service (Gemini, the verification APIs)."""
    __tablename__ = "external_api_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    api_name: Mapped[str] = mapped_column(String(32), nullable=False, index=True)   # "gemini", "easyocr"; older rows also hold "ollama_llm"
    model: Mapped[str | None] = mapped_column(String(64), nullable=True)             # e.g. "gemini-2.5-flash"
    success: Mapped[bool] = mapped_column(Boolean, nullable=False)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    charge_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    # Two columns of the Pallia invoice pipeline, deleted on 19 Dec 2026. They are kept, without their
    # foreign keys, because the rows written before that day still carry them; nothing writes them now.
    lr_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    invoice_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


# ---------- LR ----------

# ---------- EEE-Taxi Batch ----------

class EeeTaxiBatchStatus(str, enum.Enum):
    PENDING    = "pending"
    PROCESSING = "processing"
    # PDFs generated; waiting for the browser + local signing helper to sign
    # them with the USB token (USB mode only).
    AWAITING_SIGNATURE = "awaiting_signature"
    COMPLETED  = "completed"
    PARTIAL    = "partial"    # some rows failed, some succeeded
    FAILED     = "failed"


class EeeTaxiInvoiceStatus(str, enum.Enum):
    PENDING    = "pending"
    GENERATING = "generating"
    AWAITING_SIGNATURE = "awaiting_signature"   # unsigned PDF ready for the helper
    DONE       = "done"
    FAILED     = "failed"


class EeeTaxiBatch(Base):
    __tablename__ = "eee_taxi_batches"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    status: Mapped[EeeTaxiBatchStatus] = mapped_column(
        Enum(EeeTaxiBatchStatus, native_enum=False, length=24),
        default=EeeTaxiBatchStatus.PENDING,
        index=True,
    )
    invoice_date: Mapped[date] = mapped_column(Date)
    # Existing batches are PWC; client-specific rates and templates stay separate.
    client_profile: Mapped[str] = mapped_column(String(16), default="pwc", server_default="pwc")
    start_suffix: Mapped[int] = mapped_column(Integer)
    total_rows: Mapped[int] = mapped_column(Integer, default=0)
    csv_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    sign_mode: Mapped[str | None] = mapped_column(String(16), nullable=True)   # "usb" | "dummy"
    # Name (or email) of the user who uploaded the CSV; empty on older batches.
    created_by: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Everything needed to rebuild any row's invoice in a later request. The
    # browser drives generation one invoice at a time, and each request may
    # land on a different serverless instance, so nothing can stay in memory.
    # Loaded only when a row has to be rebuilt (one query for the whole group),
    # so status checks and lists do not pull the CSV and snapshots every time.
    csv_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True, deferred_group="inputs")
    calc_csv_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True, deferred_group="inputs")
    card_fare_rows: Mapped[list | None] = mapped_column(JSON, nullable=True, deferred=True, deferred_group="inputs")
    rates_snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True, deferred=True, deferred_group="inputs")
    client_master_snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True, deferred=True, deferred_group="inputs")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)

    invoices: Mapped[list["EeeTaxiInvoice"]] = relationship(
        back_populates="batch",
        cascade="all, delete-orphan",
        order_by="EeeTaxiInvoice.row_index",
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<EeeTaxiBatch {self.id} status={self.status}>"


class EeeTaxiInvoice(Base):
    __tablename__ = "eee_taxi_invoices"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    batch_id: Mapped[str] = mapped_column(
        ForeignKey("eee_taxi_batches.id", ondelete="CASCADE"), index=True
    )
    row_index: Mapped[int] = mapped_column(Integer)
    # Position among the trips kept after review; numbering uses it so removed
    # trips leave no gap. Empty on batches made before the review step.
    seq: Mapped[int | None] = mapped_column(Integer, nullable=True)
    route_no: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    invoice_no: Mapped[str | None] = mapped_column(String(32), nullable=True)
    entity_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    client_gstin: Mapped[str | None] = mapped_column(String(20), nullable=True)

    booking_type: Mapped[str | None] = mapped_column(String(16), nullable=True)  # "p2p" | "rental"

    status: Mapped[EeeTaxiInvoiceStatus] = mapped_column(
        Enum(EeeTaxiInvoiceStatus, native_enum=False, length=24),
        default=EeeTaxiInvoiceStatus.PENDING,
        index=True,
    )
    pdf_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    signed_pdf_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    # PDFs live in file storage (the *_key columns) so they survive serverless
    # instances; Vercel's disk is per-instance and ephemeral. The *_data columns
    # hold the bytes only when storage is not configured, or for rows written
    # before it was. They are deferred: reading an invoice row never pulls a PDF.
    # Read and write them through app.services.eee_taxi_files.
    pdf_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)
    signed_pdf_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)
    signed_invoice_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)
    pdf_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    signed_pdf_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    signed_invoice_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    document_zip_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)
    # Signature box (x1, y1, x2, y2) in PDF points, captured at generation time
    # and handed to the local signing helper so the stamp lands in the footer.
    sig_box: Mapped[list | None] = mapped_column(JSON, nullable=True)
    # When this invoice was last included in a Tally XML download (not proof
    # that it was imported; that happens in Tally).
    tally_exported_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # When a request claimed this invoice for generation. A row still
    # "generating" long after this was cut off mid-request and is put back.
    generating_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)

    batch: Mapped[EeeTaxiBatch] = relationship(back_populates="invoices")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<EeeTaxiInvoice {self.id} no={self.invoice_no} status={self.status}>"


class EeeTaxiDocumentEntry(Base):
    __tablename__ = "eee_taxi_document_entries"
    __table_args__ = (UniqueConstraint("client_profile", "route_no", name="uq_eee_document_route"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    client_profile: Mapped[str] = mapped_column(String(16), index=True)
    route_no: Mapped[str] = mapped_column(String(64), index=True)
    document_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_by: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    is_saved: Mapped[bool] = mapped_column(Boolean, default=False)
    edit_protected: Mapped[bool] = mapped_column(Boolean, default=False)
    edited_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    edited_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    used_revision: Mapped[int] = mapped_column(Integer, default=0)
    used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    used_invoice_no: Mapped[str | None] = mapped_column(String(64), nullable=True)
    files: Mapped[list["EeeTaxiDocumentFile"]] = relationship(
        back_populates="entry", cascade="all, delete-orphan", lazy="selectin",
        order_by="EeeTaxiDocumentFile.created_at",
    )


class EeeTaxiDocumentAudit(Base):
    __tablename__ = "eee_taxi_document_audit"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    entry_id: Mapped[str] = mapped_column(String(32), index=True)
    client_profile: Mapped[str] = mapped_column(String(16))
    route_no: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(32))
    actor: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    details: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class EeeTaxiDocumentFile(Base):
    __tablename__ = "eee_taxi_document_files"
    __table_args__ = (UniqueConstraint("entry_id", "category", "sha256", name="uq_eee_document_file"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    entry_id: Mapped[str] = mapped_column(ForeignKey("eee_taxi_document_entries.id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = mapped_column(String(32))
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    # Empty when the file is in file storage under storage_key.
    data: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    storage_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    uploaded_by: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    entry: Mapped[EeeTaxiDocumentEntry] = relationship(back_populates="files")


class EeeTaxiRateCard(Base):
    """One row a client's rate card (``app.services.rate_cards``): PWC 1, EY 2, MongoDB 3, Capgemini 4, Dalmia 5, Decathlon 6.

    ``rates`` is the card as its module's ``CARD`` writes it; ``edit_password_hash`` is read by nothing
    since 31 Dec 2026 (no page asks for a password); the column goes with a later revision.
    """
    __tablename__ = "eee_taxi_rate_card"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    rates: Mapped[dict] = mapped_column(JSON)
    updated_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    edit_password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)


class EeeTaxiRateCardChange(Base):
    """One save of a rate card (Q-9, 24 Dec 2026): who, when, and each figure's old and new value in words, with the whole
    card as it stood after. Written by ``app.services.rate_cards.save_card`` and by nothing else; a line is never changed
    or removed."""
    __tablename__ = "eee_taxi_rate_card_changes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    rate_id: Mapped[int] = mapped_column(Integer, index=True)
    saved_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    saved_by: Mapped[str] = mapped_column(String(255))
    changes: Mapped[list] = mapped_column(JSON)
    rates: Mapped[dict] = mapped_column(JSON)


class EeeTaxiCostCentre(Base):
    """Car number -> exact Tally cost-centre name (EEE-Taxi -> Masters page).

    Tags each income line of an invoice exported to Tally with the car that
    earned it. See ``app.services.eee_taxi_cost_centres``.
    """
    __tablename__ = "eee_taxi_cost_centres"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    vehicle_no: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    cost_centre: Mapped[str] = mapped_column(String(100))
    updated_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EeeTaxiVehicleMaster(Base):
    """The vehicle master's one record: who saved it last, and the dispatchers a cab can be assigned to.

    The cabs themselves are rows of ``eee_taxi_vehicles`` since Q-18 (25 Dec 2026). ``rows`` is the list as it was kept
    until then, one JSON value; it is still written beside the table so that the code of before can be put back with
    nothing lost, and nothing reads it (deferred: a read of this record does not fetch it)."""
    __tablename__ = "eee_taxi_vehicle_master"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    rows: Mapped[list] = mapped_column(JSON, deferred=True)
    # The dispatchers a cab can be assigned to, offered on its form (the user, 18 Dec 2026).
    dispatchers: Mapped[list | None] = mapped_column(JSON, nullable=True)
    updated_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EeeTaxiDriverMaster(Base):
    """The driver master's one record: who saved it last, the state of the Truein copy and today's punches.

    The drivers themselves are rows of ``eee_taxi_drivers`` since Q-18 (25 Dec 2026); ``rows`` is the old JSON list,
    kept and deferred as on the vehicle master."""
    __tablename__ = "eee_taxi_driver_master"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    rows: Mapped[list] = mapped_column(JSON, default=list, deferred=True)
    updated_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    # Copied from Truein (see app.services.eee_taxi_driver_sync): when it was last tried and what went wrong.
    synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    sync_error: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Today's clock-ins from Truein, kept between page loads: {"day": "YYYY-MM-DD", "staff": {id: {"in", "out"}}}.
    attendance: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    attendance_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class EeeTaxiVehicle(Base):
    """A cab of the vehicle master, a row of its own (Q-18, 25 Dec 2026).

    The columns are the fields of ``VehicleRow`` (``app.services.eee_taxi_vehicles``), each as wide as the field
    allows; ``position`` keeps the order of the list. Read and written through ``app.services.master_rows`` alone."""
    __tablename__ = "eee_taxi_vehicles"

    vehicle_no: Mapped[str] = mapped_column(String(20), primary_key=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    make: Mapped[str] = mapped_column(String(100), default="")
    availability: Mapped[str] = mapped_column(String(100), default="")
    pollution_expiry: Mapped[str] = mapped_column(String(40), default="")
    registration_date: Mapped[str] = mapped_column(String(40), default="")
    chassis_no: Mapped[str] = mapped_column(String(100), default="")
    engine_no: Mapped[str] = mapped_column(String(100), default="")
    fitness_expiry: Mapped[str] = mapped_column(String(40), default="")
    insurance_expiry: Mapped[str] = mapped_column(String(40), default="")
    tax_expiry: Mapped[str] = mapped_column(String(40), default="")
    dispatcher: Mapped[str] = mapped_column(String(40), default="")
    customer: Mapped[str] = mapped_column(String(60), default="")
    insurance_provider: Mapped[str] = mapped_column(String(120), default="")
    insurance_policy: Mapped[str] = mapped_column(String(60), default="")
    updated_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EeeTaxiDriver(Base):
    """A driver of the driver master, a row of its own (Q-18, 25 Dec 2026).

    The columns are the fields of ``DriverRow`` (``app.services.eee_taxi_drivers``). ``driver_id`` is the row's own id;
    the Truein ID is what the rest of the app knows a driver by."""
    __tablename__ = "eee_taxi_drivers"

    driver_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    name: Mapped[str] = mapped_column(String(120), default="")
    truein_id: Mapped[str] = mapped_column(String(40), default="")
    mobile: Mapped[str] = mapped_column(String(20), default="")
    alternate_mobile: Mapped[str] = mapped_column(String(20), default="")
    father_name: Mapped[str] = mapped_column(String(120), default="")
    email: Mapped[str] = mapped_column(String(254), default="")
    status: Mapped[str] = mapped_column(String(40), default="")
    availability: Mapped[str] = mapped_column(String(40), default="")
    branch: Mapped[str] = mapped_column(String(80), default="")
    department: Mapped[str] = mapped_column(String(80), default="")
    date_of_joining: Mapped[str] = mapped_column(String(20), default="")
    gender: Mapped[str] = mapped_column(String(10), default="")
    shift: Mapped[str] = mapped_column(String(80), default="")
    dl_number: Mapped[str] = mapped_column(String(40), default="")
    dl_expiry: Mapped[str] = mapped_column(String(20), default="")
    emergency_contact_name: Mapped[str] = mapped_column(String(120), default="")
    emergency_contact_number: Mapped[str] = mapped_column(String(20), default="")
    emergency_contact_relationship: Mapped[str] = mapped_column(String(40), default="")
    designation: Mapped[str] = mapped_column(String(80), default="")
    date_of_birth: Mapped[str] = mapped_column(String(20), default="")
    blood_group: Mapped[str] = mapped_column(String(10), default="")
    marital_status: Mapped[str] = mapped_column(String(20), default="")
    qualification: Mapped[str] = mapped_column(String(80), default="")
    category: Mapped[str] = mapped_column(String(80), default="")
    staff_type: Mapped[str] = mapped_column(String(40), default="")
    contractor: Mapped[str] = mapped_column(String(120), default="")
    deactive_reason: Mapped[str] = mapped_column(String(120), default="")
    last_working_day: Mapped[str] = mapped_column(String(20), default="")
    id_type: Mapped[str] = mapped_column(String(40), default="")
    id_number: Mapped[str] = mapped_column(String(40), default="")
    id_valid_until: Mapped[str] = mapped_column(String(20), default="", server_default="")
    truein_photo: Mapped[str] = mapped_column(String(300), default="")
    part_time_share: Mapped[int] = mapped_column(Integer, default=35)
    room_charge: Mapped[int] = mapped_column(Integer, default=0)
    uber_name: Mapped[str] = mapped_column(String(120), default="")
    updated_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EeeTaxiDeletedRow(Base):
    """The recycle bin (22 Dec 2026): a row that was deleted, kept whole for thirty days.

    A dispatcher deleted two MIS trips by mistake and nothing anywhere held them; the request log said who
    and when and not one field of what. ``payload`` is the whole row as JSON, so a restore is exact and
    keeps the original id. ``kind`` is here so the next page that needs a bin uses this table rather than
    growing a second one. See ``app/services/eee_taxi_bin.py`` for why this is a table and not a
    ``deleted_at`` flag on the row itself.
    """
    __tablename__ = "eee_taxi_deleted_rows"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    kind: Mapped[str] = mapped_column(String(32), index=True)
    row_id: Mapped[str] = mapped_column(String(64), index=True)
    label: Mapped[str] = mapped_column(String(255), default="")
    payload: Mapped[dict] = mapped_column(JSON)
    deleted_by: Mapped[str] = mapped_column(String(255), default="")
    deleted_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    restored_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    restored_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class EeeTaxiMisTrip(Base):
    """One trip in the EEE-Taxi MIS (EEE-Taxi -> MIS page).

    ``data`` holds every MIS column (see ``app.services.eee_taxi_mis``);
    company, route number and trip date are copied out for filtering and the
    duplicate check. Route numbers are not unique: most clients reuse them daily.
    """
    __tablename__ = "eee_taxi_mis_trips"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    company_name: Mapped[str] = mapped_column(String(32), index=True)
    route_no: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    trip_date: Mapped[date] = mapped_column(Date, index=True)
    data: Mapped[dict] = mapped_column(JSON)
    source: Mapped[str] = mapped_column(String(16), default="manual")
    # Shown in the Pipeline view as well (future bookings); the trip itself is the same row.
    in_pipeline: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sql_false())
    created_by: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EeeTaxiMisClient(Base):
    """A client added to the MIS client list from the MIS page (the built-in ones live in code)."""
    __tablename__ = "eee_taxi_mis_clients"

    name: Mapped[str] = mapped_column(String(32), primary_key=True)
    created_by: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class PalliaVehicleMaster(Base):
    """Pallia fleet registrations for verification and other Pallia workflows."""
    __tablename__ = "pallia_vehicle_master"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    vehicles: Mapped[list] = mapped_column(JSON, default=list)
    api_rates: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    api_rates_updated_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    api_rates_updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    wallet_balance: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("56220.51"))
    updated_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EeeTaxiClient(Base):
    """One buyer entity/GSTIN/address, separated by the PWC or EY profile."""
    __tablename__ = "eee_taxi_clients"
    __table_args__ = (UniqueConstraint("client_profile", "gstin", name="uq_eee_taxi_client_profile_gstin"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_profile: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    gstin: Mapped[str] = mapped_column(String(15), nullable=False)
    entity_name: Mapped[str] = mapped_column(String(255), nullable=False)
    address: Mapped[str] = mapped_column(String(600), nullable=False)
    updated_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EeeTaxiChallan(Base):
    """One traffic challan on an EEE-Taxi vehicle (EEE-Taxi -> HR -> Challans).

    The vehicle is a plate from the vehicle master and the driver a Truein ID from the driver master
    (``app.services.eee_taxi_challans``). ``driver_name`` keeps the name as typed in the old Excel list
    when the master has nobody it can be. A challan number can carry several offences, one row each.
    """
    __tablename__ = "eee_taxi_challans"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    challan_no: Mapped[str] = mapped_column(String(40), index=True)
    vehicle_no: Mapped[str] = mapped_column(String(20), index=True)
    offence_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    location: Mapped[str] = mapped_column(String(255), default="")
    offence: Mapped[str] = mapped_column(String(255), default="")
    amount: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(80), default="")
    paid: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sql_false())
    payment_note: Mapped[str] = mapped_column(String(120), default="")
    driver_id: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    driver_name: Mapped[str] = mapped_column(String(120), default="")
    # The penalty has been taken from the driver's salary. Set only by submitting the salary of the challan's
    # debit month (``debited_in`` is that submission), never by hand or by an upload.
    driver_debit: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sql_false())
    # The salary month ("2026-11") the penalty is to be taken from.
    debit_month: Mapped[str | None] = mapped_column(String(7), nullable=True, index=True)
    debited_in: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    remarks: Mapped[str] = mapped_column(String(255), default="")
    source: Mapped[str] = mapped_column(String(16), default="manual")
    # Paid is set by hand only, with a proof of payment (PDF or photo); an upload never sets it. The proof is in
    # file storage under proof_key, or in proof_data when storage is off (deferred: lists never pull it).
    paid_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    paid_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    proof_name: Mapped[str | None] = mapped_column(String(240), nullable=True)
    proof_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    proof_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    proof_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)
    created_by: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # The update date: the last change of any kind (added, edited, replaced by an upload, paid, debited).
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class EeeTaxiRentalPast(Base):
    """A rental that ended (the user, 29 Dec 2026: "if driver returns he will again give a deposit and take same or any
    other cab"): the deposit, its proof and its refund as they stood, kept when the driver starts again. The two khata
    lines of that rental point here (ref_id), so the new deposit posts lines of its own."""
    __tablename__ = "eee_taxi_rental_past"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    driver_key: Mapped[str] = mapped_column(String(40), index=True)
    driver_id: Mapped[str] = mapped_column(String(40))
    driver_name: Mapped[str] = mapped_column(String(120), default="")
    deposit_amount: Mapped[int] = mapped_column(Integer, default=0)
    deposit_paid_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    deposit_mode: Mapped[str] = mapped_column(String(10), default="")
    deposit_by: Mapped[str] = mapped_column(String(120), default="")
    deposit_note: Mapped[str] = mapped_column(String(200), default="")
    proof_name: Mapped[str | None] = mapped_column(String(240), nullable=True)
    proof_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    proof_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    proof_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)
    refund_amount: Mapped[int] = mapped_column(Integer, default=0)
    refunded_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    refund_note: Mapped[str] = mapped_column(String(200), default="")
    daily_rent: Mapped[int] = mapped_column(Integer, default=1500)
    created_by: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EeeTaxiRentalDriver(Base):
    """A Daily Rental driver's security deposit and the cab assigned to him (Masters -> Driver master; the user,
    15 Dec 2026). One row a driver, by the key of his Truein ID (``app.services.eee_taxi_rental``). The proof of the
    deposit is in file storage under proof_key, or in proof_data when storage is off (deferred). ``vehicle_no`` is
    the cab he has now, None once released; the history is ``eee_taxi_rental_assignments``."""
    __tablename__ = "eee_taxi_rental_drivers"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    driver_key: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    driver_id: Mapped[str] = mapped_column(String(40))
    driver_name: Mapped[str] = mapped_column(String(120), default="")
    deposit_amount: Mapped[int] = mapped_column(Integer, default=0)
    deposit_paid_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    deposit_note: Mapped[str] = mapped_column(String(200), default="")
    proof_name: Mapped[str | None] = mapped_column(String(240), nullable=True)
    proof_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    proof_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    proof_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)
    vehicle_no: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    assigned_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    # The deposit given back when the driver leaves (the user, 15 Dec 2026); posted to the khata as cash out.
    refund_amount: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    refunded_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Operations -> Rental (the user, 29 Dec 2026): how the deposit was paid, who entered it, and the day's rent.
    deposit_mode: Mapped[str] = mapped_column(String(10), default="", server_default="")
    deposit_by: Mapped[str] = mapped_column(String(120), default="", server_default="")
    daily_rent: Mapped[int] = mapped_column(Integer, default=1500, server_default="1500")
    # Who pays for the charging (the user, 30 Dec 2026: Chandra Bhan pays 1,000 a day and charges the cab himself).
    charging_by: Mapped[str] = mapped_column(String(10), default="us", server_default="us")
    refund_note: Mapped[str] = mapped_column(String(200), default="", server_default="")
    created_by: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EeeTaxiKhataEntry(Base):
    """One line of the khata book, the cash in hand (EEE-Taxi -> Accounts -> Khata book; the user, 15 Dec 2026).
    ``kind`` is "in" or "out"; ``ref_type`` names a line the app posted itself ("opening", "deposit", "refund", with
    ``ref_id`` the rental record) and such a line is changed where it came from (``app.services.eee_taxi_khata``)."""
    __tablename__ = "eee_taxi_khata"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    entry_date: Mapped[date] = mapped_column(Date, index=True)
    kind: Mapped[str] = mapped_column(String(4))
    category: Mapped[str] = mapped_column(String(60))
    amount: Mapped[int] = mapped_column(Integer)
    branch: Mapped[str] = mapped_column(String(40), default="")
    driver_id: Mapped[str] = mapped_column(String(40), default="", index=True)
    driver_name: Mapped[str] = mapped_column(String(120), default="")
    vehicle_no: Mapped[str] = mapped_column(String(20), default="")
    remarks: Mapped[str] = mapped_column(String(300), default="")
    ref_type: Mapped[str] = mapped_column(String(16), default="", index=True)
    ref_id: Mapped[str] = mapped_column(String(32), default="")
    wallet: Mapped[str] = mapped_column(String(12), default="", server_default="", index=True)   # "" the cash in hand, "maint" the maintenance wallet (30 Dec 2026)
    proof_name: Mapped[str | None] = mapped_column(String(240), nullable=True)
    proof_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    proof_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    proof_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)
    created_by: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EeeTaxiCashRequest(Base):
    """Money asked for the cash in hand and sent from the account (``app.services.eee_taxi_cash_requests``; the user,
    28 Dec 2026). Once paid, ``khata_id`` is its "in" line, which carries the day and the proof."""
    __tablename__ = "eee_taxi_cash_requests"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    amount: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(10), default="pending", index=True)
    asked_by: Mapped[str] = mapped_column(String(255))
    asked_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    decided_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    decision_note: Mapped[str] = mapped_column(String(300), default="")
    khata_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    wallet: Mapped[str] = mapped_column(String(12), default="", server_default="")   # which wallet of the khata it fills


class EeeTaxiNotification(Base):
    """A note to a driver on his own login (the user, 15 Dec 2026): a cash collection recorded for him, a debit or
    credit against him, kit issued to him, his salary slip ready. ``seen_at`` once he has opened his notifications."""
    __tablename__ = "eee_taxi_notifications"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    driver_key: Mapped[str] = mapped_column(String(40), index=True)
    driver_id: Mapped[str] = mapped_column(String(40))
    # A note to an office user instead of a driver (18 Dec 2026: an expense to clear, an expense cleared): the
    # user's id, with driver_key and driver_id empty.
    user_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(160))
    text: Mapped[str] = mapped_column(String(400), default="")
    ref_id: Mapped[str] = mapped_column(String(32), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    seen_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class EeeTaxiDriverLocation(Base):
    """Where a driver's phone last was (the user, 15 Dec 2026: the driver's current location on his home): one row
    a driver, written by his own login each time he opens the app, read by the office on the Driver master."""
    __tablename__ = "eee_taxi_driver_locations"

    driver_key: Mapped[str] = mapped_column(String(40), primary_key=True)
    driver_id: Mapped[str] = mapped_column(String(40))
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    accuracy_m: Mapped[int] = mapped_column(Integer, default=0)
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EeeTaxiVehicleState(Base):
    """Where each cab is now, from the Intellicar tracker (EEE-Taxi -> Operations -> Fleet; the user, 16 Dec 2026).
    One row a cab of the vehicle master, written by Intellicar's push or by the budgeted poll
    (``app.services.eee_taxi_fleet``). ``seen_at`` is the tracker's own time of the position (UTC);
    ``can_at`` that of the battery figures, which come separately and less often."""
    __tablename__ = "eee_taxi_vehicle_state"

    vehicle_no: Mapped[str] = mapped_column(String(20), primary_key=True)
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    speed: Mapped[float | None] = mapped_column(Float, nullable=True)
    heading: Mapped[float | None] = mapped_column(Float, nullable=True)
    ignition: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    seen_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    dev_battery: Mapped[float | None] = mapped_column(Float, nullable=True)
    veh_battery: Mapped[float | None] = mapped_column(Float, nullable=True)
    soc: Mapped[int | None] = mapped_column(Integer, nullable=True)         # battery charge, per cent
    odometer: Mapped[float | None] = mapped_column(Float, nullable=True)    # the cab's own odometer, km
    dte: Mapped[int | None] = mapped_column(Integer, nullable=True)         # range left, km
    charging: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    fast_charge: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    ttc_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)  # time to a full charge
    battery_temp: Mapped[float | None] = mapped_column(Float, nullable=True)
    can_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    source: Mapped[str] = mapped_column(String(8), default="poll")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    # The position in words (the vehicle master, 18 Dec 2026): reverse geocoded once a spot and kept with the
    # position it was found for, so a parked cab is never asked for again.
    place: Mapped[str | None] = mapped_column(String(200), nullable=True)
    place_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    place_lng: Mapped[float | None] = mapped_column(Float, nullable=True)


class EeeTaxiJobRun(Base):
    """One row a scheduled job (``app/api/cron.py``): who is running it now, and how its last run ended
    (23 Dec 2026). Claimed with one UPDATE, so two runs of a job -- the schedule's and one by hand -- cannot
    overlap; the claim lapses after the job's lease, so a run that died does not keep the next out for ever."""
    __tablename__ = "eee_taxi_job_runs"

    name: Mapped[str] = mapped_column(String(40), primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    note: Mapped[str] = mapped_column(String(255), default="")


class EeeTaxiVehicleDay(Base):
    """How far a cab ran on one day (India's day), from Intellicar's fleet-wide distance call, one row a cab a
    day. Kept for good: a day's running is asked of Intellicar once and never again."""
    __tablename__ = "eee_taxi_vehicle_days"

    vehicle_no: Mapped[str] = mapped_column(String(20), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    distance_km: Mapped[float] = mapped_column(Float, default=0.0)
    start_odo: Mapped[float | None] = mapped_column(Float, nullable=True)
    end_odo: Mapped[float | None] = mapped_column(Float, nullable=True)
    points: Mapped[int] = mapped_column(Integer, default=0)
    source: Mapped[str] = mapped_column(String(8), default="bulk")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EeeTaxiVehiclePoint(Base):
    """A cab's trail, thinned: a point when it moved 30 m or more, the ignition changed, or a minute passed.
    Written by the push and by the first look at a day's trail; points older than a week are pruned, since
    Intellicar keeps a year and a day's trail is read from it once when it is wanted."""
    __tablename__ = "eee_taxi_vehicle_points"
    __table_args__ = (Index("ix_eee_taxi_vehicle_points_cab_time", "vehicle_no", "at"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    vehicle_no: Mapped[str] = mapped_column(String(20))
    at: Mapped[datetime] = mapped_column(DateTime)
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    speed: Mapped[float | None] = mapped_column(Float, nullable=True)
    ignition: Mapped[bool | None] = mapped_column(Boolean, nullable=True)


class EeeTaxiRentalAssignment(Base):
    """One spell of a cab with a Daily Rental driver: from ``from_date`` to ``to_date`` (None while it lasts) and
    why it ended (changed cab, released by hand, the driver deactivated in Truein)."""
    __tablename__ = "eee_taxi_rental_assignments"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    driver_key: Mapped[str] = mapped_column(String(40), index=True)
    driver_id: Mapped[str] = mapped_column(String(40))
    driver_name: Mapped[str] = mapped_column(String(120), default="")
    vehicle_no: Mapped[str] = mapped_column(String(20), index=True)
    from_date: Mapped[date] = mapped_column(Date)
    to_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    reason: Mapped[str] = mapped_column(String(80), default="")
    created_by: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    closed_by: Mapped[str | None] = mapped_column(String(255), nullable=True)


class EeeTaxiSalaryMonth(Base):
    """A month's salary as HR submitted it, with the proof of payment (EEE-Taxi -> HR -> Salary).

    The sheet is read live from Truein until then; once submitted, ``sheet`` is the salary of that month and
    attendance changed in Truein afterwards no longer moves it. An admin can reopen it (``status`` becomes
    "reopened", kept for the record) and HR submits it again as a new row."""
    __tablename__ = "eee_taxi_salary_months"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    month: Mapped[str] = mapped_column(String(7), index=True)
    status: Mapped[str] = mapped_column(String(12), default="submitted", index=True)
    sheet: Mapped[dict] = mapped_column(JSON, deferred=True)
    net_pay: Mapped[int] = mapped_column(Integer, default=0)
    challan_debit: Mapped[int] = mapped_column(Integer, default=0)
    # What is still due to the drivers of it (``eee_taxi_salary_payments``), so that another month's page can say so.
    due_total: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    proof_name: Mapped[str | None] = mapped_column(String(240), nullable=True)
    proof_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    proof_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    proof_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)
    submitted_by: Mapped[str] = mapped_column(String(255))
    submitted_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    reopened_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    reopened_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    reopen_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)


class EeeTaxiDebitCreditType(Base):
    """One line of the debit credit master (EEE-Taxi -> Operations -> Driver Debit Credit): what a driver can be
    debited or credited for. A Fixed line carries its amount; a Not Fixed one is typed on the entry."""
    __tablename__ = "eee_taxi_debit_credit_types"

    code: Mapped[str] = mapped_column(String(10), primary_key=True)
    amount_type: Mapped[str] = mapped_column(String(10))     # "Debit" | "Credit"
    sub_type: Mapped[str] = mapped_column(String(10))        # "Fixed" | "Not Fixed"
    name: Mapped[str] = mapped_column(String(80))
    amount: Mapped[int | None] = mapped_column(Integer, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Yes: a debit under this line costs the driver the month's quality incentive.
    affects_quality: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # A maintenance line (accidents, maintenance): entered in Maintenance -> Maintenance Debit, not in Debit Credit.
    maintenance: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # The page a line belongs to: "maintenance", "uniform", or empty for Driver Debit Credit. ``maintenance``
    # above is the older form of the same and is kept in step.
    section: Mapped[str | None] = mapped_column(String(16), nullable=True)
    updated_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EeeTaxiDriverEntry(Base):
    """One debit or credit against a driver: a penalty, a salary advance, an arrear (EEE-Taxi -> Operations ->
    Driver Debit Credit; ``app.services.eee_taxi_driver_entries``).

    The driver is a Truein ID from the driver master; ``driver_code`` is the master's own Driver ID, which the
    AppSheet rows came with. ``reason`` is the master line's name as it was when the entry was made. The
    evidence is a photo or PDF, kept like a challan's proof (``proof_key`` in file storage, or ``proof_data``
    when storage is off, deferred); ``source_evidence`` is the AppSheet file name of an imported row.
    """
    __tablename__ = "eee_taxi_driver_entries"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    entry_at: Mapped[datetime] = mapped_column(DateTime, index=True)       # the day (and time) it is for, IST
    branch: Mapped[str] = mapped_column(String(40), default="")
    driver_id: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    driver_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    driver_name: Mapped[str] = mapped_column(String(120), default="")
    amount_type: Mapped[str] = mapped_column(String(10), index=True)
    sub_type: Mapped[str] = mapped_column(String(10), default="")
    reason_code: Mapped[str | None] = mapped_column(String(10), nullable=True)
    reason: Mapped[str] = mapped_column(String(80), default="", index=True)
    amount: Mapped[int] = mapped_column(Integer, default=0)
    advance_date: Mapped[date | None] = mapped_column(Date, nullable=True)   # a salary advance: the day it was given
    remarks: Mapped[str] = mapped_column(String(500), default="")
    entered_by_name: Mapped[str] = mapped_column(String(120), default="")   # AppSheet's "Select Name"
    proof_name: Mapped[str | None] = mapped_column(String(240), nullable=True)
    proof_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    proof_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    proof_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)
    source_evidence: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # The submitted salary that took this debit from (or paid this credit to) the driver; None until then.
    settled_in: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # How that salary dealt with it: "salary" (on the driver's pay) or "recover" (the driver had no pay on the
    # sheet, so it is still to be recovered from him).
    settled_as: Mapped[str | None] = mapped_column(String(12), nullable=True)
    # The later salary month ("2026-12") that took a "recover" entry from the driver's pay; None while it is still to be recovered.
    recovered_in: Mapped[str | None] = mapped_column(String(7), nullable=True)
    # "maintenance" for a maintenance debit: it is taken from the salary of ``debit_month`` ("2026-12"), as a
    # challan is, and not from the month of its date. Empty for an entry of Driver Debit Credit.
    section: Mapped[str | None] = mapped_column(String(16), nullable=True)
    debit_month: Mapped[str | None] = mapped_column(String(7), nullable=True)
    source: Mapped[str] = mapped_column(String(16), default="manual")       # "manual" | "appsheet"
    source_id: Mapped[str | None] = mapped_column(String(40), nullable=True, unique=True)
    created_by: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class EeeTaxiCashCollection(Base):
    """One cash collection: what a driver handed in at the branch for a client's rides, in cash and online, and
    the parking, toll and other expenses he paid out of it (EEE-Taxi -> Operations -> Cash Collection;
    ``app.services.eee_taxi_cash_collection``). It takes over the AppSheet form of the same name.

    A row is for one client (``client``: Uber, MMT, Rapido or Daily Rental). AppSheet's older form had every
    client's fields at once, so an imported row can carry money on several clients and has ``client`` empty.
    The driver is a Truein ID from the driver master. The photos are in ``EeeTaxiCashFile``; ``source_files``
    keeps the file names of an AppSheet row, whose photos are still in AppSheet.
    """
    __tablename__ = "eee_taxi_cash_collections"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    collected_at: Mapped[datetime] = mapped_column(DateTime, index=True)   # the day and time, IST
    branch: Mapped[str] = mapped_column(String(40), default="")
    driver_id: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    driver_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    driver_name: Mapped[str] = mapped_column(String(120), default="")
    client: Mapped[str] = mapped_column(String(20), default="", index=True)
    vehicle_no: Mapped[str] = mapped_column(String(20), default="")        # Daily Rental: the cab rented
    uber_cash: Mapped[int] = mapped_column(Integer, default=0)
    uber_online: Mapped[int] = mapped_column(Integer, default=0)
    uber_order: Mapped[str] = mapped_column(String(60), default="")
    mmt_cash: Mapped[int] = mapped_column(Integer, default=0)
    mmt_online: Mapped[int] = mapped_column(Integer, default=0)
    mmt_order: Mapped[str] = mapped_column(String(60), default="")
    rapido_cash: Mapped[int] = mapped_column(Integer, default=0)
    rapido_online: Mapped[int] = mapped_column(Integer, default=0)
    rapido_order: Mapped[str] = mapped_column(String(60), default="")
    rental_cash: Mapped[int] = mapped_column(Integer, default=0)
    rental_online: Mapped[int] = mapped_column(Integer, default=0)
    rental_order: Mapped[str] = mapped_column(String(60), default="")
    parking_toll: Mapped[int] = mapped_column(Integer, default=0)
    misc_expense: Mapped[int] = mapped_column(Integer, default=0)
    remarks: Mapped[str] = mapped_column(String(500), default="")
    entered_by_name: Mapped[str] = mapped_column(String(120), default="")   # AppSheet's "Select Name"
    source: Mapped[str] = mapped_column(String(16), default="manual")       # "manual" | "appsheet"
    source_id: Mapped[str | None] = mapped_column(String(40), nullable=True, unique=True)
    source_files: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    created_by: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class EeeTaxiCashFile(Base):
    """A photo or PDF of a cash collection: ``kind`` "online" (the online payment) or "expense" (the parking,
    toll or other expense). Kept like a challan's proof: ``proof_key`` in file storage, or ``proof_data``."""
    __tablename__ = "eee_taxi_cash_files"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    collection_id: Mapped[str] = mapped_column(String(32), ForeignKey("eee_taxi_cash_collections.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(10))
    proof_name: Mapped[str] = mapped_column(String(240), default="")
    proof_type: Mapped[str] = mapped_column(String(40), default="")
    proof_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    proof_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EeeTaxiDriverFile(Base):
    """What HR keeps on a driver besides Truein's own record (EEE-Taxi -> HR -> Driver Hiring;
    ``app.services.eee_taxi_hiring``): the typed details AppSheet's Driver Master had. One row a driver, by
    Truein ID (``driver_key`` is its ``id_key``)."""
    __tablename__ = "eee_taxi_driver_files"

    driver_key: Mapped[str] = mapped_column(String(40), primary_key=True)
    truein_id: Mapped[str] = mapped_column(String(40), default="")
    aadhaar_no: Mapped[str] = mapped_column(String(20), default="")
    dl_issue_date: Mapped[str] = mapped_column(String(10), default="")     # ISO
    pan_no: Mapped[str] = mapped_column(String(12), default="")
    bank_name: Mapped[str] = mapped_column(String(80), default="")
    bank_branch: Mapped[str] = mapped_column(String(80), default="")
    account_no: Mapped[str] = mapped_column(String(24), default="")
    ifsc: Mapped[str] = mapped_column(String(12), default="")
    account_holder: Mapped[str] = mapped_column(String(120), default="")
    emergency_aadhaar: Mapped[str] = mapped_column(String(20), default="")
    proposal_date: Mapped[str] = mapped_column(String(10), default="")     # ISO; the day the driver was proposed (24 Dec 2026)
    source: Mapped[str] = mapped_column(String(20), default="")            # "appsheet" while only the loader wrote it
    updated_by: Mapped[str] = mapped_column(String(120), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EeeTaxiDriverDoc(Base):
    """A supporting document of a driver (``kind``: photo, aadhaar_front, dl_front, pan, police, bank, signed, ...).
    Kept like a challan's proof: ``proof_key`` in file storage, or ``proof_data``. ``source_name`` is the file's
    name in AppSheet, for a document loaded from there."""
    __tablename__ = "eee_taxi_driver_docs"
    # One document a kind on a driver's file, however two requests race; "additional" may be several.
    __table_args__ = (Index("ux_eee_taxi_driver_docs_one_a_kind", "driver_key", "kind", unique=True,
                            sqlite_where=text("kind != 'additional'"), postgresql_where=text("kind != 'additional'")),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    driver_key: Mapped[str] = mapped_column(String(40), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    proof_name: Mapped[str] = mapped_column(String(240), default="")
    proof_type: Mapped[str] = mapped_column(String(40), default="")
    proof_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    proof_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)
    source_name: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    created_by: Mapped[str] = mapped_column(String(120), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EeeTaxiVehicleDoc(Base):
    """A paper of a cab of the vehicle master (``kind``: rc, insurance, fitness, tax, pollution, permit, other;
    Masters -> Vehicle master, 18 Dec 2026, taking over AppSheet's RC, Insurance, Fitness and Vehicle Tax files).
    Kept like a driver's hiring document: ``proof_key`` in file storage, or ``proof_data``; ``source_name`` is the
    file's name in AppSheet for one loaded from there."""
    __tablename__ = "eee_taxi_vehicle_docs"
    # One document a kind on a cab, however two requests race; "other" may be several.
    __table_args__ = (Index("ux_eee_taxi_vehicle_docs_one_a_kind", "vehicle_no", "kind", unique=True,
                            sqlite_where=text("kind != 'other'"), postgresql_where=text("kind != 'other'")),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    vehicle_no: Mapped[str] = mapped_column(String(20), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    proof_name: Mapped[str] = mapped_column(String(240), default="")
    proof_type: Mapped[str] = mapped_column(String(40), default="")
    proof_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    proof_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)
    source_name: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    created_by: Mapped[str] = mapped_column(String(120), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EeeTaxiAssetItem(Base):
    """An item of the driver asset inventory (Operations -> Uniform & Kit; ``app.services.eee_taxi_assets``):
    a uniform piece or a car kit item. Switched off, never removed, so old bills and issues keep its name.
    ``source_code`` is AppSheet's Item Code, by which the history from AppSheet finds it."""
    __tablename__ = "eee_taxi_asset_items"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    category: Mapped[str] = mapped_column(String(20), default="Car kit")   # "Uniform" | "Car kit"
    low_stock: Mapped[int] = mapped_column(Integer, default=0)            # flagged at or below this; 0 = no flag
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    source_code: Mapped[str | None] = mapped_column(String(20), nullable=True, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EeeTaxiAssetDoc(Base):
    """One movement of the driver asset inventory with its item lines (``EeeTaxiAssetLine``):
    ``kind`` "opening" (the physical count stock starts from; one only), "bill" (a purchase: stock in, with
    the bill's photo or PDF) or "issue" (kit given to a driver from the driver master: stock out).

    ``history`` marks AppSheet's past bills and issues: shown (each driver's past kit) but not counted in stock,
    which starts from the opening count.
    """
    __tablename__ = "eee_taxi_asset_docs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    kind: Mapped[str] = mapped_column(String(10), index=True)
    doc_date: Mapped[date] = mapped_column(Date, index=True)
    bill_no: Mapped[str] = mapped_column(String(60), default="")
    vendor: Mapped[str] = mapped_column(String(120), default="")
    driver_id: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)   # Truein ID
    driver_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    driver_name: Mapped[str] = mapped_column(String(120), default="")
    vehicle_no: Mapped[str] = mapped_column(String(20), default="")
    remarks: Mapped[str] = mapped_column(String(500), default="")
    history: Mapped[bool] = mapped_column(Boolean, default=False)
    proof_name: Mapped[str] = mapped_column(String(240), default="")
    proof_type: Mapped[str] = mapped_column(String(40), default="")
    proof_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    proof_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)
    source: Mapped[str] = mapped_column(String(16), default="manual")       # "manual" | "appsheet"
    source_id: Mapped[str | None] = mapped_column(String(40), nullable=True, unique=True)
    source_files: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_by: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EeeTaxiAssetLine(Base):
    """An item line of an asset movement: the quantity and its value (``amount`` = the line's total; a bill's
    as billed, an issue's at the average cost when it was issued, an opening line's as counted)."""
    __tablename__ = "eee_taxi_asset_lines"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    doc_id: Mapped[str] = mapped_column(String(32), ForeignKey("eee_taxi_asset_docs.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[str] = mapped_column(String(32), ForeignKey("eee_taxi_asset_items.id"), index=True)
    quantity: Mapped[int] = mapped_column(Integer)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0"))
    # A bill's line (31 Dec 2026): the GST per cent typed on it and the GST inside ``amount``; 0 when the amount
    # typed was the whole of it. The stock is valued at ``amount``, GST included: it is what was paid.
    gst_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("0"), server_default="0")
    gst_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0"), server_default="0")


class EeeTaxiSalaryGrant(Base):
    """HR's grant of a driver's attendance incentive for a month he fell short of the days to work (the user,
    9 Dec 2026: HR's judgment, with a remark everyone can see). Kept apart from Truein, so a month read again
    from Truein keeps it; the quality incentive then follows its own rules. ``app.services.eee_taxi_salary_grants``."""
    __tablename__ = "eee_taxi_salary_grants"
    __table_args__ = (UniqueConstraint("month", "truein_id", name="uq_salary_grant_month_driver"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    month: Mapped[str] = mapped_column(String(7), index=True)       # "2026-11"
    truein_id: Mapped[str] = mapped_column(String(40))
    remark: Mapped[str] = mapped_column(String(500))
    granted_by: Mapped[str] = mapped_column(String(255))
    granted_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EeeTaxiSalaryAdjustment(Base):
    """HR's adjustment of a driver's final salary for a month (the user, 9 Dec 2026): plus or minus rupees added to
    the Net pay, with a remark everyone sees. One a driver a month; kept apart from Truein like a grant.
    ``app.services.eee_taxi_salary_grants``."""
    __tablename__ = "eee_taxi_salary_adjustments"
    __table_args__ = (UniqueConstraint("month", "truein_id", name="uq_salary_adjustment_month_driver"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    month: Mapped[str] = mapped_column(String(7), index=True)
    truein_id: Mapped[str] = mapped_column(String(40))
    amount: Mapped[int] = mapped_column(Integer)
    remark: Mapped[str] = mapped_column(String(500))
    adjusted_by: Mapped[str] = mapped_column(String(255))
    adjusted_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EeeTaxiSalaryDepartment(Base):
    """The department a driver had in a month whose salary is still open, set by HR when Truein has moved them since (the user,
    28 Dec 2026). Truein keeps today's department alone, and the salary goes by it: a driver of ADHOC in November who took a cab
    on rent in December would have no November pay. One a driver a month. ``app.services.eee_taxi_salary_grants``."""
    __tablename__ = "eee_taxi_salary_departments"
    __table_args__ = (UniqueConstraint("month", "truein_id", name="uq_salary_department_month_driver"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    month: Mapped[str] = mapped_column(String(7), index=True)
    truein_id: Mapped[str] = mapped_column(String(40))
    department: Mapped[str] = mapped_column(String(60))
    set_by: Mapped[str] = mapped_column(String(255))
    set_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EeeTaxiSalaryHold(Base):
    """Rupees of a driver's Net pay that HR holds back in a month whose salary is still open (the user, 28 Dec 2026), with the
    reason. On submitting it stays due and is paid later (``EeeTaxiSalaryPayment``). One a driver a month.
    ``app.services.eee_taxi_salary_grants``."""
    __tablename__ = "eee_taxi_salary_holds"
    __table_args__ = (UniqueConstraint("month", "truein_id", name="uq_salary_hold_month_driver"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    month: Mapped[str] = mapped_column(String(7), index=True)
    truein_id: Mapped[str] = mapped_column(String(40))
    amount: Mapped[int] = mapped_column(Integer)
    remark: Mapped[str] = mapped_column(String(500))
    held_by: Mapped[str] = mapped_column(String(255))
    held_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EeeTaxiSalaryPayment(Base):
    """A payment of salary that was still due after its month was submitted (the user, 28 Dec 2026), with its date and proof.
    Kept by month and driver, apart from the submitted sheet. ``app.services.eee_taxi_salary_payments``."""
    __tablename__ = "eee_taxi_salary_payments"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    month: Mapped[str] = mapped_column(String(7), index=True)
    truein_id: Mapped[str] = mapped_column(String(40))
    driver_name: Mapped[str] = mapped_column(String(120), default="")
    amount: Mapped[int] = mapped_column(Integer)
    paid_on: Mapped[date] = mapped_column(Date)
    remark: Mapped[str] = mapped_column(String(500), default="")
    proof_name: Mapped[str | None] = mapped_column(String(240), nullable=True)
    proof_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    proof_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    proof_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)
    created_by: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EeeTaxiUserGroup(Base):
    """A user type of EEE-Taxi (the user, 9 Dec 2026): Dispatcher, HR, Director, Driver, ... with its rights by
    page (page -> "saed"). A user belongs to one type (``g:<id>`` in their permissions) and can be given more
    on top. ``app.services.eee_user_groups``."""
    __tablename__ = "eee_taxi_user_groups"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    name: Mapped[str] = mapped_column(String(60), unique=True)
    note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    rights: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class EeeTaxiGateEntry(Base):
    """One trip of a cab through the hub gate (EEE-Taxi -> Operations -> IN/OUT; the user, 18 Dec 2026). The guard
    takes it OUT with a driver who has punched in on Truein, with the readings, a checklist and photos, and brings
    the same entry IN when the cab is back, with the readings, the checklist and photos again. AppSheet's
    "Trip Allocation" sheet; ``source_id`` is its Trip ID for the rows loaded from it (photos then stay in AppSheet,
    ``appsheet_photos``). Times are India's, as the guard reads them."""
    __tablename__ = "eee_taxi_gate_entries"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    vehicle_no: Mapped[str] = mapped_column(String(20), index=True)
    driver_key: Mapped[str] = mapped_column(String(40), index=True, default="")
    driver_id: Mapped[str] = mapped_column(String(40), default="")
    driver_name: Mapped[str] = mapped_column(String(120), default="")
    status: Mapped[str] = mapped_column(String(4), index=True)          # "out" until the cab is back, then "in"
    out_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    out_by: Mapped[str] = mapped_column(String(255), default="")
    in_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    in_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # The tracker's odometer and charge at the moment (Intellicar, from the fleet store) and what the guard reads.
    kms_out: Mapped[float | None] = mapped_column(Float, nullable=True)
    kms_out_manual: Mapped[float | None] = mapped_column(Float, nullable=True)
    soc_out: Mapped[int | None] = mapped_column(Integer, nullable=True)
    soc_out_manual: Mapped[int | None] = mapped_column(Integer, nullable=True)
    kms_in: Mapped[float | None] = mapped_column(Float, nullable=True)
    kms_in_manual: Mapped[float | None] = mapped_column(Float, nullable=True)
    soc_in: Mapped[int | None] = mapped_column(Integer, nullable=True)
    soc_in_manual: Mapped[int | None] = mapped_column(Integer, nullable=True)
    checks_out: Mapped[dict] = mapped_column(JSON, default=dict)        # {check key: True/False}
    checks_in: Mapped[dict] = mapped_column(JSON, default=dict)
    remarks_out: Mapped[str] = mapped_column(String(300), default="")
    remarks_in: Mapped[str] = mapped_column(String(300), default="")
    source: Mapped[str] = mapped_column(String(16), default="manual")
    source_id: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    appsheet_photos: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sql_false())
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class EeeTaxiGateFile(Base):
    """A photo of a gate entry: ``phase`` "out" or "in", ``kind`` the side ("front", "left", "right", "back",
    "front_inside", "back_inside", and "dress" on the way out). One a kind a phase; a new one replaces the old.
    Kept like a challan's proof: ``proof_key`` in file storage with a small picture beside it, or ``proof_data``."""
    __tablename__ = "eee_taxi_gate_files"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    entry_id: Mapped[str] = mapped_column(String(32), ForeignKey("eee_taxi_gate_entries.id", ondelete="CASCADE"), index=True)
    phase: Mapped[str] = mapped_column(String(4))
    kind: Mapped[str] = mapped_column(String(20))
    proof_name: Mapped[str] = mapped_column(String(240), default="")
    proof_type: Mapped[str] = mapped_column(String(40), default="")
    proof_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    proof_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EeeTaxiExpenseHead(Base):
    """A sub-category of the Expense master (EEE-Taxi -> Masters; the user, 28 Dec 2026), under Operational Expense or
    Branch Expense (``eee_taxi_expense_master.HEADINGS``). An expense keeps its name and heading."""
    __tablename__ = "eee_taxi_expense_heads"
    __table_args__ = (UniqueConstraint("heading", "name", name="uq_eee_taxi_expense_heads_heading_name"),)   # "Others" is in both

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    heading: Mapped[str] = mapped_column(String(20))      # its category
    name: Mapped[str] = mapped_column(String(60))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class EeeTaxiBranchExpense(Base):
    """A line of the Expense Book (EEE-Taxi -> Accounts; the user, 18 and 28 Dec 2026), entered with its bill and
    approved by the accounts side. ``pay_mode`` says how it is paid: **cash** goes out of the khata book when it is
    approved (``khata_id``), **account** is then paid from the company's account (``paid_on``, ``paid_ref``). A rejected
    one is kept with the reason. AppSheet's "Branch Expense" sheet came in here too (``source_id`` its ID; its bill
    then stays in AppSheet, ``appsheet_bill``)."""
    __tablename__ = "eee_taxi_branch_expenses"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    expense_date: Mapped[date] = mapped_column(Date, index=True)
    branch: Mapped[str] = mapped_column(String(40), default="")
    expense_type: Mapped[str] = mapped_column(String(60))
    maintenance_type: Mapped[str] = mapped_column(String(60), default="")
    amount: Mapped[int] = mapped_column(Integer)
    bill_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    bill_type: Mapped[str] = mapped_column(String(10), default="")
    remarks: Mapped[str] = mapped_column(String(300), default="")
    proof_name: Mapped[str | None] = mapped_column(String(240), nullable=True)
    proof_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    proof_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    proof_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)
    appsheet_bill: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sql_false())
    status: Mapped[str] = mapped_column(String(10), default="pending", index=True)
    entered_by: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    decided_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    decision_note: Mapped[str] = mapped_column(String(300), default="")
    khata_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    heading: Mapped[str] = mapped_column(String(20), default="", server_default="")
    # Whose cash it is: "" the cash in hand, "maint" the maintenance cash (whoever entered it holds that one, 31 Dec 2026).
    wallet: Mapped[str] = mapped_column(String(12), default="", server_default="")
    pay_mode: Mapped[str] = mapped_column(String(10), default="cash", server_default="cash")
    pay_to: Mapped[str] = mapped_column(String(160), default="", server_default="")
    paid_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    paid_ref: Mapped[str] = mapped_column(String(80), default="", server_default="")
    paid_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # The proof of an Account Pay, beside the bill (proof_*): eee_taxi_expenses.Payment reads and writes it.
    pay_proof_name: Mapped[str | None] = mapped_column(String(240), nullable=True)
    pay_proof_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    pay_proof_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    pay_proof_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)
    source: Mapped[str] = mapped_column(String(16), default="manual")
    source_id: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    updated_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class EeeTaxiBranch(Base):
    """A branch of EEE-Taxi as the attendance master keeps it (the user, 20 Dec 2026): where a punch counts.
    Up to two spots a branch -- an office and a hub or parking -- each a point and a radius
    (``app.services.eee_taxi_app_attendance``)."""
    __tablename__ = "eee_taxi_branches"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    order: Mapped[int] = mapped_column(Integer, default=0)
    updated_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    spots: Mapped[list["EeeTaxiBranchSpot"]] = relationship(back_populates="branch", cascade="all, delete-orphan")


class EeeTaxiBranchSpot(Base):
    """One place of a branch a punch counts at: a point and a radius in metres."""
    __tablename__ = "eee_taxi_branch_spots"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    branch_id: Mapped[str] = mapped_column(String(32), ForeignKey("eee_taxi_branches.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(60), default="Main")
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    radius_m: Mapped[int] = mapped_column(Integer, default=150)
    order: Mapped[int] = mapped_column(Integer, default=0)
    branch: Mapped["EeeTaxiBranch"] = relationship(back_populates="spots")


class EeeTaxiShift(Base):
    """The roster: a shift with its hours a day and weekly offs a month, the categories the salary sheet pays
    by. Seeded from what Truein holds on the driver master; owned here once Truein goes."""
    __tablename__ = "eee_taxi_shifts"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    start: Mapped[str] = mapped_column(String(5), default="")     # "08:00", or "" until an admin types it
    end: Mapped[str] = mapped_column(String(5), default="")
    hours: Mapped[int] = mapped_column(Integer, default=12)
    weekly_offs: Mapped[int] = mapped_column(Integer, default=4)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    order: Mapped[int] = mapped_column(Integer, default=0)
    updated_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class EeeTaxiAppPunch(Base):
    """A driver's punch in or out on his own phone (the parallel run beside Truein, 20 Dec 2026). ``punched_at``
    is when the server took it (UTC), ``device_at`` the phone's time, ``day`` India's day it belongs to (an Out
    after midnight belongs to its In). The position, the nearest spot and whether it was within the geofence
    are kept with it; the selfie like a challan's proof, with a small picture beside it."""
    __tablename__ = "eee_taxi_app_punches"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    driver_key: Mapped[str] = mapped_column(String(40), index=True)
    driver_id: Mapped[str] = mapped_column(String(40))
    driver_name: Mapped[str] = mapped_column(String(120), default="")
    kind: Mapped[str] = mapped_column(String(3))
    day: Mapped[date] = mapped_column(Date, index=True)
    punched_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    device_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    accuracy_m: Mapped[int | None] = mapped_column(Integer, nullable=True)
    branch_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    branch_name: Mapped[str] = mapped_column(String(80), default="")
    spot_label: Mapped[str] = mapped_column(String(60), default="")
    distance_m: Mapped[int | None] = mapped_column(Integer, nullable=True)
    within: Mapped[bool] = mapped_column(Boolean, default=False)
    late: Mapped[bool] = mapped_column(Boolean, default=False)
    note: Mapped[str] = mapped_column(String(200), default="")
    proof_name: Mapped[str] = mapped_column(String(240), default="")
    proof_type: Mapped[str] = mapped_column(String(40), default="")
    proof_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    proof_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)
    # HR's hand on it (21 Dec 2026): "phone" is the driver's own punch, "hr" one HR added; a corrected time keeps
    # the original in original_at; a removed punch stays as a row marked removed, so the audit reads.
    source: Mapped[str] = mapped_column(String(10), default="phone")
    original_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    edited_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    edited_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    edit_reason: Mapped[str] = mapped_column(String(200), default="")
    removed: Mapped[bool] = mapped_column(Boolean, default=False)
    removed_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    remove_reason: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EeeTaxiMaintSettings(Base):
    """One row (id 1): the categories of maintenance work the page offers (EEE-Taxi -> Maintenance -> Job cards,
    21 Dec 2026). A master, so nothing is a list in code; seeded with AppSheet's five and Other."""
    __tablename__ = "eee_taxi_maint_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    categories: Mapped[list] = mapped_column(JSON, default=list)
    updated_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class EeeTaxiMechanic(Base):
    """The in-house mechanics an In-House job card is given to (the user, 30 Dec 2026), a master like the workshops."""

    __tablename__ = "eee_taxi_mechanics"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    phone: Mapped[str] = mapped_column(String(20), default="")
    address: Mapped[str] = mapped_column(String(200), default="")
    note: Mapped[str] = mapped_column(String(200), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    order: Mapped[int] = mapped_column(Integer, default=0)
    updated_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EeeTaxiWorkshop(Base):
    """A workshop the cabs go to (the master behind a job card's Outside work), kept on the Job cards page."""
    __tablename__ = "eee_taxi_workshops"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    phone: Mapped[str] = mapped_column(String(20), default="")
    address: Mapped[str] = mapped_column(String(200), default="")
    note: Mapped[str] = mapped_column(String(200), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    order: Mapped[int] = mapped_column(Integer, default=0)
    updated_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EeeTaxiMaintRequest(Base):
    """An issue with a cab, as filed by a driver from his app or by anyone of the office from the page. It waits
    for the maintenance manager (Edit on the Job cards page), who approves it into a job card or declines it
    with a reason; whoever filed it is told either way."""
    __tablename__ = "eee_taxi_maint_requests"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    vehicle_no: Mapped[str] = mapped_column(String(20), index=True)
    category: Mapped[str] = mapped_column(String(60), default="")
    complaint: Mapped[str] = mapped_column(Text, default="")
    driver_id: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    driver_name: Mapped[str] = mapped_column(String(120), default="")
    odometer: Mapped[int | None] = mapped_column(Integer, nullable=True)
    raised_by: Mapped[str] = mapped_column(String(120), default="")
    raised_user_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(10), default="pending", index=True)
    decided_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    decision_note: Mapped[str] = mapped_column(String(300), default="")
    job_card_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class EeeTaxiJobCard(Base):
    """A work order on a cab: Open, At workshop, Ready, Closed, with the odometer when it opened, in-house or at
    a workshop of the master, its lines (parts, labour, other) and the vendor's bill on the card (the copy kept
    like a challan's proof under ``jobs/``). Numbered JC-<year>-<n>."""
    __tablename__ = "eee_taxi_job_cards"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    number: Mapped[str] = mapped_column(String(20), unique=True)
    vehicle_no: Mapped[str] = mapped_column(String(20), index=True)
    driver_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    driver_name: Mapped[str] = mapped_column(String(120), default="")
    category: Mapped[str] = mapped_column(String(60), default="")
    complaint: Mapped[str] = mapped_column(Text, default="")
    odometer: Mapped[int | None] = mapped_column(Integer, nullable=True)
    type: Mapped[str] = mapped_column(String(10), default="Outside")
    workshop_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    workshop_name: Mapped[str] = mapped_column(String(80), default="")
    mechanic_id: Mapped[str | None] = mapped_column(String(32), nullable=True)   # In-House work: the mechanic it is given to
    mechanic_name: Mapped[str] = mapped_column(String(80), default="")
    status: Mapped[str] = mapped_column(String(10), default="open", index=True)
    opened_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    at_workshop_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ready_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    closed_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    verdict: Mapped[str] = mapped_column(String(10), default="")
    remarks: Mapped[str] = mapped_column(Text, default="")
    bill_no: Mapped[str] = mapped_column(String(60), default="")
    bill_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    bill_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)
    bill_gst: Mapped[bool] = mapped_column(Boolean, default=False)
    bill_standing: Mapped[str] = mapped_column(String(10), default="")
    proof_name: Mapped[str] = mapped_column(String(240), default="")
    proof_type: Mapped[str] = mapped_column(String(40), default="")
    proof_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    proof_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)
    # Who pays an Outside bill (30 Dec 2026): "self", the maintenance manager from his wallet, or "account", paid by the
    # accounts manager. The payment's day, reference, proof, and the wallet's khata line when it was his.
    bill_pay_mode: Mapped[str] = mapped_column(String(10), default="", server_default="")
    bill_by: Mapped[str] = mapped_column(String(120), default="", server_default="")
    bill_paid_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    bill_pay_ref: Mapped[str] = mapped_column(String(80), default="", server_default="")
    bill_paid_by: Mapped[str] = mapped_column(String(120), default="", server_default="")
    bill_khata_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    pay_proof_name: Mapped[str | None] = mapped_column(String(240), nullable=True)
    pay_proof_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    pay_proof_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    pay_proof_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)
    cost_total: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)
    request_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_by: Mapped[str] = mapped_column(String(120), default="")
    updated_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EeeTaxiJobCardLine(Base):
    """One line of a job card: a part, labour or another charge, with its quantity and amount."""
    __tablename__ = "eee_taxi_job_card_lines"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    job_card_id: Mapped[str] = mapped_column(String(32), ForeignKey("eee_taxi_job_cards.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(10), default="part")
    description: Mapped[str] = mapped_column(String(200))
    quantity: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=1)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)
    order: Mapped[int] = mapped_column(Integer, default=0)


class EeeTaxiMaintFile(Base):
    """A photo of an issue (``ref_kind`` request) or of a job card's work (``ref_kind`` job), kept like a challan's
    proof under ``maint/`` with a small picture; an issue's photos become its job card's too (``job_card_id``)."""
    __tablename__ = "eee_taxi_maint_files"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    ref_kind: Mapped[str] = mapped_column(String(10))
    ref_id: Mapped[str] = mapped_column(String(32), index=True)
    job_card_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    proof_name: Mapped[str] = mapped_column(String(240), default="")
    proof_type: Mapped[str] = mapped_column(String(40), default="")
    proof_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    proof_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EeeTaxiSpareItem(Base):
    """A spare part or workshop consumable the stores hold (EEE-Taxi -> Maintenance -> Spares, 21 Dec 2026).
    Its own master, apart from the driver's kit: a part has a unit, a part number and a kind of its own, and it
    is consumed by a repair rather than given to a person."""
    __tablename__ = "eee_taxi_spare_items"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    category: Mapped[str] = mapped_column(String(40), default="Part")
    unit: Mapped[str] = mapped_column(String(20), default="piece")
    part_no: Mapped[str] = mapped_column(String(60), default="")
    low_stock: Mapped[int] = mapped_column(Integer, default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class EeeTaxiSpareDoc(Base):
    """A movement of the spares stock: the ``opening`` count (one row, an admin's), a purchase ``bill`` (stock in,
    with its copy) or an ``issue`` (stock out) **against a job card**, which is what ties a part to the cab and
    the repair that used it."""
    __tablename__ = "eee_taxi_spare_docs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    kind: Mapped[str] = mapped_column(String(10), index=True)
    doc_date: Mapped[date] = mapped_column(Date, index=True)
    bill_no: Mapped[str] = mapped_column(String(60), default="")
    vendor: Mapped[str] = mapped_column(String(120), default="")
    job_card_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    job_number: Mapped[str] = mapped_column(String(20), default="")
    vehicle_no: Mapped[str] = mapped_column(String(20), default="")
    remarks: Mapped[str] = mapped_column(String(500), default="")
    proof_name: Mapped[str] = mapped_column(String(240), default="")
    proof_type: Mapped[str] = mapped_column(String(40), default="")
    proof_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    proof_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)
    created_by: Mapped[str] = mapped_column(String(120), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EeeTaxiSpareLine(Base):
    """One item of a spares count, bill or issue: how many and what they are worth (an issue's amount is the
    item's average cost when it went out)."""
    __tablename__ = "eee_taxi_spare_lines"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    doc_id: Mapped[str] = mapped_column(String(32), ForeignKey("eee_taxi_spare_docs.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[str] = mapped_column(String(32), index=True)
    quantity: Mapped[int] = mapped_column(Integer, default=0)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)
