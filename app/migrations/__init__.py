"""The database schema, by numbered revision (Alembic; Q-6, 24 Dec 2026).

Before this the schema was ``create_all`` plus 56 ALTER TABLE checks that read the whole catalogue on every cold start,
with nothing to say which version a database was at. Now ``versions/`` holds one file a change, ``NNNN_what.py``, in one
straight line, and ``alembic_version`` in the database says which is the last one it has.

``upgrade`` runs at startup (``app.database.init_db``). Up to date is one read and Alembic is not even imported. Behind,
the missing revisions run in one transaction under an advisory lock, so two instances starting together cannot both run
them, and a revision that fails leaves the schema as it was.

A changed model needs a revision: ``python -m scripts.new_revision "what changed"`` writes it (never against live).
``tests/test_migrations.py`` fails when the models and the revisions disagree.
"""
from __future__ import annotations

from pathlib import Path

from loguru import logger
from sqlalchemy import inspect, text

HERE = Path(__file__).parent
LOCK_KEY = 20261224   # any fixed number; only this module takes it


def revisions(folder: Path = HERE / "versions") -> list[str]:
    """Every revision's number, oldest first, off the file names: no Alembic import."""
    return sorted(path.name.split("_")[0] for path in folder.glob("[0-9]*_*.py"))


def current(conn) -> str | None:
    """The revision the database is at; None when it has never had one."""
    if not inspect(conn).has_table("alembic_version"):
        return None
    return conn.execute(text("SELECT version_num FROM alembic_version")).scalar()


def config(conn=None):
    from alembic.config import Config
    made = Config()
    made.set_main_option("script_location", str(HERE).replace("%", "%%"))
    made.attributes["connection"] = conn
    return made


def open_tables(conn) -> list[str]:
    """The public tables whose row-level security is off."""
    return list(conn.execute(text("SELECT relname FROM pg_class WHERE relnamespace = 'public'::regnamespace "
                                  "AND relkind IN ('r', 'p') AND NOT relrowsecurity ORDER BY relname")).scalars())


def close_tables(conn) -> list[str]:
    """Row-level security on for every public table, with no policy: nobody but the owner and the service role reads
    or writes a row. Supabase serves the public schema over HTTP and gives its ``anon`` role every right on a new
    table, so until 24 Dec 2026 anyone holding the project's public key could read ``users``. The app connects as the
    owner, which row-level security does not hold back. Run after every revision, so a new table is never left open."""
    if conn.dialect.name != "postgresql":
        return []
    names = open_tables(conn)
    for name in names:
        conn.execute(text(f'ALTER TABLE public."{name}" ENABLE ROW LEVEL SECURITY'))
    return names


def upgrade(engine) -> list[str]:
    """Run whatever revisions the database is missing and return their numbers."""
    known = revisions()
    if not known:
        raise RuntimeError("app/migrations/versions is missing from this deployment")
    with engine.connect() as conn:
        at = current(conn)
    if at == known[-1]:
        return []
    if at is not None and at not in known:
        # The code was rolled back behind a schema change. Revisions add; the older code runs on the newer schema.
        logger.warning("The database is at revision {}, newer than this code's {}; left as it is", at, known[-1])
        return []

    from alembic import command

    from app.migrations.legacy import bring_to_baseline
    with engine.begin() as conn:
        if conn.dialect.name == "postgresql":
            conn.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": LOCK_KEY})
        at = current(conn)   # another instance may have finished while this one waited
        if at is None:
            bring_to_baseline(engine)
        todo = [one for one in known if at is None or one > at]
        if todo:
            command.upgrade(config(conn), "head")
            close_tables(conn)
            logger.info("Database schema moved from {} to {}", at or "no version", known[-1])
    return todo
