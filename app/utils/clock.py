"""The time, in one place. The models and the services keep naive UTC datetimes (SQLAlchemy ``DateTime`` without a
zone), as they did with ``datetime.utcnow()``, which Python 3.12 deprecates; ``utcnow()`` here gives the same
value from an aware clock, so nothing stored changes shape."""
from __future__ import annotations

from datetime import datetime, timezone


def utcnow() -> datetime:
    """Now in UTC as a naive datetime, the shape every table keeps."""
    return datetime.now(timezone.utc).replace(tzinfo=None)
