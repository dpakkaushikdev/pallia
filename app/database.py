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
    hide_parameters=True,   # an error's text goes to the log: without this it quotes the row, Aadhaar and password included
    future=True,
    connect_args=_connect_args,
    # Pooled Supabase connections can be dropped while idle; test before use.
    pool_pre_ping=not _db_url.startswith("sqlite"),
    **_pool,
)

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def init_db() -> None:
    """Bring the schema to the newest revision (``app.migrations``) and seed the rate cards. Idempotent: on a database
    that is up to date, which is every cold start but the first after a schema change, it reads one version number."""
    from app.migrations import upgrade

    settings.ensure_dirs()
    upgrade(engine)
    _seed_rate_cards()


def _seed_rate_cards() -> None:
    """The six rate cards written from the code's figures the first time, so every reader prices from the row
    (``app.services.rate_cards``, 24 Dec 2026). Imported here, not at the top: the services import this module."""
    from app.services.rate_cards import seed_rate_cards
    with SessionLocal() as db:
        seeded = seed_rate_cards(db)
    if seeded:
        logger.info("Rate cards seeded from the code's figures: {}", ", ".join(seeded))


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
