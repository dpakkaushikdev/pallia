"""The schema moves by numbered revisions (Q-6, 24 Dec 2026), not by an ALTER pass at every start.

The rule these hold: **a changed model needs a revision** (``python -m scripts.new_revision "what changed"``). Without
one the column exists in a test's idea of the table and not on live, which is how a deploy breaks.
"""
from __future__ import annotations

import ast
import subprocess
import sys

import pytest
from sqlalchemy import create_engine, inspect, text

from app import migrations, models  # noqa: F401
from app.database import Base


def differences(engine) -> list:
    """What the models have and the database does not, or the other way round."""
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    with engine.connect() as conn:
        return compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)


@pytest.fixture
def engine(tmp_path):
    made = create_engine(f"sqlite:///{(tmp_path / 'schema.db').as_posix()}")
    yield made
    made.dispose()


def test_the_models_and_the_revisions_agree(engine):
    assert migrations.upgrade(engine) == migrations.revisions()
    assert differences(engine) == [], 'a model changed with no revision: python -m scripts.new_revision "what changed"'


def test_a_database_that_is_up_to_date_does_not_even_import_alembic(engine):
    migrations.upgrade(engine)
    probe = ("import sys\nfrom sqlalchemy import create_engine\nfrom app import migrations\n"
             f"assert migrations.upgrade(create_engine({str(engine.url)!r})) == []\nassert 'alembic' not in sys.modules\n")
    done = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-1500:]


def test_older_code_leaves_a_newer_database_alone(engine):
    migrations.upgrade(engine)
    with engine.begin() as conn:
        conn.execute(text("UPDATE alembic_version SET version_num = '9999'"))
    assert migrations.upgrade(engine) == []
    with engine.connect() as conn:
        assert migrations.current(conn) == "9999"


def test_the_revisions_are_one_straight_line_named_by_their_number():
    known = migrations.revisions()
    assert known == [f"{n:04d}" for n in range(1, len(known) + 1)]
    before = None
    for path in sorted((migrations.HERE / "versions").glob("[0-9]*_*.py")):
        named = {node.targets[0].id: ast.literal_eval(node.value) for node in ast.parse(path.read_text(encoding="utf-8")).body
                 if isinstance(node, ast.Assign)}
        assert (named["revision"], named["down_revision"]) == (path.name[:4], before), path.name
        before = named["revision"]


def test_an_old_database_missing_a_column_gets_it_and_keeps_its_rows(engine):
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE eee_taxi_driver_files (driver_key VARCHAR(40) PRIMARY KEY)"))
        conn.execute(text("INSERT INTO eee_taxi_driver_files VALUES ('EEEDVK0001')"))
    migrations.upgrade(engine)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT driver_key, proposal_date FROM eee_taxi_driver_files")).one() == ("EEEDVK0001", "")
        assert inspect(conn).has_table("eee_taxi_mis_trips")


def test_startup_keeps_no_alter_pass_of_its_own():
    code = (migrations.HERE.parent / "database.py").read_text(encoding="utf-8")
    assert "ALTER TABLE" not in code and "create_all" not in code


def test_a_generated_boolean_default_is_one_postgres_takes(tmp_path, monkeypatch):
    """Generated on SQLite, a false default came out as 0, which Postgres refuses: found on the baseline itself."""
    from scripts import new_revision
    monkeypatch.setattr(migrations, "revisions", lambda: [])     # as if nothing had been written: every table is new
    from alembic import command
    written = {}
    real = command.revision

    def into_tmp(config, **kwargs):
        config.set_main_option("version_locations", tmp_path.as_posix())
        written["script"] = real(config, version_path=tmp_path.as_posix(), **kwargs)
    monkeypatch.setattr(command, "revision", into_tmp)
    monkeypatch.setattr(sys, "argv", ["new_revision", "check"])
    new_revision.main()
    code = next(tmp_path.glob("*.py")).read_text(encoding="utf-8")
    assert "sa.Boolean(), server_default=sa.false()" in code
    assert "sa.Boolean(), server_default=sa.text(" not in code
