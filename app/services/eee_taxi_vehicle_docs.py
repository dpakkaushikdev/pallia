"""The papers of a cab of the vehicle master (Masters -> Vehicle master; the user, 18 Dec 2026: AppSheet's vehicle
master kept the RC, insurance, fitness and tax files with the cab). One document a kind on a cab (``other`` may be
several), kept like a driver's hiring document: the file in ``billing-files`` under ``vehicle-docs/``, or in the row
when storage is off. The expiry dates themselves are on the master's row (``eee_taxi_vehicles.EXPIRY_FIELDS``); a
document here is the paper's copy."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from app.models import EeeTaxiVehicleDoc as Doc
from app.services.eee_taxi_files import proof_keys

# kind, what it is called, whether a cab without it counts as missing a paper, AppSheet's column (for the loader).
DOCS = (
    ("rc", "RC", True, "RC Doc."),
    ("insurance", "Insurance", True, "Insurance Doc."),
    ("fitness", "Fitness certificate", True, "Fitness Doc"),
    ("tax", "Road tax receipt", True, "Vehicle Tax"),
    ("pollution", "Pollution certificate", False, ""),
    ("permit", "Permit", False, ""),
    ("other", "Other document", False, ""),
)
DOC_NAMES = {key: name for key, name, _, _ in DOCS}
REQUIRED = tuple(key for key, _, required, _ in DOCS if required)
SEVERAL = "other"
MAX_OTHER = 10
FOLDER = "vehicle-docs"


def kinds() -> list[dict]:
    return [{"key": key, "name": name, "required": required} for key, name, required, _ in DOCS]


def doc_response(doc: Doc) -> dict:
    return {"id": doc.id, "kind": doc.kind, "name": DOC_NAMES.get(doc.kind, doc.kind), "file_name": doc.proof_name,
            "type": doc.proof_type, "pdf": doc.proof_type == "application/pdf",
            "added_by": doc.created_by, "added_at": doc.created_at.isoformat(timespec="seconds") + "Z" if doc.created_at else None,
            "appsheet": bool(doc.source_name)}


def missing(have: set[str]) -> list[str]:
    return [DOC_NAMES[key] for key in REQUIRED if key not in have]


def by_vehicle(db: Session) -> dict[str, list[dict]]:
    """Every cab's documents (no files), by plate."""
    out: dict[str, list[dict]] = {}
    for doc in db.query(Doc).order_by(Doc.vehicle_no, Doc.kind, Doc.created_at):
        out.setdefault(doc.vehicle_no, []).append(doc_response(doc))
    return out


def file_of(db: Session, vehicle_no: str) -> dict:
    """One cab's documents and the required ones it lacks."""
    docs = [doc_response(doc) for doc in db.query(Doc).filter(Doc.vehicle_no == vehicle_no).order_by(Doc.kind, Doc.created_at)]
    return {"vehicle_no": vehicle_no, "docs": docs, "missing": missing({doc["kind"] for doc in docs})}


def add(db: Session, vehicle_no: str, kind: str, editor: str, source_name: str | None = None) -> Doc:
    """A new document row for the cab, flushed so its id is known for the file's key. Raises ValueError when the
    kind is not known, is already on the cab, or the cab has its fill of other documents."""
    if kind not in DOC_NAMES:
        raise ValueError("That kind of document is not known.")
    there = db.query(Doc).filter_by(vehicle_no=vehicle_no, kind=kind).count()
    if kind != SEVERAL and there:
        raise ValueError(f"{DOC_NAMES[kind]} is already on {vehicle_no}. Use Replace to put another in its place.")
    if there >= MAX_OTHER:
        raise ValueError(f"A cab holds at most {MAX_OTHER} other documents.")
    doc = Doc(vehicle_no=vehicle_no, kind=kind, created_by=editor[:120], source_name=source_name, created_at=datetime.utcnow())
    db.add(doc)
    db.flush()
    return doc


def replace(db: Session, old: Doc, editor: str) -> tuple[Doc, list[str]]:
    """A fresh row in an old document's place (a new id, so nothing cached for the old file is shown for the new).
    Returns the row and the storage keys of the old file, to delete once the change is committed."""
    stale = proof_keys(old)
    doc = Doc(vehicle_no=old.vehicle_no, kind=old.kind, created_by=editor[:120], created_at=datetime.utcnow())
    db.delete(old)
    db.flush()    # the old one goes first: one document a kind
    db.add(doc)
    db.flush()
    return doc, stale


def remove(db: Session, doc: Doc) -> list[str]:
    stale = proof_keys(doc)
    db.delete(doc)
    return stale
