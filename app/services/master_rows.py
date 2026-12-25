"""A master kept as rows of a table of its own (Q-18, 25 Dec 2026).

Until then the vehicle master and the driver master were one JSON value each, and every save wrote the whole list.
Whoever saved last put back what their page had been showing: an edit of one cab undid what somebody else, the hub gate
or the copy from Truein had changed since that page was opened, and said nothing. Now a cab or a driver is a row, and a
save writes the rows that changed and, of those, the columns that differ.

The two services keep their functions: ``get_vehicle_rows``, ``save_driver_rows`` and the rest hand out and take the
same pydantic rows as before. What they read and write is a ``Master`` here, and nothing else touches the two tables.

**The old JSON list is still written** beside the table, on the master's one record (``rows``), so that the code of
before Q-18 can be put back by a push with nothing lost. Nothing reads it; ``python -m scripts.check_masters`` says
whether it still equals the table.

**One save of a master at a time.** A write first takes a lock on the master's one record and holds it to the end of
its transaction, so the next save waits for the one before and then reads the table as that one left it.
"""
from __future__ import annotations

from typing import NamedTuple

from sqlalchemy import bindparam, delete, func, insert, select, update
from sqlalchemy.orm import Session

from app.utils.clock import utcnow


class Refused(ValueError):
    """A change the master cannot take. The words are for the person who asked."""


class Change(NamedTuple):
    """What one person did to one row on a page."""
    was: str        # the key the row had on their page; empty for a new row
    row: object     # the row as it is to be kept; None to delete it
    seen: object = None   # the row as their page showed it when the form opened (an edit by the pages of today)


class Master:
    def __init__(self, table: type, head: type, key: str, row: type, name: str, label=None):
        self.table = table      # the model a row is kept in
        self.head = head        # the master's one record: who saved it last, and the old JSON list
        self.key = key          # the field a row is known by
        self.row = row          # the pydantic model of a row
        self.name = name        # "vehicle master", for the words of a refusal
        self.label = label or (lambda row: getattr(row, key))   # what a person calls a row

    @property
    def fields(self) -> tuple[str, ...]:
        return tuple(self.row.model_fields)

    def _key(self, row) -> str:
        return getattr(row, self.key)

    # ---- reading ----
    def read(self, db: Session) -> list:
        """The rows in the list's order, each checked, read once a transaction. Every caller gets copies of its own,
        because some change a row they were given. (The driver's home alone asks for the drivers three times.)"""
        kept = db.info.get(self)
        if kept is None or kept[0] is not db.get_transaction():
            columns = self.table.__table__.c
            found = db.execute(select(*(columns[name] for name in self.fields))
                               .order_by(columns.position, columns[self.key])).mappings().all()
            # Noted after the read: it is the read that opens the transaction the rows belong to.
            kept = db.info[self] = (db.get_transaction(), [self.row.model_validate(dict(one)) for one in found])
        return [row.model_copy() for row in kept[1]]

    def count(self, db: Session) -> int:
        return db.execute(select(func.count()).select_from(self.table.__table__)).scalar() or 0

    # ---- writing ----
    def _turn(self, db: Session) -> None:
        """Wait for whoever is saving this master now. Without it two copies from Truein in the same moment would both
        add the driver who joined today, and the second would fail on the key; and the old list could be left one
        save behind the table. (Postgres locks the record until the transaction ends; SQLite has one writer anyway.)"""
        head = self.head.__table__
        db.execute(select(head.c.id).where(head.c.id == 1).with_for_update())

    def write(self, db: Session, before: list, after: list, editor: str) -> bool:
        """Bring the table from ``before`` to ``after`` and say whether anything was written.

        Rows that left are deleted, new ones added, and of a row in both only the columns that differ are written. So
        ``before`` may be minutes old, as the list the Truein copy read before it asked Truein: what somebody changed
        in the meantime, in another row or in another column of the same one, stays as they left it. Nothing is
        committed here."""
        table = self.table.__table__
        key = table.c[self.key]
        was = {self._key(row): row for row in before}
        now = {self._key(row): row for row in after}
        if "" in now or len(now) != len(after):
            raise ValueError(f"Every row of the {self.name} needs a key of its own.")
        stamp = {"updated_by": editor, "updated_at": utcnow()}
        self._turn(db)
        there = dict(db.execute(select(key, table.c.position)).all())   # the table as it stands this moment

        gone = [one for one in was if one not in now and one in there]
        if gone:
            db.execute(delete(table).where(key.in_(gone)))
            for one in gone:
                del there[one]
        changed = 0
        for one in sorted(now):
            if one not in there:
                continue                 # a new row, or one deleted behind the caller's back: added below
            row, old = now[one], was.get(one)
            # A row the caller took for new and the table already has (the same driver copied twice) is written whole.
            differs = {name: getattr(row, name) for name in self.fields
                       if name != self.key and (old is None or getattr(row, name) != getattr(old, name))}
            if differs:
                db.execute(update(table).where(key == one).values(**differs, **stamp))
                changed += 1
        order = [self._key(row) for row in after]
        places = _places(there, order)
        new = [one for one in order if one not in there]
        if new:
            db.execute(insert(table), [{**now[one].model_dump(), "position": places[one], **stamp} for one in new])
        moved = [{"the_key": one, "place": place} for one, place in places.items() if one in there]
        if moved:
            db.execute(update(table).where(key == bindparam("the_key")).values(position=bindparam("place")), moved)

        touched = bool(gone or changed or new or moved)
        db.info.pop(self, None)
        kept = [row.model_dump() for row in self.read(db)] if touched else None
        head = db.get(self.head, 1)
        if head is None:
            head = self.head(id=1, rows=kept if kept is not None else [row.model_dump() for row in self.read(db)])
            db.add(head)
            db.flush()                   # db.get does not flush: without this the caller would not find the record
        elif kept is not None:
            head.rows = kept             # the old JSON list, kept in step (see the top of this file)
        head.updated_by, head.updated_at = editor, stamp["updated_at"]
        return touched

    def changed(self, rows: list, changes: list) -> list:
        """``rows`` after what one person did to single rows, in the order they did it.

        A new row goes first, as the pages put it; an edited one stays where it was, under a new key when the key
        itself was corrected; deleting one that is not there is nothing."""
        out = list(rows)
        for change in changes:
            keys = [self._key(row) for row in out]
            at = keys.index(change.was) if change.was in keys else None
            if change.row is None:
                if at is not None:
                    del out[at]
                continue
            new = self._key(change.row)
            if new and new != change.was and new in keys:
                raise Refused(f"{self.label(change.row)} is already in the {self.name}.")
            if not change.was:
                out.insert(0, change.row)
            elif at is None:
                raise Refused(f"{self.label(change.row)} is no longer in the {self.name}: it was deleted since this "
                              "page was opened. Refresh the page.")
            else:
                out[at] = self._theirs(out[at], change)
        return out

    def _theirs(self, now, change: Change):
        """The row to keep after an edit of the row the table holds as ``now``.

        A page may have been open for hours. With the row as it showed it (``seen``), only the fields the person changed
        are theirs, and every other field stays as the table has it now: saving a cab's insurance date does not put
        back the availability the gate has changed since, nor a driver's room charge the status Truein has. Without
        ``seen`` (a page opened before this was built) the whole row is theirs, as it was."""
        if change.seen is None:
            return change.row
        return now.model_copy(update={name: getattr(change.row, name) for name in self.fields
                                      if getattr(change.row, name) != getattr(change.seen, name)})


def _places(there: dict, order: list) -> dict:
    """The positions to write for the table to read in ``order``: one for every new row, and for a row already there
    only when the list has to be numbered afresh.

    New rows at the head or the foot of a list whose other rows keep their order go before the first or after the last
    of them, so adding one cab does not renumber ninety. ``there`` is each key's position in the table now."""
    old = [one for one in order if one in there]
    if not old:
        return {one: at for at, one in enumerate(order)}
    steady = all((there[a], a) < (there[b], b) for a, b in zip(old, old[1:]))
    head = order.index(old[0])                       # how many new rows stand before the first old one
    foot = len(order) - 1 - order[::-1].index(old[-1])
    if steady and foot - head + 1 == len(old):       # no new row between two old ones
        low, high = there[old[0]], there[old[-1]]
        return {**{one: low - head + at for at, one in enumerate(order[:head])},
                **{one: high + 1 + at for at, one in enumerate(order[foot + 1:])}}
    return {one: at for at, one in enumerate(order) if there.get(one) != at}
