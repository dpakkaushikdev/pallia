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
from app.services.eee_taxi_files import shrink_image, store_document
from app.utils.clock import utcnow
from app.utils.logging_config import logger

# The two clients whose invoices carry documents. The MIS company name is the key.
PROFILES = {"EY": "ey", "PWC": "pwc"}
# What the invoice expects, in the order it attaches them (eee_taxi_documents.CATEGORY_ORDER).
CATEGORIES = ("ds", "parking", "toll_mcd", "gps", "email_screenshot")
EY_ONLY = ("email_screenshot",)
# EY every trip, PWC rentals only -- the same rule missing_documents() goes by.
MAP_TRIP_TYPE = "Rental"
DOC_LABELS = {"ds": "DS", "parking": "Parking", "toll_mcd": "Toll / MCD", "gps": "GPS map",
              "email_screenshot": "Email screenshot"}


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


def _money(value) -> float:
    try:
        return float(str(value or "").replace(",", "").strip() or 0)
    except ValueError:
        return 0.0


def required_for(profile: str, trip_type, parking, toll, mcd) -> tuple[str, ...]:
    """The documents the invoice expects of one trip, in the order it attaches them.

    The same rule as ``eee_taxi_documents.missing_documents``, read off the MIS row instead of the invoice's
    CSV: DS and the map for EY every trip and PWC's rentals, the e-mail screenshot for EY, a parking slip
    when the trip has a parking amount, a toll slip when it has toll or MCD. A PWC point-to-point with no
    parking or toll needs nothing, and a client outside the two profiles never does.
    """
    if not profile:
        return ()
    need = set()
    if profile == "ey" or (trip_type or "").strip() == MAP_TRIP_TYPE:
        need.update(("ds", "gps"))
    if profile == "ey":
        need.add("email_screenshot")
    if _money(parking) > 0:
        need.add("parking")
    if _money(toll) > 0 or _money(mcd) > 0:
        need.add("toll_mcd")
    return tuple(category for category in CATEGORIES if category in need)


def required_documents(trip) -> tuple[str, ...]:
    return required_for(profile_of(trip), trip.trip_type, trip.parking, trip.toll, trip.mcd)


def scan(db, conditions) -> dict[str, dict]:
    """Every EY and PWC trip matching ``conditions``: {trip id: {need, have, missing, closed}}.

    This is what the MIS's Documents column and its "Docs to file" tab read (the user, 23 Dec 2026: "if a doc
    is required like toll is there in MIS but no toll doc so it will show the count in column"). It reads five
    fields a row and never the whole JSON, and one grouped count a client of what is filed, so a month of
    trips costs a few kilobytes and three queries. ``closed`` is the sheet's own status, so the tab can keep
    to the duties that are done: an open trip has no documents yet by nature.
    """
    from sqlalchemy import func

    from app.models import EeeTaxiMisTrip as Trip
    from app.services.eee_taxi_documents import available_documents, normalize_route
    from app.services.eee_taxi_mis_query import _closed, field

    rows = db.query(Trip.id, Trip.company_name, field("route_no"), field("trip_type"), field("parking"),
                    field("toll"), field("mcd"), _closed()).filter(
        func.upper(Trip.company_name).in_(list(PROFILES)), *conditions).all()
    routes: dict[str, set[str]] = {}
    wanted = []
    for trip_id, company, route, trip_type, parking, toll, mcd, closed in rows:
        profile = PROFILES.get((company or "").strip().upper(), "")
        need = required_for(profile, trip_type, parking, toll, mcd)
        if not need:
            continue
        routes.setdefault(profile, set()).add(route)
        wanted.append((trip_id, profile, normalize_route(route), need, bool(closed)))
    have = {profile: available_documents(db, found, profile) for profile, found in routes.items()}
    out = {}
    for trip_id, profile, route, need, closed in wanted:
        present = have[profile].get(route, {})
        got = tuple(category for category in need if present.get(category))
        out[trip_id] = {"need": len(need), "have": len(got), "closed": closed,
                        "missing": [DOC_LABELS[category] for category in need if category not in got]}
    return out


def to_file(scanned: dict[str, dict]) -> set[str]:
    """The closed trips whose documents are not all filed: what the "Docs to file" tab lists and counts."""
    return {trip_id for trip_id, one in scanned.items() if one["closed"] and one["have"] < one["need"]}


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


def _file_map(db, entry, trip, picture: bytes, who: str) -> None:
    """The map as it is filed: drawn as a PNG, kept as whatever is smaller (a quarter of it, as a JPEG)."""
    data, content_type, suffix = shrink_image(picture, "image/png", ".png")
    replace_file(db, entry, "gps", data, map_name(entry.route_no, trip.date).removesuffix(".png") + suffix, content_type, who)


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


def _cab(trip) -> str:
    cab = (trip.cab_no or "").strip().upper().replace(" ", "")
    if not cab:
        raise MapNotDrawn("No cab number on the trip, so the tracker cannot be asked.")
    return cab


def _map_wanted_or_raise(trip) -> str:
    profile = profile_of(trip)
    if not profile or not map_wanted(trip):
        raise MapNotDrawn("This trip's invoice does not carry a GPS map.")
    return profile


def picture(trip, cab: str, route: str) -> tuple[bytes, int]:
    """The map's PNG for the trip's own times, and how many tracker points it holds. One history call."""
    from app.services import intellicar

    when = trip_map.window(trip)
    if when is None:
        raise MapNotDrawn("The pick-up and drop times do not make a window the tracker can be asked for.")
    if not intellicar.is_configured():
        raise MapNotDrawn("The tracker is not set up, so no map can be drawn.")
    try:
        points = trip_map.trail(cab, *when)
    except Exception as exc:
        logger.warning("The tracker would not give {}'s trail: {}", cab, exc)
        raise MapNotDrawn("The tracker did not answer. Try again, or attach the map by hand.") from exc
    if len(points) < 2:
        raise MapNotDrawn(f"The tracker has no trail for {cab} between those times.")
    title = f"{trip.company_name} · {route} · {trip.date}"
    lines = tuple(part for part in (
        f"Cab {cab}",
        f"Driver {trip.driver_name}" if (trip.driver_name or "").strip() else "",
        f"{trip.pickup_time} to {trip.drop_time}",
        f"{trip.total_kms} km on the sheet" if (trip.total_kms or "").strip() else "",
        f"{len(points)} tracker points",
    ) if part)
    return trip_map.draw(points, title, lines), len(points)


def map_name(route: str, day) -> str:
    return f"GPS {route} {day}.png".replace("/", "-")


def preview_map(trip) -> tuple[bytes, int]:
    """The map drawn for the times as typed and handed back, filed nowhere (the user, 23 Dec 2026: "there
    should be preview as well before i save why would i save without check"). The form shows it; what the
    dispatcher accepts comes back through ``keep_map`` when the trip saves, so the tracker is asked once."""
    _map_wanted_or_raise(trip)
    route = " ".join((trip.route_no or "").split()).upper() or "(no route no)"
    return picture(trip, _cab(trip), route)


def keep_map(db, trip, data: bytes, who: str) -> dict:
    """File a previewed map as the trip's GPS document, in place of any map there before."""
    profile = _map_wanted_or_raise(trip)
    entry = entry_for(db, profile, trip.route_no, who, trip_day(trip))
    _file_map(db, entry, trip, data, who)
    db.commit()
    return {"kept": True, "route_no": entry.route_no, "size": len(data)}


def draw_map(db, trip, who: str, force: bool = False) -> dict:
    """Read the cab's trail for the trip's window, draw it, and file it as the GPS document.

    One Intellicar history call. Raises MapNotDrawn with a plain reason when it cannot be done; the
    close has already been saved by then, so nothing is lost by it failing.
    """
    profile = _map_wanted_or_raise(trip)
    cab = _cab(trip)
    if trip_map.window(trip) is None:   # before an entry is made for times that cannot be drawn
        raise MapNotDrawn("The pick-up and drop times do not make a window the tracker can be asked for.")
    route = " ".join((trip.route_no or "").split()).upper()
    if not route:
        entry_for(db, profile, trip.route_no, who, trip_day(trip))   # says why: no route to hang a document on
    there = db.scalar(select(EeeTaxiDocumentEntry).where(
        EeeTaxiDocumentEntry.client_profile == profile, EeeTaxiDocumentEntry.route_no == route))
    if there is not None and has(there, "gps") and not force:
        return {"drawn": False, "already": True, "route_no": there.route_no}
    db.commit()   # no pooled backend is held through the tracker and tile calls (24 Dec 2026)
    # Drawn before an entry is made for it: a cab with no trail used to leave an empty entry in Documents.
    drawn, points = picture(trip, cab, route)
    entry = entry_for(db, profile, trip.route_no, who, trip_day(trip))
    _file_map(db, entry, trip, drawn, who)
    db.commit()
    return {"drawn": True, "already": False, "route_no": entry.route_no, "points": points, "size": len(drawn)}


# ---- the km, from the same tracker (the user, 23 Dec 2026) ----

def _ist(when) -> str:
    from datetime import timedelta
    return (when + timedelta(hours=5, minutes=30)).strftime("%d/%m/%Y %H:%M")


def tracker_km(db, trip) -> dict:
    """What the cab's tracker says the trip ran: the distance, and the odometer it started and ended on.

    "cant we pick odometer start and end ... also make sure this api km arent the final user can edit as
    well" and "skip for those vehicle which has not working gps ... it doesnt matter if there is a gap of
    few kms so u can go ahead" (the user, 23 Dec 2026). So the figures are offered to the form, never
    written to the trip here, and a cab whose tracker has not reported since before the trip began is
    not asked at all: the fleet store's ``seen_at`` is the tracker's own last report, and one that fell
    silent before the pick-up has nothing to say about the trip. A cab the store has never heard of is
    still asked, since the store may simply be young. The answer is always 200 with ``filled`` and a
    ``note``: a dead tracker is a fact for the form to print, not an error.
    """
    from app.models import EeeTaxiVehicleState
    from app.services import intellicar

    cab = (trip.cab_no or "").strip().upper().replace(" ", "")
    if not cab:
        return {"filled": False, "note": "No cab number on the trip."}
    if (trip.hired or "").strip():
        return {"filled": False, "note": "A hired cab has no tracker of ours."}
    when = trip_map.window(trip, pad=False)
    if when is None:
        return {"filled": False, "note": "Fill in the pick-up and drop times first: the tracker is asked for that window."}
    if not intellicar.is_configured():
        return {"filled": False, "note": "The tracker is not set up."}
    state = db.get(EeeTaxiVehicleState, cab)
    if state is not None and state.seen_at is not None and state.seen_at < when[0]:
        return {"filled": False, "note": f"{cab}'s tracker has not reported since {_ist(state.seen_at)}, before this trip began. Type the km."}
    db.rollback()   # the read is done; nothing is held through the tracker call
    try:
        found = intellicar.distance_travelled(cab, *when)
    except intellicar.IntellicarError as exc:
        logger.info("Intellicar gave no distance for {}: {}", cab, str(exc)[:120])
        return {"filled": False, "note": "The tracker did not answer. Try again, or type the km."}
    distance = trip_map._num(found.get("distance"))
    if not distance or distance <= 0:
        return {"filled": False, "note": f"The tracker recorded no running for {cab} between those times. Type the km."}
    start, end = trip_map._num(found.get("startodo")), trip_map._num(found.get("endodo"))
    odometers = start is not None and end is not None and end >= start
    return {"filled": True, "distance": round(distance, 1),
            "start_odo": int(round(start)) if odometers else None, "end_odo": int(round(end)) if odometers else None,
            "note": ""}
