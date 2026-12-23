"""A trip's supporting documents, filed from the MIS at close (the user, 22 Dec 2026).

"when user closes a trip he should get option to attach the docuemnts isnt compulasory but user should
have option at close and map where required will be auto picked based on trip start and end time".

The store is the one the invoice run already reads (``eee_taxi_documents``): an entry a
(client profile, DS no/Route No) with a file a category. Nothing about invoicing changes -- this only
fills that store from the trip form instead of from the Documents tab, so a dispatcher files the
paperwork while the trip is in front of him rather than someone hunting for it at month end.

The **GPS** map is drawn here and not uploaded: see ``eee_taxi_trip_map``.
"""
from hashlib import sha256

from sqlalchemy import select

from app.models import EeeTaxiDocumentAudit, EeeTaxiDocumentEntry, EeeTaxiDocumentFile
from app.services import eee_taxi_trip_map as trip_map
from app.services.eee_taxi_files import store_document
from app.utils.clock import utcnow
from app.utils.logging_config import logger

# The two clients whose invoices carry documents. The MIS company name is the key.
PROFILES = {"EY": "ey", "PWC": "pwc"}
# What the invoice expects, in the order it attaches them (eee_taxi_documents.CATEGORY_ORDER).
CATEGORIES = ("ds", "parking", "toll_mcd", "gps", "email_screenshot")
EY_ONLY = ("email_screenshot",)
# EY every trip, PWC rentals only -- the same rule missing_documents() goes by.
MAP_TRIP_TYPE = "Rental"


def profile_of(trip) -> str:
    """'ey', 'pwc', or '' for a client whose invoice carries no documents."""
    return PROFILES.get((trip.company_name or "").strip().upper(), "")


def categories_for(profile: str) -> tuple[str, ...]:
    return tuple(c for c in CATEGORIES if profile == "ey" or c not in EY_ONLY)


def map_wanted(trip) -> bool:
    """Does this trip's invoice want a GPS map? EY every trip, PWC its rentals."""
    profile = profile_of(trip)
    if profile == "ey":
        return True
    return profile == "pwc" and (trip.trip_type or "").strip() == MAP_TRIP_TYPE


def offer(trip) -> dict:
    """What the close form should show: the categories, and whether a map will be drawn.

    The form is read for an **open** trip, before the drop time is typed, so the window is not judged
    here -- only whether the invoice wants a map and a cab exists to ask. The window is checked when the
    map is drawn, after the close has saved the times (found in the browser, 22 Dec 2026: every open EY
    trip read "no window" on its own close form).
    """
    profile = profile_of(trip)
    if not profile:
        return {"profile": "", "categories": [], "map": False, "why": ""}
    wanted = map_wanted(trip)
    why = "No cab number on the trip, so the tracker cannot be asked." if wanted and not (trip.cab_no or "").strip() else ""
    return {"profile": profile, "categories": list(categories_for(profile)),
            "map": wanted and not why, "why": why, "route_no": (trip.route_no or "").strip()}


# ---- the entry and its files ----

def entry_for(db, profile: str, route_no: str, who: str, document_date=None) -> EeeTaxiDocumentEntry:
    """The Documents entry for this route, made if it is not there yet. Not committed.

    ``document_date`` is the trip's date: the Documents tab filters its list by it, so an entry made here
    without one was invisible there however it was searched for, while the History tab (no date filter)
    showed it (the user, 23 Dec 2026, on DEL-GUR-5126-S7NB). An entry that already has a date keeps it;
    one that has none takes the trip's.
    """
    route = " ".join((route_no or "").split()).upper()
    if not route:
        raise ValueError("This trip has no DS no/Route No, so its documents have nothing to hang on.")
    entry = db.scalar(select(EeeTaxiDocumentEntry).where(
        EeeTaxiDocumentEntry.client_profile == profile, EeeTaxiDocumentEntry.route_no == route))
    if entry is None:
        entry = EeeTaxiDocumentEntry(client_profile=profile, route_no=route, created_by=who, document_date=document_date)
        db.add(entry)
        db.flush()
    elif entry.document_date is None and document_date is not None:
        entry.document_date = document_date
    return entry


def trip_day(trip):
    """The trip's date as a date, or None when it cannot be read."""
    from datetime import date
    try:
        return date.fromisoformat(str(trip.date or "").strip()[:10])
    except ValueError:
        return None


def put_file(db, entry, category: str, data: bytes, filename: str, content_type: str, who: str) -> bool:
    """Add one file to the entry. False when that very file is already on it (the same upload twice).

    The entry is left **saved**, so the invoice run picks it up without anyone opening the Documents
    tab: a file filed at close is as finished as one filed there (my reading, 22 Dec 2026).
    """
    digest = sha256(data).hexdigest()
    if any(f.category == category and f.sha256 == digest for f in entry.files):
        return False
    suffix = "." + (filename.rsplit(".", 1)[-1] if "." in filename else "bin")
    column, key = store_document(entry.id, data, content_type, suffix)
    entry.files.append(EeeTaxiDocumentFile(category=category, filename=filename, content_type=content_type,
                                           size=len(data), sha256=digest, data=column, storage_key=key,
                                           uploaded_by=who))
    entry.updated_at = utcnow()
    entry.is_saved = True
    db.add(EeeTaxiDocumentAudit(entry_id=entry.id, client_profile=entry.client_profile, route_no=entry.route_no,
                                action="file_added", actor=who,
                                details={"category": category, "filename": filename, "from": "trip close"}))
    return True


def replace_file(db, entry, category: str, data: bytes, filename: str, content_type: str, who: str) -> bool:
    """The same, with any earlier file of that category taken off first. Used by the map, which is redrawn."""
    gone = [f for f in entry.files if f.category == category]
    for old in gone:
        entry.files.remove(old)
    if gone:
        # The same window drawn again gives the same bytes, so the row must be off the table before the
        # new one goes on it: entry_id + category + sha256 is unique.
        db.flush()
    return put_file(db, entry, category, data, filename, content_type, who)


def has(entry, category: str) -> bool:
    return any(f.category == category for f in entry.files)


def entry_of(db, profile: str, route_no: str) -> EeeTaxiDocumentEntry | None:
    route = " ".join((route_no or "").split()).upper()
    if not route or not profile:
        return None
    return db.scalar(select(EeeTaxiDocumentEntry).where(
        EeeTaxiDocumentEntry.client_profile == profile, EeeTaxiDocumentEntry.route_no == route))


def filed(db, profile: str, route_no: str) -> dict:
    """{category: how many files} already on this route, for the form to show. Reads no file."""
    entry = entry_of(db, profile, route_no)
    if entry is None:
        return {}
    out = {}
    for file in entry.files:
        out[file.category] = out.get(file.category, 0) + 1
    return out


def files_filed(db, profile: str, route_no: str) -> dict:
    """{category: [{id, filename, content_type, size}]}: what the form lists, opens and removes. Reads no file."""
    entry = entry_of(db, profile, route_no)
    if entry is None:
        return {}
    out: dict[str, list] = {}
    for file in entry.files:
        out.setdefault(file.category, []).append({"id": file.id, "filename": file.filename,
                                                  "content_type": file.content_type, "size": file.size})
    return out


def file_of(db, profile: str, route_no: str, file_id: str) -> EeeTaxiDocumentFile | None:
    """One of the route's files, by id, or None when it is not this route's."""
    entry = entry_of(db, profile, route_no)
    if entry is None:
        return None
    return next((file for file in entry.files if file.id == file_id), None)


def remove_file(db, entry, file, who: str) -> None:
    """Take one file off the entry, as the Documents tab's Remove does; the stored copy goes with it."""
    from app.services import file_store
    from app.services.eee_taxi_files import document_keys
    keys = document_keys([file])
    entry.files.remove(file)
    entry.updated_at = utcnow()
    db.add(EeeTaxiDocumentAudit(entry_id=entry.id, client_profile=entry.client_profile, route_no=entry.route_no,
                                action="file_removed", actor=who,
                                details={"category": file.category, "filename": file.filename, "from": "trip close"}))
    db.commit()
    file_store.delete(keys)


# ---- the map ----

class MapNotDrawn(Exception):
    """The map could not be made; the reason is the message, and it is shown to the dispatcher."""


def draw_map(db, trip, who: str, force: bool = False) -> dict:
    """Read the cab's trail for the trip's window, draw it, and file it as the GPS document.

    One Intellicar history call. Raises MapNotDrawn with a plain reason when it cannot be done; the
    close has already been saved by then, so nothing is lost by it failing.
    """
    from app.services import intellicar

    profile = profile_of(trip)
    if not profile or not map_wanted(trip):
        raise MapNotDrawn("This trip's invoice does not carry a GPS map.")
    cab = (trip.cab_no or "").strip().upper().replace(" ", "")
    if not cab:
        raise MapNotDrawn("No cab number on the trip, so the tracker cannot be asked.")
    when = trip_map.window(trip)
    if when is None:
        raise MapNotDrawn("The pick-up and drop times do not make a window the tracker can be asked for.")
    if not intellicar.is_configured():
        raise MapNotDrawn("The tracker is not set up, so no map can be drawn.")

    entry = entry_for(db, profile, trip.route_no, who, trip_day(trip))
    if has(entry, "gps") and not force:
        return {"drawn": False, "already": True, "route_no": entry.route_no}

    try:
        points = trip_map.trail(cab, *when)
    except Exception as exc:
        logger.warning("The tracker would not give {}'s trail: {}", cab, exc)
        raise MapNotDrawn("The tracker did not answer. Try again, or attach the map by hand.") from exc
    if len(points) < 2:
        raise MapNotDrawn(f"The tracker has no trail for {cab} between those times.")

    title = f"{trip.company_name} · {entry.route_no} · {trip.date}"
    lines = tuple(part for part in (
        f"Cab {cab}",
        f"Driver {trip.driver_name}" if (trip.driver_name or "").strip() else "",
        f"{trip.pickup_time} to {trip.drop_time}",
        f"{trip.total_kms} km on the sheet" if (trip.total_kms or "").strip() else "",
        f"{len(points)} tracker points",
    ) if part)
    picture = trip_map.draw(points, title, lines)
    name = f"GPS {entry.route_no} {trip.date}.png".replace("/", "-")
    replace_file(db, entry, "gps", picture, name, "image/png", who)
    db.commit()
    return {"drawn": True, "already": False, "route_no": entry.route_no, "points": len(points),
            "size": len(picture)}
