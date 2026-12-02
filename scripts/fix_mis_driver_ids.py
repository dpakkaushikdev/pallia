"""Correct mistyped Driver IDs on a month of MIS trips, going by the driver master.

    python -m scripts.fix_mis_driver_ids 2026-11            (dry run: lists what would change)
    python -m scripts.fix_mis_driver_ids 2026-11 --write    (saves the old IDs, then writes)

The MIS is typed by hand, so an ID can lose its zeros or a slash (EEED/VK/UDH604 for EEED/VK/UDH/0604) or
belong to another driver. An ID is changed only when the trip's own driver name or phone says who it is:

- the ID is not in the master, and exactly one master driver has the same running number and the same
  name or phone;
- the ID is not in the master (or is blank), and exactly one master driver has the same phone and name;
- the ID is another driver's: the name and phone on the trip both belong to one other master driver.

A trip whose ID exists but fits neither the name nor the phone, with nobody else fitting, is listed as doubtful
and left alone, as is a trip with no ID and no driver to be told. Hired cabs are skipped. Only the Driver ID
cell changes. Prints IDs and counts, never names.
"""
from __future__ import annotations

import collections
import json
import re
import sys
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path

from app.database import SessionLocal
from app.models import EeeTaxiMisTrip
from app.services.eee_taxi_drivers import DriverRow, get_driver_rows
from app.services.eee_taxi_mis import id_key
from scripts.import_mis_sheet import _month_range

EDITOR = "driver-id-fix"
BACKUPS = Path(__file__).resolve().parent.parent / "data" / "backups"
NAME_ALIKE = 0.75
OK, DOUBTFUL, UNKNOWN = "ok", "doubtful: the ID exists, the name and phone do not fit it", "no ID, and the driver cannot be told"


def _digits(text: object) -> str:
    return re.sub(r"\D", "", str(text or "").split(".")[0])[-10:]


def _squash(text: object) -> str:
    return re.sub(r"[^a-z]", "", str(text or "").lower())


def _tail(code: str) -> str:
    return (re.findall(r"\d+", code) or [""])[-1].lstrip("0")


def _alike(a: object, b: object) -> bool:
    a, b = _squash(a), _squash(b)
    return bool(a and b) and (SequenceMatcher(None, a, b).ratio() >= NAME_ALIKE or a in b or b in a)


class Master:
    """The driver master, looked up by ID, by running number and by phone."""

    def __init__(self, drivers: list[DriverRow]):
        self.by_id = {id_key(driver.truein_id): driver for driver in drivers if id_key(driver.truein_id)}
        self.by_tail: dict[str, list[DriverRow]] = collections.defaultdict(list)
        self.by_phone: dict[str, list[DriverRow]] = collections.defaultdict(list)
        for driver in self.by_id.values():
            self.by_tail[_tail(driver.truein_id)].append(driver)
            for phone in (driver.mobile, driver.alternate_mobile):
                if len(_digits(phone)) == 10:
                    self.by_phone[_digits(phone)].append(driver)

    def _has_phone(self, driver: DriverRow, phone: str) -> bool:
        return len(phone) == 10 and phone in (_digits(driver.mobile), _digits(driver.alternate_mobile))

    def judge(self, code: str, name: str, phone: str) -> tuple[str, str]:
        """(what the typed ID is, the master's ID to use or "")."""
        phone = _digits(phone)
        same_person = [d for d in self.by_phone.get(phone, []) if _alike(name, d.name)] if len(phone) == 10 else []
        own = self.by_id.get(id_key(code))
        if own:
            if _alike(name, own.name) or self._has_phone(own, phone):
                return OK, own.truein_id
            if len(same_person) == 1:
                return "wrong ID: the name and phone are another driver's", same_person[0].truein_id
            return DOUBTFUL, ""
        if not id_key(code):
            return ("no ID: the name and phone are a master driver's", same_person[0].truein_id) if len(same_person) == 1 else (UNKNOWN, "")
        number = [d for d in self.by_tail.get(_tail(code), []) if _alike(name, d.name) or self._has_phone(d, phone)]
        if len(number) == 1:
            return "typo: same number, same driver", number[0].truein_id
        if len(same_person) == 1:
            return "typo: the name and phone are a master driver's", same_person[0].truein_id
        return UNKNOWN, ""


def main(argv: list[str]) -> None:
    write = "--write" in argv
    [label] = [arg for arg in argv if arg != "--write"]
    start, end = _month_range(tuple(int(part) for part in label.split("-")))
    say = sys.stdout.write
    with SessionLocal() as db:
        master = Master(get_driver_rows(db))
        rows = db.query(EeeTaxiMisTrip).filter(EeeTaxiMisTrip.trip_date >= start, EeeTaxiMisTrip.trip_date < end).all()
        own = [row for row in rows if str((row.data or {}).get("hired") or "").lower() != "yes"]
        fixes, kinds, left = [], collections.Counter(), collections.Counter()
        for row in own:
            data = row.data or {}
            typed = str(data.get("driver_id") or "").strip()
            verdict, use = master.judge(typed, data.get("driver_name", ""), data.get("driver_contact", ""))
            if verdict == OK:
                continue
            if use:
                fixes.append((row, typed, use))
                kinds[(typed or "(blank)", use, verdict)] += 1
            else:
                left[(typed or "(blank)", verdict)] += 1
        say(f"MIS trips dated {label}: {len(rows)} ({len(rows) - len(own)} hired cabs skipped)\n")
        say(f"Driver IDs to correct: {len(fixes)} trips\n")
        for (typed, use, verdict), count in sorted(kinds.items(), key=lambda item: -item[1]):
            say(f"   {typed:<22} -> {use:<20} {count:>4}  {verdict}\n")
        say(f"left alone: {sum(left.values())} trips\n")
        for (typed, verdict), count in sorted(left.items(), key=lambda item: -item[1]):
            say(f"   {typed:<22} {count:>4}  {verdict}\n")
        if not write:
            say("Dry run, nothing written.\n")
            return
        BACKUPS.mkdir(parents=True, exist_ok=True)
        backup = BACKUPS / f"mis_driver_ids_{label}_before_fix_{datetime.utcnow():%Y-%m-%d_%H%M}.json"
        backup.write_text(json.dumps([{"id": row.id, "was": typed, "now": use} for row, typed, use in fixes]), encoding="utf-8")
        now = datetime.utcnow()
        for row, _, use in fixes:
            row.data = {**(row.data or {}), "driver_id": use}
            row.updated_by, row.updated_at = EDITOR, now
        db.commit()
        say(f"the old IDs are saved in: {backup}\nWritten: {len(fixes)} Driver IDs corrected.\n")


if __name__ == "__main__":
    main(sys.argv[1:])
