"""Run the startup migration against a real Postgres server.

The app stores its data in Supabase Postgres, but tests normally run on
SQLite. SQLite ignores VARCHAR widths while Postgres enforces them, so a
column that is too narrow passes every SQLite test and then fails in
production with StringDataRightTruncation. That is exactly what happened when
the 18-character status 'awaiting_signature' met a VARCHAR(16) column.

This test rebuilds the old schema on a throwaway Postgres, proves the old
schema rejects the new value, runs the startup upgrade, and checks the value stores
cleanly afterwards with existing rows intact.

Requires the `pgserver` package, which ships Postgres binaries:
    pip install pgserver
The test skips when it is not installed, so it never blocks a normal run.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

pgserver = pytest.importorskip("pgserver", reason="pgserver not installed")

from sqlalchemy import create_engine, inspect, text  # noqa: E402

OLD_BATCHES = """
    CREATE TABLE eee_taxi_batches (
        id VARCHAR(32) PRIMARY KEY,
        status VARCHAR(16),
        invoice_date DATE,
        start_suffix INTEGER,
        total_rows INTEGER,
        csv_filename VARCHAR(255),
        created_at TIMESTAMP
    )"""

OLD_INVOICES = """
    CREATE TABLE eee_taxi_invoices (
        id VARCHAR(32) PRIMARY KEY,
        batch_id VARCHAR(32) REFERENCES eee_taxi_batches(id) ON DELETE CASCADE,
        row_index INTEGER,
        invoice_no VARCHAR(32),
        entity_name VARCHAR(255),
        client_gstin VARCHAR(20),
        booking_type VARCHAR(16),
        status VARCHAR(16),
        pdf_path VARCHAR(512),
        signed_pdf_path VARCHAR(512),
        error_message TEXT,
        created_at TIMESTAMP
    )"""


def _width(engine, table: str, column: str):
    with engine.connect() as c:
        col = next(x for x in inspect(c).get_columns(table) if x["name"] == column)
        return getattr(col["type"], "length", None)


@pytest.fixture(scope="module")
def pg_url():
    data_dir = Path(tempfile.mkdtemp(prefix="pallia_pgtest_"))
    server = pgserver.get_server(str(data_dir))
    try:
        yield server.get_uri().replace("postgresql://", "postgresql+psycopg://")
    finally:
        server.cleanup()


def test_startup_migration_widens_status_and_keeps_data(pg_url):
    engine = create_engine(pg_url)
    with engine.connect() as c:
        c.execute(text(OLD_BATCHES))
        c.execute(text(OLD_INVOICES))
        c.execute(text("INSERT INTO eee_taxi_batches (id, status) VALUES ('b1','processing')"))
        c.execute(text("INSERT INTO eee_taxi_invoices (id, batch_id, status) VALUES ('i1','b1','pending')"))
        c.commit()

    assert _width(engine, "eee_taxi_invoices", "status") == 16

    # The old schema must genuinely reject the new status, or this test proves nothing.
    from sqlalchemy.exc import DataError
    with pytest.raises(DataError):
        with engine.connect() as c:
            c.execute(text("UPDATE eee_taxi_invoices SET status='awaiting_signature' WHERE id='i1'"))
            c.commit()

    # Run the app's startup path against this database, which has tables and no version: it is adopted.
    from app import migrations
    assert migrations.upgrade(engine) == migrations.revisions()

    assert _width(engine, "eee_taxi_invoices", "status") >= 18
    assert _width(engine, "eee_taxi_batches", "status") >= 18

    with engine.connect() as c:
        c.execute(text("UPDATE eee_taxi_invoices SET status='awaiting_signature' WHERE id='i1'"))
        c.execute(text("UPDATE eee_taxi_batches  SET status='awaiting_signature' WHERE id='b1'"))
        c.commit()
        assert c.execute(text("SELECT status FROM eee_taxi_invoices WHERE id='i1'")).scalar() \
            == "awaiting_signature"
        assert c.execute(text("SELECT count(*) FROM eee_taxi_invoices")).scalar() == 1

        inv_cols = {x["name"] for x in inspect(c).get_columns("eee_taxi_invoices")}
        batch_cols = {x["name"] for x in inspect(c).get_columns("eee_taxi_batches")}
    assert {"pdf_data", "signed_pdf_data", "sig_box"} <= inv_cols
    assert {"sign_mode", "csv_data", "calc_csv_data", "card_fare_rows", "rates_snapshot"} <= batch_cols

    # Startup runs on every cold boot, so it has to be safe to repeat.
    assert migrations.upgrade(engine) == []
    assert _width(engine, "eee_taxi_invoices", "status") >= 18


def _database(pg_url, name):
    admin = create_engine(pg_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f"CREATE DATABASE {name}"))
    admin.dispose()
    return create_engine(admin.url.set(database=name))


def test_the_revisions_build_on_postgres_what_the_models_say(pg_url):
    from tests.test_migrations import differences
    from app import migrations
    engine = _database(pg_url, "fresh")
    assert migrations.upgrade(engine) == migrations.revisions()
    assert differences(engine) == []
    engine.dispose()


def test_a_database_like_live_is_adopted_and_keeps_its_columns_and_rows(pg_url):
    """Live on 24 Dec 2026: every table and column there, a few indexes missing, no version number."""
    from alembic import command
    from app import migrations
    engine = _database(pg_url, "live")
    with engine.begin() as c:
        command.upgrade(migrations.config(c), "0001")
        c.execute(text("DROP TABLE alembic_version"))
        c.execute(text("DROP INDEX ix_eee_taxi_challans_debit_month"))
        c.execute(text("INSERT INTO eee_taxi_mis_clients (name, created_by, created_at) VALUES ('PWC', 'a', now())"))

    def shape():
        with engine.connect() as c:
            return (sorted(map(tuple, c.execute(text("SELECT table_name, column_name, data_type, is_nullable FROM information_schema.columns "
                                                     "WHERE table_schema = 'public' AND table_name <> 'alembic_version'")))),
                    sorted(map(tuple, c.execute(text("SELECT tablename, indexname FROM pg_indexes WHERE schemaname = 'public' AND tablename <> 'alembic_version'")))))
    before = shape()
    assert migrations.upgrade(engine) == migrations.revisions()
    columns, indexes = shape()
    assert set(before[0]) <= set(columns)     # later revisions add; none of live's columns moved
    tables = {column[0] for column in before[0]}   # a table a later revision adds brings indexes of its own
    added = {index for table, index in set(indexes) - set(before[1]) if table in tables}
    assert added == {"ix_eee_taxi_challans_debit_month"} and set(before[1]) <= set(indexes)   # 0002 puts it back
    with engine.connect() as c:
        assert migrations.current(c) == migrations.revisions()[-1]
        assert c.execute(text("SELECT count(*) FROM eee_taxi_mis_clients")).scalar() == 1
    engine.dispose()


def test_two_instances_starting_together_run_the_revisions_once(pg_url):
    from concurrent.futures import ThreadPoolExecutor
    from app import migrations
    first = _database(pg_url, "race")
    second = create_engine(first.url)
    with ThreadPoolExecutor(2) as pool:
        done = list(pool.map(migrations.upgrade, (first, second)))
    assert sorted(done) == [[], migrations.revisions()]
    first.dispose(), second.dispose()


def test_the_public_role_reads_and_writes_nothing_and_the_app_still_does(pg_url):
    """Supabase serves the public schema over HTTP as the role anon and grants it every table (24 Dec 2026: 61 of live's
    62 tables, users among them, were open to anyone with the project's public key)."""
    from sqlalchemy.orm import Session
    from app import migrations
    from app.models import EeeTaxiMisClient
    engine = _database(pg_url, "supa")
    with engine.begin() as c:
        c.execute(text("CREATE ROLE anon NOLOGIN"))
        c.execute(text("CREATE ROLE app_owner NOLOGIN NOSUPERUSER NOBYPASSRLS"))   # stricter than live's, which bypasses
        c.execute(text("GRANT ALL ON SCHEMA public TO anon, app_owner"))
        c.execute(text("ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO anon"))
    migrations.upgrade(engine)
    with engine.begin() as c:
        assert migrations.open_tables(c) == []
        c.execute(text("ALTER TABLE eee_taxi_mis_clients OWNER TO app_owner"))
    with Session(engine) as db:
        db.execute(text("SET LOCAL ROLE app_owner"))
        db.add(EeeTaxiMisClient(name="PWC", created_by="a"))
        db.commit()
        db.execute(text("SET LOCAL ROLE app_owner"))
        assert db.query(EeeTaxiMisClient).count() == 1        # the owner, as the app is
    with engine.connect() as c:
        c.execute(text("SET LOCAL ROLE anon"))
        assert c.execute(text("SELECT count(*) FROM eee_taxi_mis_clients")).scalar() == 0
        assert c.execute(text("DELETE FROM eee_taxi_mis_clients")).rowcount == 0
        with pytest.raises(Exception, match="row-level security"):
            c.execute(text("INSERT INTO eee_taxi_mis_clients (name, created_by, created_at) VALUES ('X', 'x', now())"))
    # A table a later revision adds comes up open, and is closed in the same upgrade.
    with engine.begin() as c:
        c.execute(text("CREATE TABLE later (id INTEGER)"))
        assert migrations.close_tables(c) == ["later"]
    engine.dispose()
