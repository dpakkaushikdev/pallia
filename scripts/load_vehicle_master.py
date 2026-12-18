"""Load AppSheet's "Vehicle Master" sheet into the web app's vehicle master (EEE-Taxi -> Masters -> Vehicle master).

    python -m scripts.load_vehicle_master "C:\\path\\Appsheet.xlsx"                                            # check: nothing saved
    python -m scripts.load_vehicle_master "C:\\path\\Appsheet.xlsx" --files "C:\\path\\Vehicle Master_Files_"   # and the papers
    python -m scripts.load_vehicle_master "C:\\path\\Appsheet.xlsx" --write                                    # save

For each cab of our master that AppSheet knows: the fitness, insurance and tax expiry, the dispatcher group and the
customer come from AppSheet, and a registration date, chassis number, engine number or pollution expiry we have blank
is filled in. **Make and availability are ours and are not changed** (a different availability is listed). A cab
AppSheet has that our master lacks is listed, not added; one of ours AppSheet lacks is listed too. With ``--files``
the RC, insurance, fitness and tax papers are found by their file names anywhere under the downloaded folder and put
on the cab, each once (known by its AppSheet name); a paper the web app already holds for that kind is left alone,
so it can be run again. On this PC, ``--write`` writes to the live database: ask first.
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook

from app.api.eee_taxi_documents import validate_file
from app.database import SessionLocal, engine, init_db
from app.models import EeeTaxiVehicleDoc as Doc
from app.services import file_store
from app.services.eee_taxi_cost_centres import normalize_vehicle_no
from app.services.eee_taxi_files import shrink_image, store_proof
from app.services.eee_taxi_vehicle_docs import DOCS, FOLDER
from app.services.eee_taxi_vehicles import VehicleRow, get_vehicle_rows, save_vehicle_rows, tidy_date

SHEET = "Vehicle Master"
LOADER = "load_vehicle_master"
# AppSheet's column -> our field. Taken from AppSheet whatever we hold.
THEIRS = {"Fitness Exp": "fitness_expiry", "Insurance Exp": "insurance_expiry", "Tax Expiry": "tax_expiry",
          "Dispatcher": "dispatcher", "Customer": "customer"}
# Filled in only where ours is blank.
BLANKS = {"Regn Date": "registration_date", "Chassis no.": "chassis_no", "Engine no.": "engine_no", "Pollution Expiry": "pollution_expiry"}
DATES = {"fitness_expiry", "insurance_expiry", "tax_expiry", "registration_date", "pollution_expiry"}
FILE_TYPES = {".pdf", ".jpg", ".jpeg", ".png", ".webp"}
MAX_FILE_BYTES = 20 * 1024 * 1024


def _text(value: object, width: int = 60) -> str:
    if isinstance(value, datetime):
        return value.strftime("%d/%m/%Y") if value.year > 1970 else ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = " ".join(str(value if value is not None else "").split())
    return "" if text.upper() in {"", "NA", "N/A", "-", "NONE"} else text[:width]


def read_rows(path: str) -> dict[str, dict]:
    """AppSheet's cabs by plate: our fields, and the papers' file names by kind."""
    book = load_workbook(path, read_only=True, data_only=True)
    if SHEET not in book.sheetnames:
        raise ValueError(f"The workbook has no sheet {SHEET!r}.")
    rows = book[SHEET].iter_rows(values_only=True)
    head = [str(cell).strip() if cell is not None else "" for cell in next(rows)]   # "Tax Expiry " has a space
    found: dict[str, dict] = {}
    for values in rows:
        row = {head[i]: values[i] for i in range(min(len(head), len(values)))}
        plate = normalize_vehicle_no(_text(row.get("Vehicle Number Plate"), 20))
        if not plate:
            continue
        fields = {ours: _text(row.get(theirs)) for theirs, ours in {**THEIRS, **BLANKS}.items()}
        for key in DATES:
            fields[key] = tidy_date(fields[key])
        found[plate] = {**fields, "make": _text(row.get("Make")), "availability": _text(row.get("Availability")),
                        "files": {kind: _text(row.get(column), 255) for kind, _, _, column in DOCS if column and _text(row.get(column), 255)}}
    return found


def merge(ours: list[VehicleRow], theirs: dict[str, dict]) -> tuple[list[VehicleRow], dict]:
    """Our rows with AppSheet's fields on them. Make and availability stay ours."""
    report = {"changed": [], "same": 0, "not_in_ours": sorted(set(theirs) - {row.vehicle_no for row in ours}),
              "not_in_appsheet": [], "availability_differs": []}
    rows = []
    for row in ours:
        there = theirs.get(row.vehicle_no)
        if there is None:
            report["not_in_appsheet"].append(row.vehicle_no)
            rows.append(row)
            continue
        data = row.model_dump()
        changed = []
        for key in THEIRS.values():
            if there[key] and there[key] != data[key]:
                changed.append(f"{key} {data[key] or '(blank)'} -> {there[key]}")
                data[key] = there[key]
        for key in BLANKS.values():
            if there[key] and not data[key]:
                changed.append(f"{key} filled: {there[key]}")
                data[key] = there[key]
        if there["availability"] and there["availability"] != row.availability:
            report["availability_differs"].append(f"{row.vehicle_no}: ours {row.availability or '(blank)'}, AppSheet {there['availability']}")
        if changed:
            report["changed"].append(f"{row.vehicle_no}: " + "; ".join(changed))
        else:
            report["same"] += 1
        rows.append(VehicleRow(**data))
    return rows, report


def file_index(folder: str) -> dict[str, Path]:
    """Every paper under the folder by its file name, lower case."""
    return {path.name.lower(): path for path in Path(folder).rglob("*")
            if path.is_file() and not path.is_symlink() and path.suffix.lower() in FILE_TYPES}


def load_files(db, theirs: dict[str, dict], files: dict[str, Path], write: bool, plates: set[str] | None = None) -> dict:
    report = {"named": 0, "loaded": 0, "already": 0, "kind_here": 0, "not_in_folder": 0, "unreadable": [], "bytes": 0}
    loaded = {name for (name,) in db.query(Doc.source_name).filter(Doc.source_name.isnot(None))}
    have: dict[str, set[str]] = {}
    for plate, kind in db.query(Doc.vehicle_no, Doc.kind):
        have.setdefault(plate, set()).add(kind)
    for plate, row in theirs.items():
        if plates is not None and plate not in plates:
            continue
        for kind, label, _, _ in DOCS:
            reference = row["files"].get(kind)
            if not reference:
                continue
            report["named"] += 1
            if reference in loaded:
                report["already"] += 1
                continue
            if kind in have.get(plate, set()):
                report["kind_here"] += 1   # the web app already holds this paper for the cab
                continue
            path = files.get(reference.replace("\\", "/").split("/")[-1].lower())
            if path is None:
                report["not_in_folder"] += 1
                continue
            try:
                content = path.read_bytes()
                if len(content) > MAX_FILE_BYTES:
                    raise ValueError("larger than 20 MB")
                content_type, suffix = validate_file(content)
                if content_type != "application/pdf":
                    content, content_type, suffix = shrink_image(content, content_type, suffix)
            except Exception as exc:   # one bad file must not stop the load
                report["unreadable"].append(f"{plate}: {path.name} ({exc})")
                continue
            report["loaded"] += 1
            report["bytes"] += len(content)
            have.setdefault(plate, set()).add(kind)
            loaded.add(reference)
            if not write:
                continue
            doc = Doc(vehicle_no=plate, kind=kind, created_by=LOADER, source_name=reference)
            db.add(doc)
            db.flush()
            store_proof(doc, FOLDER, content, content_type, suffix)
            doc.proof_name, doc.proof_type = f"{label}{suffix}", content_type
            db.commit()   # a paper at a time, so a load that stops can be run again from where it was
    return report


def main(argv: list[str]) -> int:
    paths, folder, args = [], "", iter(argv)
    for arg in args:
        if arg == "--files":
            folder = next(args, "")
        elif not arg.startswith("--"):
            paths.append(arg)
    if len(paths) != 1 or (folder and not Path(folder).is_dir()):
        sys.stdout.write((__doc__ or "") + ("\nThe files folder was not found.\n" if folder else ""))
        return 2
    write = "--write" in argv
    init_db()
    if write and folder and not file_store.enabled() and engine.dialect.name != "sqlite":
        sys.stdout.write("File storage is off (SUPABASE_URL and SUPABASE_KEY): the papers would go into the database. Stopped.\n")
        return 2
    with SessionLocal() as db:
        theirs = read_rows(paths[0])
        ours = get_vehicle_rows(db)
        rows, report = merge(ours, theirs)
        if write and report["changed"]:
            save_vehicle_rows(db, rows, LOADER)
        files = load_files(db, theirs, file_index(folder), write, {row.vehicle_no for row in ours}) if folder else None
    say = "Saved" if write else "Would save"
    lines = [f"Database: {engine.url.host or engine.url.database} ({engine.dialect.name}); file storage {'on' if file_store.enabled() else 'off'}",
             f"AppSheet cabs: {len(theirs)}; ours: {len(ours)}; in both: {len(ours) - len(report['not_in_appsheet'])}",
             f"Rows. {say} with AppSheet's fields: {len(report['changed'])}; already the same: {report['same']}"]
    lines += [f"   {text}" for text in report["changed"][:120]]
    if report["availability_differs"]:
        lines.append(f"Availability differs on {len(report['availability_differs'])} (ours kept): " + "; ".join(report["availability_differs"][:20]))
    if report["not_in_ours"]:
        lines.append("In AppSheet, not in our master (not added): " + ", ".join(report["not_in_ours"]))
    if report["not_in_appsheet"]:
        lines.append("In our master, not in AppSheet: " + ", ".join(report["not_in_appsheet"]))
    if files is not None:
        lines += [f"Papers named in the sheet for our cabs: {files['named']}",
                  f"   {say.lower()}: {files['loaded']} ({files['bytes'] / 1_048_576:.1f} MB); already loaded: {files['already']}; "
                  f"the cab already has that paper here: {files['kind_here']}; not in the folder: {files['not_in_folder']}; "
                  f"could not be read: {len(files['unreadable'])}"]
        lines += [f"   {text}" for text in files["unreadable"][:15]]
    lines.append("" if write else "Nothing was saved. Add --write to save.")
    sys.stdout.write("\n".join(line for line in lines if line) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
