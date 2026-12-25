"""Do the vehicle master's and the driver master's tables say what their old JSON lists say? (Q-18, 25 Dec 2026)

    python -m scripts.check_masters

A cab and a driver are rows of ``eee_taxi_vehicles`` and ``eee_taxi_drivers``; the one JSON list each master used to be
is still written beside them (``app.services.master_rows``), so that the code of before can be put back. This says
whether the two agree, for the day the list is to be let go, or the day the old code has to come back.

**It only reads**, in a transaction the database itself holds to reading, and it reads the database of ``.env``, which
is the live one. It prints counts and the keys that differ (a plate, a row's own id): never a name or a mobile.
"""
from __future__ import annotations

import sys

from sqlalchemy import inspect, text
from sqlalchemy.orm import Session


def compare(db: Session, master) -> dict:
    """What the table and the list each hold, and the keys on which they differ."""
    head = db.get(master.head, 1)
    listed = {}
    for item in (head.rows if head is not None and isinstance(head.rows, list) else []):
        if isinstance(item, dict) and item.get(master.key):
            listed[item[master.key]] = master.row.model_validate(item).model_dump()
    kept = {getattr(row, master.key): row.model_dump() for row in master.read(db)}
    return {"table": len(kept), "list": len(listed),
            "only_table": sorted(set(kept) - set(listed)), "only_list": sorted(set(listed) - set(kept)),
            "differ": sorted(key for key in set(kept) & set(listed) if kept[key] != listed[key]),
            "order": list(kept) == list(listed)}


def main() -> int:
    from app.database import engine
    from app.migrations import current
    from app.services.eee_taxi_drivers import DRIVERS
    from app.services.eee_taxi_vehicles import VEHICLES
    out = sys.stdout.write
    with engine.connect() as conn:
        if conn.dialect.name == "postgresql":
            conn.execute(text("SET TRANSACTION READ ONLY"))
        out(f"Database: {engine.url.host or engine.url.database} ({conn.dialect.name}), schema revision {current(conn)}\n")
        if not inspect(conn).has_table("eee_taxi_vehicles"):
            out("The masters are not tables here yet: revision 0005 has not run on this database.\n")
            return 1
        wrong = 0
        with Session(bind=conn) as db:
            for master in (VEHICLES, DRIVERS):
                found = compare(db, master)
                same = not (found["only_table"] or found["only_list"] or found["differ"]) and found["order"]
                wrong += not same
                out(f"{master.name}: {found['table']} in the table, {found['list']} in the old list: "
                    f"{'the same' if same else 'NOT the same'}\n")
                for what, keys in (("only in the table", found["only_table"]), ("only in the old list", found["only_list"]),
                                   ("differ", found["differ"])):
                    if keys:
                        out(f"   {what} ({len(keys)}): {', '.join(keys[:40])}{' ...' if len(keys) > 40 else ''}\n")
                if not found["order"] and not (found["only_table"] or found["only_list"]):
                    out("   the same rows in another order\n")
        conn.rollback()
    return 1 if wrong else 0


if __name__ == "__main__":
    raise SystemExit(main())
