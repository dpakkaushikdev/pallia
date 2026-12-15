"""A driver's own pages (``/api/eee-taxi/me``): what a driver signed in with his own login sees, and only his
own rows (``app.services.eee_taxi_driver_portal``). An account with no driver behind it gets 403 here, and a
driver's account is refused everywhere else (``check_eee_right``)."""
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import EeeTaxiCashFile, EeeTaxiDriverDoc, EeeTaxiDriverEntry, User
from app.services import eee_taxi_driver_locations as locations
from app.services import eee_taxi_driver_portal as portal
from app.services import eee_taxi_notifications as notes
from app.services.auth import get_current_active_user
from app.services.eee_taxi_files import THUMB_TYPE, proof_bytes, proof_thumb
from app.services.eee_taxi_mis import id_key
from app.services.file_store import FileStoreError

router = APIRouter(prefix="/api/eee-taxi/me", tags=["eee-taxi"])
NO_STORE = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}


def _me(user: User = Depends(get_current_active_user), db: Session = Depends(get_db)):
    if not user.driver_id:
        raise HTTPException(403, "These pages are a driver's own: sign in with a driver's login.")
    driver = portal.driver_of(db, user)
    if driver is None:
        raise HTTPException(403, "Your driver record is not in the driver master any more. Ask the office.")
    return driver


@router.get("/home")
def home(driver=Depends(_me), db: Session = Depends(get_db)):
    return portal.home(db, driver)


@router.get("/attendance")
def attendance(driver=Depends(_me), db: Session = Depends(get_db)):
    """This month so far and last month from Truein: days, hours, overtime, missed punch-outs, a cell a day."""
    return portal.attendance(db, driver)


class LocationIn(BaseModel):
    lat: float
    lng: float
    accuracy_m: float | None = Field(default=None, ge=0)


@router.post("/location")
def location(body: LocationIn, driver=Depends(_me), db: Session = Depends(get_db)):
    """The driver's phone sends where it is when he opens the app; the office reads it on the Driver master."""
    try:
        row = locations.save(db, driver.truein_id, body.lat, body.lng, body.accuracy_m)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    db.commit()
    return {"location": locations.response(row)}


@router.post("/notifications/seen")
def seen(driver=Depends(_me), db: Session = Depends(get_db)):
    count = notes.mark_seen(db, id_key(driver.truein_id))
    db.commit()
    return {"seen": count}


@router.get("/photo")
def photo(driver=Depends(_me), db: Session = Depends(get_db)):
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
def cash_collections(month: str = "", driver=Depends(_me), db: Session = Depends(get_db)):
    return portal.collections(db, driver, month)


@router.get("/cash-collections/{collection_id}/files/{file_id}")
def collection_file(collection_id: str, file_id: str, driver=Depends(_me), db: Session = Depends(get_db)):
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
def entries(driver=Depends(_me), db: Session = Depends(get_db)):
    return portal.entries(db, driver)


@router.get("/entries/{entry_id}/evidence")
def entry_evidence(entry_id: str, driver=Depends(_me), db: Session = Depends(get_db)):
    row = db.get(EeeTaxiDriverEntry, entry_id)
    if row is None or id_key(row.driver_id or "") != id_key(driver.truein_id) or not row.proof_name:
        raise HTTPException(404, "No document is kept for this entry.")
    return Response(proof_bytes(row), media_type=row.proof_type or "application/octet-stream",
                    headers={**NO_STORE, "Content-Disposition": f"inline; filename*=UTF-8''{quote(row.proof_name, safe='')}"})


@router.get("/cash-pending")
def cash_pending(driver=Depends(_me), db: Session = Depends(get_db)):
    return portal.cash_pending(db, driver)


@router.get("/salary")
def salary(driver=Depends(_me), db: Session = Depends(get_db)):
    """The submitted months only: a driver never sees the running salary."""
    return {"months": portal.salary_months(db, driver)}


@router.get("/salary/{month}")
def salary_slip(month: str, driver=Depends(_me), db: Session = Depends(get_db)):
    slip = portal.salary_slip(db, driver, month)
    if slip is None:
        raise HTTPException(404, "No salary slip for that month: it is not submitted yet.")
    return slip


@router.get("/assets")
def assets(driver=Depends(_me), db: Session = Depends(get_db)):
    return portal.assets(db, driver)
