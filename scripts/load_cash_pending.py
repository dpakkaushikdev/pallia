"""Load the ops team's cash collection sheets into Operations -> Cash Pending, one entry a driver a platform.

    python -m scripts.load_cash_pending 2026-11 --mmt "<MMT.xlsx>" --uber "<UBER.xlsx>" --rapido "<Rapido.xlsx>"            # check
    python -m scripts.load_cash_pending 2026-11 --mmt "<MMT.xlsx>" --uber "<UBER.xlsx>" --rapido "<Rapido.xlsx>" --write    # save
    ... --map 9650646286=EEED/VK/UDH/0499    # a phone of the sheet that is this driver (it can be given more than once)

The amount is the driver's total of the sheet's DIFF column (cash collected on the platform less cash handed in) for
the collection period, taken from the salary of the month given. MMT and Uber are read from the sheet named
"summary", Rapido from its last sheet (the latest period). A driver is found by mobile number in the driver master
(an Active driver first, when two share a number), or by ``--map``.
A driver is found by name first (drivers use each other's phones), the phone settling a tie. His totals under every
phone and spelling are added: + is a debit (he owes), - a credit (handed in beyond what he collected; the user, 8 Dec
2026). A driver the master does not have, or who has left, gets his entry marked Recoverable. Run again, it updates the entries it added
and leaves alone one changed in the web app.
"""
from __future__ import annotations

import re
import sys
from collections import defaultdict
from datetime import date, datetime

from openpyxl import load_workbook

from app.database import SessionLocal, engine, init_db
from app.services import eee_taxi_salary_months as salary_months
from app.services.eee_taxi_cash_pending import LIVE_FROM
from app.services.eee_taxi_driver_entries import (BRANCHES, CASH, CASH_LINES, CREDIT, DEBIT, FIRST_OPEN_MONTH, NOT_FIXED, TO_RECOVER, all_types,
                                                  import_rows)
from app.services.eee_taxi_drivers import DriverRow, get_driver_rows

LOADER, SOURCE = "Cash collection sheet", "cash-sheet"


def _mobile(value: object) -> str:
    digits = re.sub(r"\D", "", str(int(value)) if isinstance(value, float) else str(value or ""))
    return digits[-10:] if len(digits) >= 10 else ""


def _name(value: object) -> str:
    """A name to compare: letters only, no spaces ("Imamul hak" and "Imamulhak -" are both "imamulhak")."""
    return re.sub(r"[^a-z]", "", str(value or "").lower())


def _words(value: object) -> set[str]:
    return {word for word in re.sub(r"[^a-z ]", " ", str(value or "").lower()).split() if len(word) > 1}


def read_sheet(path: str, platform: str) -> tuple[dict[tuple[str, str], dict], str]:
    """Each (name, mobile)'s DIFF total, and the collection period read from the dates. Drivers use each other's
    phones, so a phone alone does not say who the driver is (the user, 8 Dec 2026)."""
    book = load_workbook(path, read_only=True, data_only=True)
    sheet = book.worksheets[-1] if platform == "rapido" else next(s for s in book.worksheets if s.title.strip().lower() == "summary")
    totals: dict[tuple[str, str], dict] = defaultdict(lambda: {"diff": 0.0, "name": "", "days": 0})
    head, days = None, []
    for row in sheet.iter_rows(values_only=True):
        cells = [str(cell).strip().lower() if isinstance(cell, str) else cell for cell in row]
        if head is None:
            if "diff" in cells and "driver name" in cells:
                head = {name: cells.index(name) for name in ("driver name", "moblie no.", "dated", "diff") if name in cells}
            continue
        if len(row) <= head["diff"]:
            continue
        mobile, diff, day = _mobile(row[head["moblie no."]]), row[head["diff"]], row[head["dated"]]
        if not mobile or not isinstance(diff, (int, float)) or not isinstance(day, (datetime, date)):
            continue   # the totals under the table, and rows with no date
        name = " ".join(str(row[head["driver name"]] or "").split())
        found = totals[(_name(name), mobile)]
        found["diff"] += diff
        found["days"] += 1
        found["name"] = found["name"] or name
        days.append(day)
    period = f"{min(days):%d %b %Y} to {max(days):%d %b %Y}" if days else ""
    return dict(totals), period


def _match(name: str, mobile: str, drivers: list[DriverRow], mapped: dict[str, str]) -> tuple[DriverRow | None, str]:
    """The driver of a sheet row, and how he was found: by ``--map``, by name (an Active driver first; the phone
    settles a tie), else by phone."""
    by_id = {driver.truein_id.upper(): driver for driver in drivers if driver.truein_id}
    if mobile in mapped and mapped[mobile].upper() in by_id:
        return by_id[mapped[mobile].upper()], "map"
    key, words = _name(name), _words(name)
    phone = [d for d in drivers if mobile in (_mobile(d.mobile), _mobile(d.alternate_mobile))]
    # The phone's own driver, when his name fits too ("Ajay Kumar" on Ajay Kumar Kohli's phone is Kohli, not another
    # Ajay Kumar; the user, 8 Dec 2026).
    fits = [d for d in phone if key and (_name(d.name) == key or (words and words <= _words(d.name)))]
    if len(fits) == 1:
        return fits[0], "name and phone"
    for test in (lambda d: _name(d.name) == key,                                   # the same name
                 lambda d: bool(words) and words <= _words(d.name),               # all its words in the name
                 lambda d: len(key) >= 5 and _name(d.name).startswith(key)):      # the start of the name
        found = [d for d in drivers if key and test(d)]
        for group in ([d for d in found if d.status != "Deactive"], found):
            if len(group) == 1:
                return group[0], "name"
            both = [d for d in group if d in phone]
            if len(both) == 1:
                return both[0], "name and phone"
        if found:
            break
    phone.sort(key=lambda d: d.status == "Deactive")
    return (phone[0], "phone") if phone else (None, "")


def build(found: dict[tuple[str, str], dict], platform: str, period: str, month: str, drivers: list[DriverRow], code: str,
          mapped: dict[str, str] | None = None) -> tuple[list[dict], list[str]]:
    """One entry a driver: the sum of his DIFF under every phone and spelling. + owed by him (a debit), - owed to him
    (a credit). A driver not in the master or Deactive is Recoverable."""
    per: dict[str, dict] = {}
    notes = []
    for (_, mobile), total in found.items():
        driver, how = _match(total["name"], mobile, drivers, mapped or {})
        key = driver.truein_id if driver else f"{mobile}|{_name(total['name'])}"
        one = per.setdefault(key, {"driver": driver, "diff": 0.0, "days": 0, "seen": []})
        one["diff"] += total["diff"]
        one["days"] += total["days"]
        one["seen"].append(f"{total['name']} {mobile}")
        if driver and how != "name and phone" and how:
            if how == "phone" or mobile not in (_mobile(driver.mobile), _mobile(driver.alternate_mobile)):
                notes.append(f"{platform}: \"{total['name']}\" {mobile} taken as {driver.name} ({driver.truein_id}) by {how}")
    rows = []
    for key, one in sorted(per.items(), key=lambda item: -item[1]["diff"]):
        amount, driver = round(one["diff"]), one["driver"]
        if amount == 0:
            continue
        name = driver.name if driver else one["seen"][0].rsplit(" ", 1)[0]
        label = "MMT" if platform == "mmt" else platform.title()
        entry = {"source_id": f"cash|{month[2:4]}{month[5:]}|{platform}|{key}"[:40], "entry_at": datetime(int(month[:4]), int(month[5:]), 28),
                 "branch": BRANCHES[0], "driver_id": driver.truein_id if driver else None, "driver_name": name,
                 "amount_type": DEBIT if amount > 0 else CREDIT, "sub_type": NOT_FIXED, "reason_code": code, "reason": CASH_LINES[platform],
                 "amount": abs(amount), "section": CASH, "debit_month": month, "entered_by_name": "Ops cash sheet",
                 "remarks": (f"{label} cash {'not handed in' if amount > 0 else 'handed in beyond what was collected'}, {period} "
                             f"({one['days']} days); as {', '.join(one['seen'])}")[:500]}
        if driver is None or driver.status == "Deactive":
            entry["settled_as"], entry["debit_month"] = TO_RECOVER, None
            notes.append(f"{platform}: {name} {'has left' if driver else 'is not in the driver master'}: {amount:+,} Recoverable")
        rows.append(entry)
    return rows, notes


def main(argv: list[str]) -> int:
    plain = [arg for arg in argv if not arg.startswith("--")]
    files = {name: argv[argv.index(f"--{name}") + 1] for name in CASH_LINES if f"--{name}" in argv}
    mapped = dict(argv[i + 1].split("=", 1) for i, arg in enumerate(argv) if arg == "--map" and i + 1 < len(argv) and "=" in argv[i + 1])
    month = next((arg for arg in plain if re.fullmatch(r"\d{4}-\d{2}", arg)), "")
    if not month or month < FIRST_OPEN_MONTH or not files:
        sys.stdout.write(__doc__ or "")
        return 2
    write = "--write" in argv
    init_db()
    with SessionLocal() as db:
        if month >= LIVE_FROM:
            sys.stdout.write(f"From {LIVE_FROM} cash pending is worked out from the MIS and Cash Collection: nothing to load.\n")
            return 1
        if month in salary_months.locked_months(db):
            sys.stdout.write(f"The salary of {month} has been submitted: nothing can be added to it.\n")
            return 1
        codes = {line.name: line.code for line in all_types(db) if line.section == CASH}
        drivers = get_driver_rows(db)
        lines, rows = [f"Database: {engine.url.host or engine.url.database} ({engine.dialect.name})"], []
        for platform, path in files.items():
            found, period = read_sheet(path, platform)
            built, notes = build(found, platform, period, month, drivers, codes[CASH_LINES[platform]], mapped)
            rows += built
            signed = lambda r: r["amount"] if r["amount_type"] == DEBIT else -r["amount"]   # noqa: E731
            on = [row for row in built if not row.get("settled_as")]
            lines += [f"{platform}: {period}; sheet DIFF total {round(sum(t['diff'] for t in found.values())):,}; on the {month} salary "
                      f"{sum(map(signed, on)):+,} ({sum(1 for r in on if r['amount_type'] == DEBIT)} owe, {sum(1 for r in on if r['amount_type'] == CREDIT)} owed); "
                      f"Recoverable {sum(signed(r) for r in built if r.get('settled_as')):+,}", *(f"  Note: {n}" for n in notes)]
        report = import_rows(db, rows, LOADER, SOURCE)
        db.commit() if write else db.rollback()
    lines.append(f"{'Saved' if write else 'Would save'}: {report}")
    if not write:
        lines.append("Nothing was saved. Add --write to save.")
    sys.stdout.write("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
