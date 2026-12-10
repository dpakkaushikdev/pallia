"""Driver master: a copy of Truein's staff list, with password-protected edits of the web app's own details."""
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import Field
from sqlalchemy.orm import Session

from app.api.eee_taxi_rates import check_edit_password
from app.database import get_db
from app.models import EeeTaxiDriverDoc, EeeTaxiDriverMaster, User
from app.services.auth import require_permission
from app.services.eee_taxi_driver_sync import attendance_today, sync_drivers, sync_if_stale
from app.services.eee_taxi_drivers import DriverRows, get_driver_rows, save_driver_rows
from app.services.eee_taxi_files import THUMB_TYPE, proof_thumb
from app.services.eee_taxi_hiring import photo_ids
from app.services.eee_taxi_master_excel import DRIVER_COLUMNS, XLSX_MEDIA_TYPE, build_master_workbook, download_name
from app.services.eee_taxi_mis import id_key
from app.services.truein import is_configured
from app.services.eee_taxi_rates import get_edit_password_hash
from app.services.file_store import FileStoreError

router = APIRouter(prefix="/api/eee-taxi/drivers", tags=["eee-taxi"])
_eee_user = require_permission("eee_taxi")
# A photo's address changes when HR changes it (Change gives the document a new id), so the browser keeps it.
PHOTO_HEADERS = {"Cache-Control": "private, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff"}


class DriverUpdate(DriverRows):
    edit_password: str = Field(min_length=1, max_length=128)


def _response(db):
    stored = db.get(EeeTaxiDriverMaster, 1)
    rows, today, photos = get_driver_rows(db), attendance_today(db), photo_ids(db)
    return {
        "rows": [row.model_dump() for row in rows],
        # Truein keeps the list and the status; today's clock-ins are keyed by the driver's Truein ID.
        "from_truein": is_configured(),
        "synced_at": stored.synced_at.isoformat() + "Z" if stored and stored.synced_at else None,
        "sync_error": stored.sync_error if stored else None,
        "attendance": {row.truein_id: today[id_key(row.truein_id)] for row in rows if id_key(row.truein_id) in today},
        # The id of each driver's photo in HR -> Driver Hiring; the picture itself is fetched only when shown.
        "photos": {row.truein_id: photos[id_key(row.truein_id)] for row in rows if id_key(row.truein_id) in photos},
        "updated_by": stored.updated_by if stored else None,
        "updated_at": stored.updated_at.isoformat() + "Z" if stored else None,
        "has_edit_password": bool(get_edit_password_hash(db)),
    }


@router.get("")
def read(_: User = Depends(_eee_user), db: Session = Depends(get_db)):
    sync_if_stale(db)
    return _response(db)


@router.get("/photos/{doc_id}")
def photo(doc_id: str, _: User = Depends(_eee_user), db: Session = Depends(get_db)):
    """The small picture of a driver's photo, for the driver master and the trip form's Driver Name list.
    It gives out the photo only: a driver's file also holds his Aadhaar, PAN and bank proof, which stay HR's."""
    doc = db.get(EeeTaxiDriverDoc, doc_id)
    if doc is None or doc.kind != "photo":
        raise HTTPException(404, "No such photo.")
    try:
        small = proof_thumb(doc)
    except FileStoreError as exc:
        raise HTTPException(503, "The photo could not be read just now.") from exc
    if small is None:
        raise HTTPException(404, "No such photo.")
    return Response(small, media_type=THUMB_TYPE, headers=PHOTO_HEADERS)


@router.get("/export")
def export(_: User = Depends(_eee_user), db: Session = Depends(get_db)):
    """The whole driver master as an Excel file, every detail of every driver."""
    content = build_master_workbook("Drivers", DRIVER_COLUMNS, [row.model_dump() for row in get_driver_rows(db)])
    return Response(content, media_type=XLSX_MEDIA_TYPE,
                    headers={"Content-Disposition": f'attachment; filename="{download_name("Driver")}"'})


@router.post("/sync")
def sync(_: User = Depends(_eee_user), db: Session = Depends(get_db)):
    """Copy the staff list from Truein now (it is also refreshed by itself every half hour of use)."""
    result = sync_drivers(db)
    if not result["ok"]:
        raise HTTPException(502, f"The driver master was not changed. {result['error']}")
    return {**_response(db), "sync": result}


@router.put("")
def save(body: DriverUpdate, user: User = Depends(_eee_user), db: Session = Depends(get_db)):
    check_edit_password(db, body.edit_password, user)
    save_driver_rows(db, body.rows, user.email)
    return _response(db)
