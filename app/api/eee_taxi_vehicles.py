"""Vehicle master reads, CSV review, a cab added, changed or deleted by itself (Q-18), the whole list replaced by an
import (by right on the page; no password since 18 Dec 2026), and each cab's papers
(``app.services.eee_taxi_vehicle_docs``) and its live picture from the fleet store Intellicar fills
(``app.services.eee_taxi_fleet``: nothing here asks Intellicar; the fleet page's budgeted poll does)."""
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from loguru import logger
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.uploads import need_upload
from app.database import get_db
from app.models import EeeTaxiVehicleDoc, EeeTaxiVehicleMaster, EeeTaxiVehicleState, User
from app.services import eee_taxi_fleet as fleet
from app.services import eee_taxi_rental as rental
from app.services import eee_taxi_vehicle_docs as docs
from app.services import eee_taxi_vehicle_overview as overview_of
from app.services import eee_user_groups, file_store
from app.services.auth import require_permission
from app.services.eee_rights import ADD, DELETE, SEE, VEHICLE_PAGES, allowed, refusal
from app.services.eee_taxi_cost_centres import normalize_vehicle_no
from app.services.eee_taxi_files import FileStoreError, proof_bytes
from app.services.eee_taxi_master_excel import VEHICLE_COLUMNS, XLSX_MEDIA_TYPE, build_master_workbook, download_name
from app.services.eee_taxi_vehicles import (MAX_DISPATCHERS, VehicleRow, VehicleRows, change_vehicle_rows, get_dispatchers,
                                            get_vehicle_rows, parse_vehicle_csv, save_dispatchers, save_vehicle_rows)
from app.services.master_rows import Change, Refused

router = APIRouter(prefix="/api/eee-taxi/vehicles", tags=["eee-taxi"])
_eee_user = require_permission("eee_taxi")
PRIVATE = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}


class VehicleUpdate(VehicleRows):
    edit_password: str = Field(default="", max_length=128)   # ignored since 18 Dec 2026


class VehicleIn(BaseModel):
    """One cab as Add or Edit on its row sends it. ``was`` is the plate it had on the page: Edit alone sends it, and it
    differs from the row's when the plate itself was corrected. ``seen`` is the cab as the page showed it when the form
    opened: with it only the fields the person changed are written (``Master._theirs``)."""
    model_config = ConfigDict(extra="forbid")
    row: VehicleRow
    was: str = Field(default="", max_length=20)
    seen: VehicleRow | None = None


class DispatchersIn(BaseModel):
    """The dispatchers a cab can be assigned to; Edit on the page keeps it, like the rows themselves."""
    model_config = ConfigDict(extra="forbid")
    names: list[str] = Field(max_length=MAX_DISPATCHERS + 1)
    edit_password: str = Field(default="", max_length=128)   # ignored since 18 Dec 2026


def _response(db, full: bool = False):
    stored = db.get(EeeTaxiVehicleMaster, 1)
    out = {
        "rows": [row.model_dump() for row in get_vehicle_rows(db)],
        "updated_by": stored.updated_by if stored else None,
        "updated_at": stored.updated_at.isoformat() + "Z" if stored else None,
        "dispatchers": get_dispatchers(db),
    }
    if full:   # the master page: each cab's live picture, papers and rental driver; the forms' lookups stay light
        live = fleet.page(db)
        out["live"] = {cab["vehicle_no"]: cab for cab in live["cabs"]}
        out["as_of"], out["configured"] = live["as_of"], live["configured"]
        out["docs"] = docs.by_vehicle(db)
        out["kinds"] = docs.kinds()
        out["rental"] = {record.vehicle_no: {"name": record.driver_name, "truein_id": record.driver_id}
                         for record in rental.by_vehicle(db).values()}
        # IN/OUT is the guard's gate alone (the user, 22 Dec 2026); the stored availability field is not read for it.
        out["out"] = overview_of.out_now(db)
    return out


@router.get("/overview")
def overview(user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """The Overview's figures from beyond the master (km, revenue, challans, job cards, the hub), rights-filtered."""
    return overview_of.overview(db, eee_user_groups.rights_for(db, user))


def _plate(db: Session, plate: str) -> str:
    plate = normalize_vehicle_no(plate)
    if plate not in {row.vehicle_no for row in get_vehicle_rows(db)}:
        raise HTTPException(404, "That cab is not in the vehicle master.")
    return plate


def _doc(db: Session, plate: str, doc_id: str) -> EeeTaxiVehicleDoc:
    doc = db.get(EeeTaxiVehicleDoc, doc_id)
    if doc is None or doc.vehicle_no != plate:
        raise HTTPException(404, "No such document on this cab.")
    return doc


def _overview_beside(db: Session, user: User) -> dict | None:
    """The Overview's figures for whoever may ask ``/overview`` for them; none for anybody else, or when they cannot be read."""
    try:
        rights = eee_user_groups.rights_for(db, user)
        if allowed(rights, VEHICLE_PAGES, SEE):   # the rule of /vehicles/overview itself
            return overview_of.overview(db, rights)
    except Exception as error:      # noqa: BLE001 - the master itself never waits on the Overview's figures
        logger.warning(f"vehicle master: the overview could not be read ({error})")
        db.rollback()
    return None


@router.get("")
def read(full: bool = False, with_overview: bool = Query(False, alias="overview"), user: User = Depends(_eee_user),
         db: Session = Depends(get_db, scope="function")):
    """``overview``: the master's page asks for the Overview's figures in the same request (Q-15), where it made two."""
    reply = _response(db, full)
    if with_overview:
        reply["overview"] = _overview_beside(db, user)
    return reply


@router.get("/export")
def export(only: str = "", _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """The vehicle master as an Excel file, in the columns Import vehicle CSV reads.

    ``only``: "" every cab, "in" the cabs in the hub, "out" the cabs the guard has taken out (the IN/OUT gate
    is the one thing that decides it, 22 Dec 2026; the older "available" / "unavailable" still work). The
    Availability column of the file reads IN or OUT the same way. The file says which it is.
    """
    out = overview_of.out_now(db)
    rows = [dict(row.model_dump(), availability="OUT" if row.vehicle_no in out else "IN") for row in get_vehicle_rows(db)]
    if only in ("in", "available"):
        rows = [row for row in rows if row["availability"] == "IN"]
    elif only in ("out", "unavailable"):
        rows = [row for row in rows if row["availability"] == "OUT"]
    elif only:
        raise HTTPException(422, "Download which cabs: leave it out for every one, or ask for 'in' or 'out'.")
    name = {"in": "Vehicle IN", "available": "Vehicle IN", "out": "Vehicle OUT", "unavailable": "Vehicle OUT"}.get(only, "Vehicle")
    content = build_master_workbook("Vehicles", VEHICLE_COLUMNS, rows)
    return Response(content, media_type=XLSX_MEDIA_TYPE,
                    headers={"Content-Disposition": f'attachment; filename="{download_name(name)}"'})


@router.post("/import-csv")
def preview(file: UploadFile = File(...), _: User = Depends(_eee_user)):
    data = file.file.read(2 * 1024 * 1024 + 1)
    if len(data) > 2 * 1024 * 1024:
        raise HTTPException(413, "Vehicle CSV must be smaller than 2 MB.")
    try:
        return {"rows": [row.model_dump() for row in parse_vehicle_csv(data)]}
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.put("")
def save(body: VehicleUpdate, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """The whole list at once: an import, or a page left open since before Q-18. It needs Edit like any change, and
    Delete when it leaves a cab out, Add when it brings a new one: until the cabs were rows the server could not tell,
    and a list sent by hand got round the Delete tick."""
    before = {row.vehicle_no for row in get_vehicle_rows(db)}
    after = {row.vehicle_no for row in body.rows}
    rights = eee_user_groups.rights_for(db, user)
    for act, moved in ((DELETE, before - after), (ADD, after - before)):
        if moved and not allowed(rights, VEHICLE_PAGES, act):
            raise HTTPException(403, refusal(VEHICLE_PAGES, act))
    save_vehicle_rows(db, body.rows, user.email)
    return _response(db)


def _change(db: Session, user: User, change: Change) -> dict:
    """One cab added, changed or deleted, and nothing else of the master written."""
    try:
        change_vehicle_rows(db, [change], user.email)
    except Refused as exc:
        db.rollback()
        raise HTTPException(409, str(exc)) from exc
    return {"ok": True}


@router.post("/rows")
def add_row(body: VehicleIn, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    return _change(db, user, Change("", body.row))


@router.put("/rows")
def edit_row(body: VehicleIn, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    was = normalize_vehicle_no(body.was or body.row.vehicle_no)
    seen = body.seen if body.seen is not None and body.seen.vehicle_no == was else None
    now = normalize_vehicle_no(body.row.vehicle_no)
    if now != was and not db.query(EeeTaxiVehicleDoc).filter(EeeTaxiVehicleDoc.vehicle_no == now).count():
        # A corrected plate takes its papers with it: left under the old one they showed on no cab and could not be
        # opened, replaced or deleted, since the old plate is no longer in the master. Saved or refused with the row.
        db.query(EeeTaxiVehicleDoc).filter(EeeTaxiVehicleDoc.vehicle_no == was).update(
            {EeeTaxiVehicleDoc.vehicle_no: now}, synchronize_session=False)
    return _change(db, user, Change(was, body.row, seen))


@router.delete("/rows/{plate}")
def delete_row(plate: str, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    return _change(db, user, Change(plate, None))


@router.put("/dispatchers")
def set_dispatchers(body: DispatchersIn, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """The list of dispatchers a cab can be assigned to (the user, 18 Dec 2026)."""
    try:
        names = save_dispatchers(db, body.names, user.email)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    return {"dispatchers": names}


# ---- a cab's papers ----

@router.get("/{plate}/docs")
def read_docs(plate: str, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    return docs.file_of(db, _plate(db, plate))


@router.post("/{plate}/docs", status_code=201)
def add_doc(plate: str, kind: str = Form(...), file: UploadFile = File(...),
                  user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """Adds a paper to a cab. One a kind: a kind already there is replaced with PUT, not added again."""
    plate = _plate(db, plate)
    kept = need_upload(file, "The file is empty.")
    try:
        doc = docs.add(db, plate, kind, user.email)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(409 if "already" in str(exc) else 400, str(exc)) from exc
    except IntegrityError as exc:   # two people added the same paper at the same moment
        db.rollback()
        raise HTTPException(409, f"{docs.DOC_NAMES.get(kind, kind)} was just added to {plate}. Open the cab again.") from exc
    kept.store(doc, docs.FOLDER)
    db.commit()
    logger.info("Vehicle master: {} added to {} by {}", kind, plate, user.email)
    return docs.file_of(db, plate)


@router.put("/{plate}/docs/{doc_id}")
def change_doc(plate: str, doc_id: str, file: UploadFile = File(...),
                     user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """Puts another photo or PDF in a paper's place."""
    plate = _plate(db, plate)
    old = _doc(db, plate, doc_id)
    kept = need_upload(file, "The file is empty.")
    doc, stale = docs.replace(db, old, user.email)
    kept.store(doc, docs.FOLDER)
    db.commit()
    file_store.delete(stale)
    logger.info("Vehicle master: {} of {} replaced by {}", doc.kind, plate, user.email)
    return docs.file_of(db, plate)


@router.delete("/{plate}/docs/{doc_id}", status_code=204)
def remove_doc(plate: str, doc_id: str, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    plate = _plate(db, plate)
    doc = _doc(db, plate, doc_id)
    kind, stale = doc.kind, docs.remove(db, doc)
    db.commit()
    file_store.delete(stale)
    logger.info("Vehicle master: {} of {} removed by {}", kind, plate, user.email)
    return Response(status_code=204)


@router.get("/{plate}/docs/{doc_id}")
def doc_file(plate: str, doc_id: str, inline: bool = False, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    plate = _plate(db, plate)
    doc = _doc(db, plate, doc_id)
    try:
        content = proof_bytes(doc)
    except FileStoreError as exc:
        raise HTTPException(503, "The document could not be read just now. Try again.") from exc
    if not content:
        raise HTTPException(404, "This document has no file." + (" It is in AppSheet." if doc.source_name else ""))
    disposition = "inline" if inline else "attachment"
    return Response(content, media_type=doc.proof_type or "application/octet-stream", headers={
        "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(doc.proof_name or 'document', safe='')}", **PRIVATE})


# ---- where the cab is, in words ----

@router.get("/{plate}/place")
def place(plate: str, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """The place of the cab's last position, looked up once a spot and kept (``fleet.place_of``)."""
    plate = _plate(db, plate)
    state = db.get(EeeTaxiVehicleState, plate)
    if state is None or state.lat is None:
        return {"vehicle_no": plate, "place": "", "lat": None, "lng": None, "seen_at": None}
    return {"vehicle_no": plate, "place": fleet.place_of(db, state), "lat": state.lat, "lng": state.lng,
            "seen_at": state.seen_at.isoformat(timespec="seconds") + "Z" if state.seen_at else None}
