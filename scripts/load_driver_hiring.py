"""Load AppSheet's Driver Master into HR -> Driver Hiring: the typed details and, from the downloaded image
folder, each driver's document photos.

    python -m scripts.load_driver_hiring "C:\\path\\Appsheet.xlsx"                        # check the details
    python -m scripts.load_driver_hiring "C:\\path\\Appsheet.xlsx" --images "C:\\path\\Driver Master_Images"   # and the photos
    ... --write                                                                           # save

The workbook holds only the photos' names ("Driver Master_Images/5a6380e9.Driver Image.064516.jpg"); the photos
are found by that file name anywhere under the folder given. A driver is found as the Cash Collection loader
finds him (Truein ID, AppSheet's Driver ID, the same mobile under the same name, the two placed by hand).

It can be run again: a photo already loaded is known by its AppSheet name and skipped, a kind of document the
driver already has here is left alone, and details changed in the web app are never overwritten.
"""
from __future__ import annotations

import sys
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook
from pydantic import ValidationError

from app.database import SessionLocal, engine, init_db
from app.models import EeeTaxiDriverDoc as Doc
from app.models import EeeTaxiDriverFile as HiringFile
from app.services import file_store
from app.services.eee_taxi_drivers import get_driver_rows
from app.api.eee_taxi_documents import validate_file
from app.services.eee_taxi_files import shrink_image, store_proof
from app.services.eee_taxi_hiring import DATE_KEYS, DETAILS, DOCS, SEVERAL, DetailsIn, save_details
from app.services.eee_taxi_mis import id_key
from scripts.load_cash_collection import KNOWN_DRIVERS
from scripts.load_debit_credit import DRIVERS, LOADER, _driver, _table, _text, phone_index

SOURCE, FOLDER = "appsheet", "driver-docs"
MAX_PHOTO_BYTES = 20 * 1024 * 1024
PHOTO_TYPES = (".jpg", ".jpeg", ".png", ".webp", ".pdf")


def _iso(value: object) -> str:
    """A date cell as YYYY-MM-DD ("" when it is not a date or still to come)."""
    if isinstance(value, datetime):
        day = value.date()
    elif isinstance(value, date):
        day = value
    else:
        day = None
        for pattern in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%d-%b-%Y"):
            try:
                day = datetime.strptime(_text(value, 20)[:10], pattern).date()
                break
            except ValueError:
                continue
    return day.isoformat() if day and date(1950, 1, 1) <= day <= date.today() else ""


def clean_details(row: dict) -> tuple[DetailsIn, list[str]]:
    """The sheet's typed details as the page keeps them; a cell that does not look right is left out and named."""
    kept, dropped = {}, []
    for key, column in DETAILS:
        if not column:
            continue
        value = _iso(row.get(column)) if key in DATE_KEYS else _text(row.get(column), 120)
        if not value or value.upper() in ("NA", "N/A", "0", "-"):
            continue
        try:
            kept[key] = getattr(DetailsIn(**{key: value}), key)
        except ValidationError:
            dropped.append(f"{column} {value!r}")
    return DetailsIn(**kept), dropped


def read_rows(path: str, drivers: list, mapped: dict[str, str]) -> tuple[dict[str, dict], list[str]]:
    """AppSheet's row for each of our drivers (by id_key of the Truein ID), and the sheet's drivers not placed."""
    book = load_workbook(path, read_only=True, data_only=True)
    rows = _table(book, DRIVERS)
    sheet_drivers = {_text(row.get("Driver ID"), 40): row for row in rows}
    by_code = {driver.driver_id: driver for driver in drivers if driver.driver_id}
    by_id = {id_key(driver.truein_id): driver for driver in drivers if id_key(driver.truein_id)}
    by_phone = phone_index(drivers)
    found: dict[str, dict] = {}
    unplaced = []
    weight = lambda row: sum(1 for _, _, _, column in DOCS if _text(row.get(column), 300)) + sum(   # noqa: E731
        1 for _, column in DETAILS if column and _text(row.get(column), 120))
    for row in rows:
        truein_id, name = _driver(_text(row.get("Driver ID"), 40), sheet_drivers, by_code, by_id, by_phone, mapped)
        key = id_key(truein_id or "")
        if key not in by_id:
            unplaced.append(f"{name} ({_text(row.get('Mobile'), 20)}, {_text(row.get('Status'), 20)})")
            continue
        if key not in found or weight(row) > weight(found[key]):   # the same driver twice: the fuller row
            found[key] = {**row, "_truein_id": by_id[key].truein_id}
    return found, unplaced


def photo_index(folder: str) -> dict[str, Path]:
    """Every photo under the folder by its file name, lower case."""
    return {path.name.lower(): path for path in Path(folder).rglob("*") if path.is_file() and not path.is_symlink() and path.suffix.lower() in PHOTO_TYPES}


def load_details(db, found: dict[str, dict]) -> dict:
    report = {"saved": 0, "same": 0, "changed_here": 0, "nothing": 0, "dropped": []}
    for key, row in found.items():
        data, dropped = clean_details(row)
        report["dropped"].extend(f"{row.get('Name')}: {text}" for text in dropped)
        if not any(data.model_dump().values()):
            report["nothing"] += 1
            continue
        kept = db.get(HiringFile, key)
        if kept is not None and kept.source != SOURCE:
            report["changed_here"] += 1   # HR has saved this file in the web app: it stands
            continue
        if kept is not None and all(getattr(kept, name) == value for name, value in data.model_dump().items()):
            report["same"] += 1
            continue
        save_details(db, row["_truein_id"], data, LOADER, source=SOURCE)
        report["saved"] += 1
    return report


def load_photos(db, found: dict[str, dict], photos: dict[str, Path], write: bool) -> dict:
    report = {"named": 0, "loaded": 0, "already": 0, "kind_here": 0, "not_in_folder": 0, "unreadable": [], "bytes": 0}
    loaded = {name for (name,) in db.query(Doc.source_name).filter(Doc.source_name.isnot(None))}
    have: dict[str, set[str]] = {}
    for driver_key, kind in db.query(Doc.driver_key, Doc.kind):
        have.setdefault(driver_key, set()).add(kind)
    for key, row in found.items():
        for kind, label, _, column in DOCS:
            reference = _text(row.get(column), 255)
            if not reference:
                continue
            report["named"] += 1
            if reference in loaded:
                report["already"] += 1
                continue
            if kind != SEVERAL and kind in have.get(key, set()):
                report["kind_here"] += 1   # the web app already has this document for him
                continue
            path = photos.get(reference.replace("\\", "/").split("/")[-1].lower())
            if path is None:
                report["not_in_folder"] += 1
                continue
            try:
                content = path.read_bytes()
                if len(content) > MAX_PHOTO_BYTES:
                    raise ValueError("larger than 20 MB")
                content_type, suffix = validate_file(content)
                if content_type != "application/pdf":
                    content, content_type, suffix = shrink_image(content, content_type, suffix)
            except Exception as exc:   # one bad file must not stop the load
                report["unreadable"].append(f"{row.get('Name')}: {path.name} ({exc})")
                continue
            report["loaded"] += 1
            report["bytes"] += len(content)
            have.setdefault(key, set()).add(kind)
            loaded.add(reference)
            if not write:
                continue
            doc = Doc(driver_key=key, kind=kind, created_by=LOADER, source_name=reference)
            db.add(doc)
            db.flush()
            store_proof(doc, FOLDER, content, content_type, suffix, thumb=True)
            doc.proof_name, doc.proof_type = f"{label}{suffix}", content_type
            db.commit()   # a photo at a time, so a load that stops can be run again from where it was
    return report


def main(argv: list[str]) -> int:
    paths, folder, args = [], "", iter(argv)
    for arg in args:
        if arg == "--images":
            folder = next(args, "")
        elif not arg.startswith("--"):
            paths.append(arg)
    if len(paths) != 1 or (folder and not Path(folder).is_dir()):
        sys.stdout.write((__doc__ or "") + ("\nThe image folder was not found.\n" if folder else ""))
        return 2
    write = "--write" in argv
    init_db()
    if write and folder and not file_store.enabled() and engine.dialect.name != "sqlite":
        sys.stdout.write("File storage is off (SUPABASE_URL and SUPABASE_KEY): the photos would go into the database. Stopped.\n")
        return 2
    with SessionLocal() as db:
        found, unplaced = read_rows(paths[0], get_driver_rows(db), dict(KNOWN_DRIVERS))
        details = load_details(db, found)
        if write:
            db.commit()
        else:
            db.rollback()
        photos = load_photos(db, found, photo_index(folder), write) if folder else None
    say = "Saved" if write else "Would save"
    lines = [f"Database: {engine.url.host or engine.url.database} ({engine.dialect.name}); file storage {'on' if file_store.enabled() else 'off'}",
             f"Drivers of the sheet placed in our driver master: {len(found)}; not placed: {len(unplaced)}",
             f"Details. {say}: {details['saved']}; already the same: {details['same']}; changed in the web app, left alone: "
             f"{details['changed_here']}; nothing to load: {details['nothing']}",
             f"Cells left out because they do not look right: {len(details['dropped'])}"]
    lines += [f"   {text}" for text in details["dropped"][:15]]
    if photos is not None:
        lines += [f"Photos named in the sheet for these drivers: {photos['named']}",
                  f"   {say.lower()}: {photos['loaded']} ({photos['bytes'] / 1_048_576:.1f} MB after shrinking); already loaded: {photos['already']}; "
                  f"the driver already has that document here: {photos['kind_here']}; not in the folder: {photos['not_in_folder']}; "
                  f"could not be read: {len(photos['unreadable'])}"]
        lines += [f"   {text}" for text in photos["unreadable"][:15]]
    if unplaced:
        lines.append("Not placed (not in Truein's master): " + "; ".join(unplaced[:12]) + (" ..." if len(unplaced) > 12 else ""))
    lines.append("" if write else "Nothing was saved. Add --write to save.")
    sys.stdout.write("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
