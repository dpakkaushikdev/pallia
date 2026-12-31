"""Advances given out of the cash before 31 Dec 2026, put in the Expense Book (and out of the cash in hand).

    python -m scripts.post_advances [--from 2026-12-28] [--write]

Since that day an advance entered on Driver Debit Credit by anyone but HR makes its own line of the Expense Book as it
is saved (``app.services.eee_taxi_expense_links``). The ones entered before have none. This lists them, from the day
given (the day the khata was opened, when none is given), and with ``--write`` makes their lines exactly as a save of
the entry would: approved, cash, out of the khata on the advance's own day.

**Without ``--write`` it only reads.** It reads, and with ``--write`` writes, the database of ``.env``, which is the
live one: ask first. Run again, it makes nothing twice.
"""
from __future__ import annotations

import argparse
import sys
from datetime import date

from sqlalchemy.orm import Session


def waiting(db: Session, since: date) -> list:
    """The advances that would have a line of the Expense Book and have none, oldest first."""
    from app.models import EeeTaxiDriverEntry as Entry
    from app.services import eee_taxi_expense_links as links
    have = links.linked_many(db, links.ADVANCE)
    rows = (db.query(Entry).filter(Entry.reason.in_(links.ADVANCE_LINES), Entry.amount_type == "Debit")
            .order_by(Entry.entry_at, Entry.id).all())
    return [row for row in rows if row.id not in have and (row.advance_date or row.entry_at.date()) >= since
            and links.is_cash_advance(db, row)]


def run(db: Session, since: date | None, write: bool) -> dict:
    from app.services import eee_taxi_expense_links as links
    from app.services import eee_taxi_khata as khata
    opening = khata.opening_entry(db)
    since = since or (opening.entry_date if opening else date.min)
    rows = waiting(db, since)
    lines = [{"on": row.advance_date or row.entry_at.date(), "driver": row.driver_name, "reason": row.reason,
              "amount": links.rupees(row.amount), "by": row.created_by} for row in rows]
    if write:
        for row in rows:
            links.sync_advance(db, row)
        db.commit()
    return {"since": since, "lines": lines, "total": sum(line["amount"] for line in lines), "written": write}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--from", dest="since", type=date.fromisoformat, default=None)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    from app.database import SessionLocal
    out = sys.stdout.write
    with SessionLocal() as db:
        done = run(db, args.since, args.write)
    for line in done["lines"]:
        out(f"{line['on']}  {line['amount']:>7}  {line['reason']:<18} {line['driver']}  (by {line['by']})\n")
    out(f"{len(done['lines'])} advances from {done['since']}, Rs {done['total']}: "
        + ("posted to the Expense Book.\n" if done["written"] else "nothing written; --write posts them.\n"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
