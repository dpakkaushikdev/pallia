"""A driver's own pages (``/api/eee-taxi/me``): what a driver signed in with his own login sees, and only his
own rows (``app.services.eee_taxi_driver_portal``). An account with no driver behind it gets 403 here, and a
driver's account is refused everywhere else (``check_eee_right``)."""
from datetime import datetime
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import EeeTaxiCashFile, EeeTaxiDriverDoc, EeeTaxiDriverEntry, User
from app.api.eee_taxi_maintenance import keep_photos, plates
from app.api.eee_taxi_documents import validate_file
from app.services import eee_taxi_app_attendance as att
from app.services import eee_taxi_driver_locations as locations
from app.services import eee_taxi_driver_portal as portal
from app.services import eee_taxi_maintenance as maint
from app.services import eee_taxi_notifications as notes
from app.services import eee_taxi_payslip as payslip
from app.services.auth import get_current_active_user
from app.services.eee_taxi_files import THUMB_HEADERS, THUMB_TYPE, proof_bytes, proof_thumb, shrink_image, store_proof
from app.services.eee_taxi_mis import id_key
from app.services.file_store import FileStoreError

router = APIRouter(prefix="/api/eee-taxi/me", tags=["eee-taxi"])
NO_STORE = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}


def _me(user: User = Depends(get_current_active_user), db: Session = Depends(get_db, scope="function")):
    if not user.driver_id:
        raise HTTPException(403, "These pages are a driver's own: sign in with a driver's login.")
    driver = portal.driver_of(db, user)
    if driver is None:
        raise HTTPException(403, "Your driver record is not in the driver master any more. Ask the office.")
    return driver


@router.get("/home")
def home(driver=Depends(_me), db: Session = Depends(get_db, scope="function")):
    return portal.home(db, driver)


@router.get("/attendance")
def attendance(driver=Depends(_me), db: Session = Depends(get_db, scope="function")):
    """This month so far and last month from Truein: days, hours, overtime, missed punch-outs, a cell a day."""
    return portal.attendance(db, driver)


class LocationIn(BaseModel):
    lat: float
    lng: float
    accuracy_m: float | None = Field(default=None, ge=0)


@router.post("/location")
def location(body: LocationIn, driver=Depends(_me), db: Session = Depends(get_db, scope="function")):
    """The driver's phone sends where it is when he opens the app; the office reads it on the Driver master."""
    try:
        row = locations.save(db, driver.truein_id, body.lat, body.lng, body.accuracy_m)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    db.commit()
    return {"location": locations.response(row)}


# ---- attendance in this app: punch in and out on his own phone (the user, 20 Dec 2026) ----
MAX_SELFIE_BYTES = 4 * 1024 * 1024


def _device_at(text: str) -> datetime | None:
    """The phone's own time of the punch, as ISO; wrong or missing is None (the server's time stands)."""
    text = (text or "").strip()
    if not text:
        return None
    try:
        when = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return when.astimezone(tz=None).replace(tzinfo=None) if when.tzinfo is None else (when - when.utcoffset()).replace(tzinfo=None)


@router.get("/punch/today")
def punch_today(driver=Depends(_me), db: Session = Depends(get_db, scope="function")):
    return att.today_of(db, driver)


@router.post("/punch")
async def punch(kind: str = Form(...), lat: float | None = Form(default=None), lng: float | None = Form(default=None),
                accuracy_m: float | None = Form(default=None), device_at: str = Form(default=""),
                selfie: UploadFile | None = File(default=None), driver=Depends(_me), db: Session = Depends(get_db, scope="function")):
    """An In or an Out with where the phone is and a selfie for HR to look at (no face matching, the user's
    choice). Outside every branch location it is kept and marked, not refused. Nothing of it reaches the
    salary while Truein is the record: HR sees it beside Truein's on the Attendance page."""
    data = await selfie.read() if selfie is not None else b""
    if not data:
        raise HTTPException(422, "Take the selfie: it goes with the punch.")
    if len(data) > MAX_SELFIE_BYTES:
        raise HTTPException(413, "The selfie is over 4 MB.")
    content_type, suffix = validate_file(data)
    if not content_type.startswith("image/"):
        raise HTTPException(422, "The selfie is a photo.")
    data, content_type, suffix = shrink_image(data, content_type, suffix)
    try:
        row = att.punch(db, driver, kind.strip().lower(), lat, lng, accuracy_m, _device_at(device_at))
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from exc
    row.proof_name, row.proof_type = f"{row.kind}-{row.day.isoformat()}{suffix}", content_type
    try:
        store_proof(row, "punches", data, content_type, suffix, thumb=True)
    except FileStoreError as exc:
        db.rollback()
        raise HTTPException(502, f"The selfie could not be kept: {exc}") from exc
    db.commit()
    return {"punch": att.punch_response(row), "today": att.today_of(db, driver)}


@router.get("/punch/{punch_id}/selfie")
def punch_selfie(punch_id: str, driver=Depends(_me), db: Session = Depends(get_db, scope="function")):
    row = db.get(att.Punch, punch_id)
    if row is None or row.driver_key != id_key(driver.truein_id) or not (row.proof_key or row.proof_name):
        raise HTTPException(404, "No selfie with that punch.")
    try:
        data = proof_bytes(row)
    except FileStoreError as exc:
        raise HTTPException(502, str(exc)) from exc
    return Response(data, media_type=row.proof_type or "application/octet-stream", headers=NO_STORE)


@router.post("/notifications/seen")
def seen(driver=Depends(_me), db: Session = Depends(get_db, scope="function")):
    count = notes.mark_seen(db, id_key(driver.truein_id))
    db.commit()
    return {"seen": count}


@router.get("/photo")
def photo(driver=Depends(_me), db: Session = Depends(get_db, scope="function")):
    """The driver's own photo (the hiring file's), small."""
    doc_id = portal.photo_ids(db).get(id_key(driver.truein_id))
    doc = db.get(EeeTaxiDriverDoc, doc_id) if doc_id else None
    if doc is None:
        raise HTTPException(404, "No photo.")
    try:
        small = proof_thumb(doc)
    except FileStoreError as exc:
        raise HTTPException(503, "The photo could not be read just now.") from exc
    if small is None:
        raise HTTPException(404, "No photo.")
    return Response(small, media_type=THUMB_TYPE, headers={"Cache-Control": "private, max-age=3600"})


@router.get("/cash-collections")
def cash_collections(month: str = "", driver=Depends(_me), db: Session = Depends(get_db, scope="function")):
    return portal.collections(db, driver, month)


@router.get("/cash-collections/{collection_id}/files/{file_id}")
def collection_file(collection_id: str, file_id: str, driver=Depends(_me), db: Session = Depends(get_db, scope="function")):
    file = db.get(EeeTaxiCashFile, file_id)
    if file is None or file.collection_id != collection_id:
        raise HTTPException(404, "That photo is no longer kept.")
    row = file.collection if hasattr(file, "collection") else None
    if row is None:
        from app.models import EeeTaxiCashCollection
        row = db.get(EeeTaxiCashCollection, collection_id)
    if row is None or id_key(row.driver_id or "") != id_key(driver.truein_id):
        raise HTTPException(404, "That photo is no longer kept.")
    return Response(proof_bytes(file), media_type=file.proof_type or "application/octet-stream",
                    headers={**NO_STORE, "Content-Disposition": f"inline; filename*=UTF-8''{quote(file.proof_name or 'photo', safe='')}"})


@router.get("/entries")
def entries(driver=Depends(_me), db: Session = Depends(get_db, scope="function")):
    return portal.entries(db, driver)


@router.get("/entries/{entry_id}/evidence")
def entry_evidence(entry_id: str, driver=Depends(_me), db: Session = Depends(get_db, scope="function")):
    row = db.get(EeeTaxiDriverEntry, entry_id)
    if row is None or id_key(row.driver_id or "") != id_key(driver.truein_id) or not row.proof_name:
        raise HTTPException(404, "No document is kept for this entry.")
    return Response(proof_bytes(row), media_type=row.proof_type or "application/octet-stream",
                    headers={**NO_STORE, "Content-Disposition": f"inline; filename*=UTF-8''{quote(row.proof_name, safe='')}"})


@router.get("/cash-pending")
def cash_pending(driver=Depends(_me), db: Session = Depends(get_db, scope="function")):
    return portal.cash_pending(db, driver)


@router.get("/salary")
def salary(driver=Depends(_me), db: Session = Depends(get_db, scope="function")):
    """The submitted months only: a driver never sees the running salary."""
    return {"months": portal.salary_months(db, driver)}


@router.get("/salary/{month}")
def salary_slip(month: str, driver=Depends(_me), db: Session = Depends(get_db, scope="function")):
    slip = portal.salary_slip(db, driver, month)
    if slip is None:
        raise HTTPException(404, "No salary slip for that month: it is not submitted yet.")
    return slip


@router.get("/salary/{month}/slip")
def salary_slip_pdf(month: str, driver=Depends(_me), db: Session = Depends(get_db, scope="function")):
    """The salary slip as a PDF, in the company's own format (22 Dec 2026).

    Built when it is asked for, not kept: the month is frozen when HR submits it, so the same month
    always draws the same slip and one for any past month is there for ever.
    """
    row = portal.salary_row(db, driver, month)
    if row is None:
        raise HTTPException(404, "No salary slip for that month: it is not submitted yet.")
    pdf = payslip.build(db, row, payslip.month_of(month), driver)
    name = payslip.file_name(row, month)
    return Response(content=pdf, media_type="application/pdf", headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}",
        "Cache-Control": "private, no-store"})


@router.get("/assets")
def assets(driver=Depends(_me), db: Session = Depends(get_db, scope="function")):
    return portal.assets(db, driver)


# ---- a problem with the cab (Maintenance, Job cards; 21 Dec 2026) ----

@router.get("/issues")
def issues(driver=Depends(_me), db: Session = Depends(get_db, scope="function")):
    """The driver's own issues, newest first, with what became of each; and what the form offers."""
    return {"issues": maint.own_requests(db, driver), "cabs": sorted(plates(db)), "categories": maint.categories(db)}


@router.post("/issues", status_code=201)
async def file_issue(data: str = Form(...), photos: list[UploadFile] = File(default=[]), driver=Depends(_me),
                     user: User = Depends(get_current_active_user), db: Session = Depends(get_db, scope="function")):
    """The driver reports a problem with a cab, with photos; the maintenance manager is told and decides."""
    try:
        body = maint.RequestIn.model_validate_json(data)
    except ValueError as exc:
        raise HTTPException(422, "The form could not be read: " + str(exc).splitlines()[0]) from exc
    try:
        row = maint.file_request(db, body, plates(db), {}, user, driver=driver)
        kept = await keep_photos(db, "request", row.id, None, photos)
        told = maint.announce(db, row)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from exc
    db.commit()
    return {**maint.request_response(row, kept), "told": told}


@router.get("/issues/{request_id}/photos/{file_id}/thumb")
def issue_photo_thumb(request_id: str, file_id: str, driver=Depends(_me), db: Session = Depends(get_db, scope="function")):
    row = db.get(maint.File, file_id)
    request = db.get(maint.Request, request_id)
    if row is None or request is None or row.ref_id != request.id or request.driver_id != driver.truein_id:
        raise HTTPException(404, "No such photo.")
    try:
        small = proof_thumb(row)
    except FileStoreError as exc:
        raise HTTPException(503, str(exc)) from exc
    if small is None:
        raise HTTPException(404, "That file is not a photo.")
    return Response(small, media_type=THUMB_TYPE, headers=THUMB_HEADERS)
