"""Alembic's entry point. The connection is always handed in (``app.migrations.config``): there is no URL here and no
alembic.ini, so no bare ``alembic`` command can reach the live database from a PC whose .env points at it."""
from alembic import context
from sqlalchemy.sql.elements import False_, True_

from app import models  # noqa: F401  -- registers the tables on Base.metadata
from app.database import Base

connection = context.config.attributes.get("connection")
if connection is None:
    raise RuntimeError("Run migrations through app.migrations.upgrade or scripts.new_revision")


def render_item(kind, item, autogen_context):
    """A revision is generated on SQLite, which writes a false default as 0, and Postgres refuses that for a boolean."""
    if kind == "server_default" and isinstance(getattr(item, "arg", None), (False_, True_)):
        return "sa.true()" if isinstance(item.arg, True_) else "sa.false()"
    return False


context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True, render_item=render_item,
                  render_as_batch=connection.dialect.name == "sqlite")
with context.begin_transaction():
    context.run_migrations()
