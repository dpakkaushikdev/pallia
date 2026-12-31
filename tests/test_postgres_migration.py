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

import shutil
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
        shutil.rmtree(data_dir, ignore_errors=True)   # 40 to 80 MB a run: 139 of them had filled the disk by 31 Dec 2026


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
    # Later revisions add; none of live's columns moved, but for the tables 0015 drops on purpose (30 Dec 2026).
    dropped = {"eee_taxi_platform_earnings", "eee_taxi_expense_types", "invoices", "lrs"}
    before = ([c for c in before[0] if c[0] not in dropped], [i for i in before[1] if i[0] not in dropped])
    assert set(before[0]) <= set(columns)
    tables = {column[0] for column in before[0]}   # a table a later revision adds brings indexes of its own
    added = {index for table, index in set(indexes) - set(before[1]) if table in tables}
    # 0002 puts the challans' back; 0017 indexes the khata's wallet (30 Dec 2026).
    assert added == {"ix_eee_taxi_challans_debit_month", "ix_eee_taxi_khata_wallet"} and set(before[1]) <= set(indexes)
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


def test_the_masters_become_rows_on_postgres_and_a_save_writes_what_changed(pg_url):
    """Q-18, 25 Dec 2026, on the database the app really runs on: live held 90 cabs and 344 drivers in two JSON values.
    Postgres holds a text to its column's width where SQLite does not, so what the copy must cut is cut here or fails."""
    from sqlalchemy.orm import Session
    from app import migrations
    from app.models import EeeTaxiDriverMaster, EeeTaxiVehicleMaster
    from app.services.eee_taxi_drivers import DRIVERS, DriverRow
    from app.services.eee_taxi_vehicles import VEHICLES, VehicleRow, set_availability
    from tests.test_masters_as_tables import _to_0004
    engine = _database(pg_url, "masters")
    cabs = [VehicleRow(vehicle_no=f"HR55AB{n:04d}", make="TIGOR-EV", availability="Available", insurance_expiry="31/03/2026").model_dump() for n in range(90)]
    men = [DriverRow(driver_id=f"{n:08x}", name=f"DRIVER {n}", truein_id=f"EEED/VK/{n:04d}", status="Active" if n % 3 else "Deactive",
                     room_charge=1500 if n == 7 else 0).model_dump() for n in range(344)]
    odd = [{"driver_id": men[0]["driver_id"], "name": "THE SAME ID AGAIN"}, {"driver_id": "", "name": "NO ID"}, "not a row",
           {"driver_id": "long", "name": "N" * 500, "part_time_share": "many", "room_charge": 9_999_999, "mobile": None, "email": "a\x00b"}]
    _to_0004(engine, men + odd, cabs)
    assert migrations.upgrade(engine)[0] == "0005"   # and whatever came after it
    with engine.begin() as c:
        assert migrations.open_tables(c) == []                     # the two new tables are closed to the public role
        assert migrations.current(c) >= "0005"
    with Session(engine) as db:
        assert [row.model_dump() for row in VEHICLES.read(db)] == cabs
        drivers = DRIVERS.read(db)
        assert [row.model_dump() for row in drivers[:344]] == men
        assert [(row.driver_id, len(row.name), row.part_time_share, row.room_charge, row.email) for row in drivers[344:]] == [("long", 120, 35, 0, "ab")]
        assert db.get(EeeTaxiDriverMaster, 1).rows == men + odd    # the old list was read and not written

        # One column of one cab, then a cab at the head, one left out and the rest in another order.
        assert set_availability(db, "HR55AB0007", False, "guard") is True
        rows = VEHICLES.read(db)
        new = [VehicleRow(vehicle_no="DL01ZZ0001", make="CITREON -EC3"), *reversed(rows[1:])]
        assert VEHICLES.write(db, rows, new, "import") is True
        db.commit()
        assert [row.vehicle_no for row in VEHICLES.read(db)] == [row.vehicle_no for row in new]
        assert next(row for row in VEHICLES.read(db) if row.vehicle_no == "HR55AB0007").availability == "Not Available"
        assert db.get(EeeTaxiVehicleMaster, 1).rows == [row.model_dump() for row in VEHICLES.read(db)]

        # The copy from Truein: it read the drivers, somebody saved meanwhile, and it writes only what Truein changed.
        before = DRIVERS.read(db)
        with Session(engine) as other:
            theirs = DRIVERS.read(other)
            theirs[5].uber_name = "SAVED MEANWHILE"
            DRIVERS.write(other, DRIVERS.read(other), theirs, "hr")
            other.commit()
        after = [row.model_copy() for row in before[1:300]] + [DriverRow(driver_id="fresh001", name="JOINED TODAY", truein_id="EEED/VK/9999")]
        after[1].department = "ADHOC"
        assert DRIVERS.write(db, before, after, "Truein sync") is True
        db.commit()
        now = DRIVERS.read(db)
        assert len(now) == 300 and now[-1].driver_id == "fresh001" and now[1].department == "ADHOC"
        assert next(row for row in now if row.driver_id == theirs[5].driver_id).uber_name == "SAVED MEANWHILE"
        assert db.get(EeeTaxiDriverMaster, 1).rows == [row.model_dump() for row in now]
    engine.dispose()


def test_two_saves_of_a_master_at_once_take_turns(pg_url):
    """One save of a master at a time (the lock on its record). Two copies from Truein in the same moment both hold the
    driver who joined today: he is one row and neither fails, each keeps what it changed, and the old list is not a
    save behind the table."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from sqlalchemy.orm import Session
    from app import migrations
    from app.models import EeeTaxiDriverMaster
    from app.services.eee_taxi_drivers import DRIVERS, DriverRow
    engine = _database(pg_url, "turns")
    migrations.upgrade(engine)
    with Session(engine) as db:
        DRIVERS.write(db, [], [DriverRow(driver_id=f"{n:08x}", name=f"DRIVER {n}") for n in range(20)], "seed")
        db.commit()
    together = Barrier(2)

    def copy(n):
        with Session(engine) as db:
            before = DRIVERS.read(db)
            after = [row.model_copy() for row in before] + [DriverRow(driver_id="joined01", name="JOINED TODAY")]
            after[n].uber_name = f"SAVED BY {n}"
            together.wait(timeout=20)
            DRIVERS.write(db, before, after, f"writer {n}")
            db.commit()

    with ThreadPoolExecutor(2) as pool:
        list(pool.map(copy, (3, 4)))
    with Session(engine) as db:
        now = DRIVERS.read(db)
        assert len(now) == 21 and [row.driver_id for row in now].count("joined01") == 1
        assert (now[3].uber_name, now[4].uber_name) == ("SAVED BY 3", "SAVED BY 4")
        assert db.get(EeeTaxiDriverMaster, 1).rows == [row.model_dump() for row in now]
    engine.dispose()


def test_every_figure_a_page_is_drawn_without_is_read_on_postgres(pg_url):
    """26 Dec 2026: the strip of figures on the six rate cards had never shown on live. Its query named the trip type
    twice, once to read it and once to group by it, and Postgres takes two expressions with parameters of their own for
    two columns, where SQLite groups them. Nobody was told: a figure that cannot be read is logged and its page drawn
    without it. So every figure of that kind is read here, on the database the app runs on, and none may fail."""
    import json
    from loguru import logger
    from sqlalchemy.orm import Session
    from app import migrations
    from app.models import EeeTaxiMisTrip
    from app.services import eee_taxi_about as about
    from app.services import eee_taxi_about_month as about_month
    from app.services import eee_taxi_home_summary as home
    from app.services import eee_taxi_masters_summary as masters
    from app.services import eee_taxi_vehicle_overview as overview
    from app.services.eee_rights import PAGE_KEYS
    from app.services.eee_taxi_drivers import DRIVERS, DriverRow
    from app.services.eee_taxi_mis_query import ist_today
    from app.services.eee_taxi_vehicles import VEHICLES, VehicleRow
    from app.services.rate_cards import cards
    engine = _database(pg_url, "figures")
    migrations.upgrade(engine)
    today, plate = ist_today(), "HR55AB0001"
    first, rights = today.replace(day=1), {key: "saed" for key in PAGE_KEYS}
    driver = DriverRow(driver_id="d1", name="ASHA RANI", truein_id="EEED/VK/0001", status="Active", department="ETS")
    trip = {"driver_id": driver.truein_id, "driver_name": driver.name, "cab_no": plate, "trip_fare": "1800", "total_kms": "42",
            "pickup_time": "09:15", "drop_time": "11:00", "trip_end_date": today.isoformat(), "driver_hours": "3"}
    with Session(engine) as db:
        VEHICLES.write(db, [], [VehicleRow(vehicle_no=plate, make="TIGOR-EV")], "test")
        DRIVERS.write(db, [], [driver], "test")
        db.add_all(EeeTaxiMisTrip(company_name=client, trip_date=today, route_no=f"R{at}", created_by="test", data={**trip, "trip_type": kind})
                   for at, (client, kind) in enumerate([("PWC", "P2P"), ("PWC", "Rental"), ("PWC", "Rental"), ("EY", "P2P"), ("Uber", "")]))
        db.commit()

    def read(get):                      # a session a read, as a request has
        with Session(engine) as db:
            return get(db)
    lines = []
    sink = logger.add(lambda message: lines.append(str(message)), level="WARNING")
    try:
        summary = read(masters.summary)
        strips = {key: read(lambda db, key=key: masters.figures(db, key)) for key in cards()}
        rest = [read(lambda db: home.summary(db, rights)),
                *(read(lambda db, period=period: home.period_block(db, rights, period)) for period in home.PERIODS),
                read(lambda db: overview.overview(db, rights)),
                read(lambda db: about.driver_now(db, rights, driver.truein_id, driver)),
                read(lambda db: about_month.driver_year(db, driver.truein_id, today)),
                read(lambda db: about_month.driver_month(db, rights, driver.truein_id, first, today)),
                read(lambda db: about.cab_now(db, rights, plate)),
                read(lambda db: about_month.cab_year(db, plate, today)),
                read(lambda db: about_month.cab_month(db, rights, plate, first, today))]
    finally:
        logger.remove(sink)
    assert [line for line in lines if "could not be read" in line] == []
    assert '"failed": true' not in json.dumps([summary, strips, rest], default=str)      # a dashboard's mark for a part not read
    assert summary["clients"]["PWC"]["trips"] == 3 and summary["clients"]["PWC"]["types"] == {"P2P": 1, "Rental": 2}
    assert strips["pwc"]["cards"]["pwc"]["trips"] == 3 and strips["pwc"]["cards"]["pwc"]["fare"] == 5400
    assert strips["ey"]["cards"]["ey"]["trips"] == 1 and strips["mongo"]["cards"]["mongo"]["trips"] == 0
