"""SQLAlchemy engine + session factory.

We use SQLite for the MVP. Switching to PostgreSQL later only requires
changing DATABASE_URL in `.env` — no code changes here.
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from loguru import logger
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    """Base class for all ORM models."""


_db_url = settings.sqlalchemy_database_url

if _db_url.startswith("sqlite"):
    # `check_same_thread=False` is required because FastAPI background tasks
    # and the async worker access the connection from different threads.
    _connect_args = {"check_same_thread": False}
else:
    # Supabase's transaction pooler (port 6543) hands each transaction a
    # different backend, so server-side prepared statements must be off.
    _connect_args = {"prepare_threshold": None}

# The pool is small and fails fast on Postgres (24 Dec 2026). SQLAlchemy's defaults -- 5 connections plus 10 of
# overflow, a 30 s wait for one -- let a single serverless instance take every backend the pooler has (it showed 15
# on both mornings the app stopped) and then hang every request for half a minute. Two plus three is enough for the
# few requests one instance serves at once; a request that cannot get one in 10 s is answered 503 (app.main) instead
# of pinning a function for the pooler's sake; a connection idle for 5 minutes is dropped before Supavisor drops it.
_pool = {} if _db_url.startswith("sqlite") else {"pool_size": 2, "max_overflow": 3, "pool_timeout": 10, "pool_recycle": 300}

engine = create_engine(
    _db_url,
    echo=False,
    future=True,
    connect_args=_connect_args,
    # Pooled Supabase connections can be dropped while idle; test before use.
    pool_pre_ping=not _db_url.startswith("sqlite"),
    **_pool,
)

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def init_db() -> None:
    """Create tables if they don't exist. Idempotent — safe to call on every startup."""
    from app import models  # noqa: F401

    settings.ensure_dirs()
    Base.metadata.create_all(bind=engine)
    _migrate_existing_db()
    _seed_rate_cards()


def _seed_rate_cards() -> None:
    """The six rate cards written from the code's figures the first time, so every reader prices from the row
    (``app.services.rate_cards``, 24 Dec 2026). Imported here, not at the top: the services import this module."""
    from app.services.rate_cards import seed_rate_cards
    with SessionLocal() as db:
        seeded = seed_rate_cards(db)
    if seeded:
        logger.info("Rate cards seeded from the code's figures: {}", ", ".join(seeded))


def _widen_varchar_columns(conn, inspector) -> None:
    """Grow VARCHAR columns whose declared width no longer fits their values.

    ``create_all`` never alters an existing table, so a column keeps the width
    it was first created with. Postgres rejects anything longer
    (StringDataRightTruncation); SQLite ignores VARCHAR widths entirely, which
    is exactly why this has to be checked rather than assumed from local runs.
    """
    from sqlalchemy import text

    if conn.dialect.name == "sqlite":
        return   # SQLite does not enforce VARCHAR lengths

    # (table, column, required width) — driven by the longest enum value stored.
    wanted = [
        ("eee_taxi_batches",  "status", 24),   # 'awaiting_signature' is 18
        ("eee_taxi_invoices", "status", 24),
    ]
    tables = set(inspector.get_table_names())
    for table, column, width in wanted:
        if table not in tables:
            continue
        col = next((c for c in inspector.get_columns(table) if c["name"] == column), None)
        if col is None:
            continue
        current = getattr(col["type"], "length", None)
        if current is not None and current < width:
            conn.execute(text(f"ALTER TABLE {table} ALTER COLUMN {column} TYPE VARCHAR({width})"))
            conn.commit()
            logger.info("Widened {}.{} from VARCHAR({}) to VARCHAR({})",
                        table, column, current, width)


def _migrate_existing_db() -> None:
    """Add columns introduced after initial deploy without dropping existing data."""
    from sqlalchemy import JSON, Date, DateTime, LargeBinary, inspect, text

    with engine.connect() as conn:
        inspector = inspect(conn)
        if "users" in inspector.get_table_names():
            existing = {c["name"] for c in inspector.get_columns("users")}
            if "permissions" not in existing:
                conn.execute(text("ALTER TABLE users ADD COLUMN permissions JSON"))
            if "full_name" not in existing:
                conn.execute(text("ALTER TABLE users ADD COLUMN full_name VARCHAR(128)"))
            # A driver's own login (15 Dec 2026): which driver the account is, and his password for the admin to see.
            if "driver_id" not in existing:
                conn.execute(text("ALTER TABLE users ADD COLUMN driver_id VARCHAR(40)"))
                conn.execute(text("CREATE INDEX IF NOT EXISTS ix_users_driver_id ON users (driver_id)"))
            if "driver_password" not in existing:
                conn.execute(text("ALTER TABLE users ADD COLUMN driver_password VARCHAR(128)"))
            # Wrong passwords in a row and the lock they earn (18 Dec 2026).
            if "failed_logins" not in existing:
                conn.execute(text("ALTER TABLE users ADD COLUMN failed_logins INTEGER NOT NULL DEFAULT 0"))
            if "locked_until" not in existing:
                conn.execute(text(f"ALTER TABLE users ADD COLUMN locked_until {DateTime().compile(dialect=engine.dialect)}"))
            conn.commit()
        if "api_usage_events" in inspector.get_table_names():
            existing = {c["name"] for c in inspector.get_columns("api_usage_events")}
            # How long each request took (24 Dec 2026): the one figure the log lacked on both outage mornings.
            if "duration_ms" not in existing:
                conn.execute(text("ALTER TABLE api_usage_events ADD COLUMN duration_ms INTEGER"))
            conn.commit()
        if "external_api_events" in inspector.get_table_names():
            existing = {c["name"] for c in inspector.get_columns("external_api_events")}
            if "user_id" not in existing:
                conn.execute(text("ALTER TABLE external_api_events ADD COLUMN user_id VARCHAR(32) REFERENCES users(id) ON DELETE SET NULL"))
            if "charge_amount" not in existing:
                conn.execute(text("ALTER TABLE external_api_events ADD COLUMN charge_amount NUMERIC(12, 2)"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_external_api_events_user_id ON external_api_events (user_id)"))
            conn.commit()
        if "pallia_vehicle_master" in inspector.get_table_names():
            existing = {c["name"] for c in inspector.get_columns("pallia_vehicle_master")}
            if "api_rates" not in existing:
                conn.execute(text("ALTER TABLE pallia_vehicle_master ADD COLUMN api_rates JSON"))
            if "api_rates_updated_by" not in existing:
                conn.execute(text("ALTER TABLE pallia_vehicle_master ADD COLUMN api_rates_updated_by VARCHAR(255)"))
            if "api_rates_updated_at" not in existing:
                datetime_type = DateTime().compile(dialect=engine.dialect)
                conn.execute(text(f"ALTER TABLE pallia_vehicle_master ADD COLUMN api_rates_updated_at {datetime_type}"))
            if "wallet_balance" not in existing:
                conn.execute(text("ALTER TABLE pallia_vehicle_master ADD COLUMN wallet_balance NUMERIC(12, 2) NOT NULL DEFAULT 56220.51"))
            conn.commit()
        if "eee_taxi_rate_card" in inspector.get_table_names():
            existing = {c["name"] for c in inspector.get_columns("eee_taxi_rate_card")}
            if "edit_password_hash" not in existing:
                conn.execute(text("ALTER TABLE eee_taxi_rate_card ADD COLUMN edit_password_hash VARCHAR(255)"))
            conn.commit()
        # Browser-side USB signing (Vercel): PDF bytes + signature box stored in DB.
        binary_type = LargeBinary().compile(dialect=engine.dialect)
        json_type = JSON().compile(dialect=engine.dialect)
        if "eee_taxi_batches" in inspector.get_table_names():
            existing = {c["name"] for c in inspector.get_columns("eee_taxi_batches")}
            if "client_profile" not in existing:
                conn.execute(text("ALTER TABLE eee_taxi_batches ADD COLUMN client_profile VARCHAR(16) NOT NULL DEFAULT 'pwc'"))
            if "sign_mode" not in existing:
                conn.execute(text("ALTER TABLE eee_taxi_batches ADD COLUMN sign_mode VARCHAR(16)"))
            if "created_by" not in existing:
                conn.execute(text("ALTER TABLE eee_taxi_batches ADD COLUMN created_by VARCHAR(255)"))
            if "csv_data" not in existing:
                conn.execute(text(f"ALTER TABLE eee_taxi_batches ADD COLUMN csv_data {binary_type}"))
            if "calc_csv_data" not in existing:
                conn.execute(text(f"ALTER TABLE eee_taxi_batches ADD COLUMN calc_csv_data {binary_type}"))
            if "card_fare_rows" not in existing:
                conn.execute(text(f"ALTER TABLE eee_taxi_batches ADD COLUMN card_fare_rows {json_type}"))
            if "rates_snapshot" not in existing:
                conn.execute(text(f"ALTER TABLE eee_taxi_batches ADD COLUMN rates_snapshot {json_type}"))
            if "client_master_snapshot" not in existing:
                conn.execute(text(f"ALTER TABLE eee_taxi_batches ADD COLUMN client_master_snapshot {json_type}"))
            conn.commit()
        if "eee_taxi_invoices" in inspector.get_table_names():
            existing = {c["name"] for c in inspector.get_columns("eee_taxi_invoices")}
            if "signed_invoice_data" not in existing:
                conn.execute(text(f"ALTER TABLE eee_taxi_invoices ADD COLUMN signed_invoice_data {binary_type}"))
            if "document_zip_data" not in existing:
                conn.execute(text(f"ALTER TABLE eee_taxi_invoices ADD COLUMN document_zip_data {binary_type}"))
            if "pdf_data" not in existing:
                conn.execute(text(f"ALTER TABLE eee_taxi_invoices ADD COLUMN pdf_data {binary_type}"))
            if "signed_pdf_data" not in existing:
                conn.execute(text(f"ALTER TABLE eee_taxi_invoices ADD COLUMN signed_pdf_data {binary_type}"))
            if "sig_box" not in existing:
                conn.execute(text(f"ALTER TABLE eee_taxi_invoices ADD COLUMN sig_box {json_type}"))
            if "seq" not in existing:
                conn.execute(text("ALTER TABLE eee_taxi_invoices ADD COLUMN seq INTEGER"))
            if "route_no" not in existing:
                conn.execute(text("ALTER TABLE eee_taxi_invoices ADD COLUMN route_no VARCHAR(64)"))
            if "tally_exported_at" not in existing:
                datetime_type = DateTime().compile(dialect=engine.dialect)
                conn.execute(text(f"ALTER TABLE eee_taxi_invoices ADD COLUMN tally_exported_at {datetime_type}"))
            if "generating_at" not in existing:
                datetime_type = DateTime().compile(dialect=engine.dialect)
                conn.execute(text(f"ALTER TABLE eee_taxi_invoices ADD COLUMN generating_at {datetime_type}"))
            for column in ("pdf_key", "signed_pdf_key", "signed_invoice_key"):
                if column not in existing:
                    conn.execute(text(f"ALTER TABLE eee_taxi_invoices ADD COLUMN {column} VARCHAR(255)"))
            conn.commit()
        if "eee_taxi_document_files" in inspector.get_table_names():
            existing = {c["name"] for c in inspector.get_columns("eee_taxi_document_files")}
            if "storage_key" not in existing:
                conn.execute(text("ALTER TABLE eee_taxi_document_files ADD COLUMN storage_key VARCHAR(255)"))
            conn.commit()

        if "eee_taxi_document_entries" in inspector.get_table_names():
            existing = {c["name"] for c in inspector.get_columns("eee_taxi_document_entries")}
            date_type = Date().compile(dialect=engine.dialect)
            datetime_type = DateTime().compile(dialect=engine.dialect)
            for column, definition in {
                "document_date": date_type,
                "is_saved": "BOOLEAN NOT NULL DEFAULT TRUE",
                "edit_protected": "BOOLEAN NOT NULL DEFAULT TRUE",
                "edited_by": "VARCHAR(255)", "edited_at": datetime_type,
                "revision": "INTEGER NOT NULL DEFAULT 1", "used_revision": "INTEGER NOT NULL DEFAULT 0",
                "used_at": datetime_type, "used_invoice_no": "VARCHAR(64)",
            }.items():
                if column not in existing:
                    conn.execute(text(f"ALTER TABLE eee_taxi_document_entries ADD COLUMN {column} {definition}"))
            conn.commit()

        if "eee_taxi_driver_master" in inspector.get_table_names():
            existing = {c["name"] for c in inspector.get_columns("eee_taxi_driver_master")}
            datetime_type = DateTime().compile(dialect=engine.dialect)
            for column, kind in (("synced_at", datetime_type), ("sync_error", "VARCHAR(255)"),
                                 ("attendance", JSON().compile(dialect=engine.dialect)), ("attendance_at", datetime_type)):
                if column not in existing:
                    conn.execute(text(f"ALTER TABLE eee_taxi_driver_master ADD COLUMN {column} {kind}"))
            conn.commit()

        if "eee_taxi_challans" in inspector.get_table_names():
            existing = {c["name"] for c in inspector.get_columns("eee_taxi_challans")}
            datetime_type = DateTime().compile(dialect=engine.dialect)
            for column, kind in (("paid_at", datetime_type), ("paid_by", "VARCHAR(255)"), ("proof_name", "VARCHAR(240)"),
                                 ("proof_type", "VARCHAR(40)"), ("proof_key", "VARCHAR(255)"),
                                 ("proof_data", LargeBinary().compile(dialect=engine.dialect)),
                                 ("debit_month", "VARCHAR(7)"), ("debited_in", "VARCHAR(32)")):
                if column not in existing:
                    conn.execute(text(f"ALTER TABLE eee_taxi_challans ADD COLUMN {column} {kind}"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_eee_taxi_challans_updated_at ON eee_taxi_challans (updated_at)"))
            conn.commit()

        if "eee_taxi_notifications" in inspector.get_table_names():
            existing = {c["name"] for c in inspector.get_columns("eee_taxi_notifications")}
            if "user_id" not in existing:   # notes to office users (18 Dec 2026): an expense to clear, an expense cleared
                conn.execute(text("ALTER TABLE eee_taxi_notifications ADD COLUMN user_id VARCHAR(32)"))
        # App punches (20 Dec 2026): HR's corrections, additions and removals with their reason (21 Dec 2026).
        if "eee_taxi_app_punches" in inspector.get_table_names():
            existing = {c["name"] for c in inspector.get_columns("eee_taxi_app_punches")}
            for name, kind in (("source", "VARCHAR(10) DEFAULT 'phone'"), ("original_at", "TIMESTAMP"), ("edited_by", "VARCHAR(120)"),
                               ("edited_at", "TIMESTAMP"), ("edit_reason", "VARCHAR(200) DEFAULT ''"), ("removed", "BOOLEAN DEFAULT FALSE"),
                               ("removed_by", "VARCHAR(120)"), ("removed_at", "TIMESTAMP"), ("remove_reason", "VARCHAR(200) DEFAULT ''")):
                if name not in existing:
                    conn.execute(text(f"ALTER TABLE eee_taxi_app_punches ADD COLUMN {name} {kind}"))
        # Driver Hiring (24 Dec 2026): the proposal date, a typed detail beside the others.
        if "eee_taxi_driver_files" in inspector.get_table_names():
            existing = {c["name"] for c in inspector.get_columns("eee_taxi_driver_files")}
            if "proposal_date" not in existing:
                conn.execute(text("ALTER TABLE eee_taxi_driver_files ADD COLUMN proposal_date VARCHAR(10) DEFAULT ''"))
        if "eee_taxi_driver_entries" in inspector.get_table_names():
            existing = {c["name"] for c in inspector.get_columns("eee_taxi_driver_entries")}
            if "section" not in existing:
                # Maintenance debits moved to Maintenance -> Maintenance Debit (the user, 7 Dec 2026). The ones already
                # there keep coming off the salary of the month they are dated in: that month is their debit month.
                month = "to_char(entry_at, 'YYYY-MM')" if conn.dialect.name == "postgresql" else "strftime('%Y-%m', entry_at)"
                conn.execute(text("ALTER TABLE eee_taxi_driver_entries ADD COLUMN section VARCHAR(16)"))
                conn.execute(text("ALTER TABLE eee_taxi_driver_entries ADD COLUMN debit_month VARCHAR(7)"))
                conn.execute(text(f"UPDATE eee_taxi_driver_entries SET section = 'maintenance', debit_month = {month} "
                                  "WHERE amount_type = 'Debit' AND reason IN ('First Accident', 'Second Accident', "
                                  "'Third Accident', 'Accident/Incident', 'Maintenance')"))
            for column, kind in (("settled_in", "VARCHAR(32)"), ("settled_as", "VARCHAR(12)")):
                if column not in existing:
                    conn.execute(text(f"ALTER TABLE eee_taxi_driver_entries ADD COLUMN {column} {kind}"))
            conn.commit()
        if "eee_taxi_vehicle_master" in inspector.get_table_names():
            existing = {c["name"] for c in inspector.get_columns("eee_taxi_vehicle_master")}
            # The dispatchers a cab can be assigned to (18 Dec 2026).
            if "dispatchers" not in existing:
                conn.execute(text("ALTER TABLE eee_taxi_vehicle_master ADD COLUMN dispatchers JSON"))
            conn.commit()
        if "eee_taxi_vehicle_state" in inspector.get_table_names():
            existing = {c["name"] for c in inspector.get_columns("eee_taxi_vehicle_state")}
            # The position in words, reverse geocoded once a spot (the vehicle master, 18 Dec 2026).
            if "place" not in existing:
                conn.execute(text("ALTER TABLE eee_taxi_vehicle_state ADD COLUMN place VARCHAR(200)"))
            if "place_lat" not in existing:
                conn.execute(text("ALTER TABLE eee_taxi_vehicle_state ADD COLUMN place_lat FLOAT"))
            if "place_lng" not in existing:
                conn.execute(text("ALTER TABLE eee_taxi_vehicle_state ADD COLUMN place_lng FLOAT"))
            conn.commit()

        if "eee_taxi_debit_credit_types" in inspector.get_table_names():
            existing = {c["name"] for c in inspector.get_columns("eee_taxi_debit_credit_types")}
            if "maintenance" not in existing:
                conn.execute(text("ALTER TABLE eee_taxi_debit_credit_types ADD COLUMN maintenance BOOLEAN NOT NULL DEFAULT FALSE"))
                conn.execute(text("UPDATE eee_taxi_debit_credit_types SET maintenance = TRUE WHERE amount_type = 'Debit' "
                                  "AND code IN ('1001', '1002', '1006', '1017', '1020')"))
            if "section" not in existing:
                conn.execute(text("ALTER TABLE eee_taxi_debit_credit_types ADD COLUMN section VARCHAR(16)"))
                conn.execute(text("UPDATE eee_taxi_debit_credit_types SET section = 'maintenance' WHERE maintenance = TRUE"))
            if "affects_quality" not in existing:
                conn.execute(text("ALTER TABLE eee_taxi_debit_credit_types ADD COLUMN affects_quality BOOLEAN NOT NULL DEFAULT FALSE"))
                # The user, 7 Dec 2026: debits of 200 do not cost the quality incentive, the other debits do.
                # A salary advance is not a penalty, so it starts at No (an admin can change any line).
                conn.execute(text("UPDATE eee_taxi_debit_credit_types SET affects_quality = TRUE WHERE amount_type = 'Debit' "
                                  "AND COALESCE(amount, 0) <> 200 AND name <> 'Salary Advance'"))
            conn.commit()

        if "eee_taxi_mis_trips" in inspector.get_table_names():
            existing = {c["name"] for c in inspector.get_columns("eee_taxi_mis_trips")}
            if "in_pipeline" not in existing:
                conn.execute(text("ALTER TABLE eee_taxi_mis_trips ADD COLUMN in_pipeline BOOLEAN NOT NULL DEFAULT FALSE"))
                conn.commit()
            # Route numbers repeat daily for most clients, so the first version's
            # one-route-per-client rule is dropped (SQLite cannot drop a constraint;
            # only old local databases keep it).
            if conn.dialect.name != "sqlite":
                conn.execute(text("ALTER TABLE eee_taxi_mis_trips DROP CONSTRAINT IF EXISTS uq_eee_mis_company_route"))
                conn.execute(text("CREATE INDEX IF NOT EXISTS ix_eee_taxi_mis_trips_route_no ON eee_taxi_mis_trips (route_no)"))
                conn.commit()

        if "eee_taxi_driver_docs" in inspector.get_table_names():
            # One document a kind on a driver's hiring file ("additional" may be several). create_all makes this
            # index with a new table; a table made before the index was added gets it here.
            conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ux_eee_taxi_driver_docs_one_a_kind "
                              "ON eee_taxi_driver_docs (driver_key, kind) WHERE kind != 'additional'"))
            conn.commit()

        if "eee_taxi_rental_drivers" in inspector.get_table_names():
            # The deposit's refund (15 Dec 2026), added after the table first went live.
            existing = {c["name"] for c in inspector.get_columns("eee_taxi_rental_drivers")}
            if "refund_amount" not in existing:
                conn.execute(text("ALTER TABLE eee_taxi_rental_drivers ADD COLUMN refund_amount INTEGER NOT NULL DEFAULT 0"))
            if "refunded_on" not in existing:
                conn.execute(text("ALTER TABLE eee_taxi_rental_drivers ADD COLUMN refunded_on DATE"))
            if "refund_note" not in existing:
                conn.execute(text("ALTER TABLE eee_taxi_rental_drivers ADD COLUMN refund_note VARCHAR(200) NOT NULL DEFAULT ''"))
            conn.commit()

        _widen_varchar_columns(conn, inspect(conn))
        # external_api_events is created by create_all; no ALTER TABLE needed


def get_db() -> Iterator[Session]:
    """FastAPI dependency that yields a session and closes it on response end."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope() -> Iterator[Session]:
    """For use outside FastAPI (worker, scripts). Commits or rolls back automatically."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
