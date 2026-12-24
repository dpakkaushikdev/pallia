"""A master's rows, read and checked once a request (Q-8, 24 Dec 2026).

The vehicle and driver masters are one JSON record each. The driver's home parsed the 336 drivers three times over and
read them from the database as often, since SQLAlchemy lets go of a record nobody holds. (Q-18 makes them real tables.)
"""
from __future__ import annotations

from sqlalchemy.orm import Session


def parsed_once(db: Session, model, parse) -> list | None:
    """``parse(record)``'s rows, kept on the session beside the record they came from; None when there is no record.
    Parsed again when the record holds another list, so a save in the same request is seen. Every caller gets its own
    copies, because some change a row they were given."""
    kept = db.info.get(model)
    stored = db.get(model, 1)
    if stored is None:
        return None
    if kept is None or kept[0] is not stored or kept[1] is not stored.rows:
        kept = db.info[model] = (stored, stored.rows, parse(stored))
    return [row.model_copy() for row in kept[2]]
