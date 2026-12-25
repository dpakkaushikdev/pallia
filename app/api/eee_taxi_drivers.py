"""Driver master: a copy of Truein's staff list, a driver's own details changed by themselves (Q-18), and
each Daily Rental driver's security deposit and cab (``app.services.eee_taxi_rental``)."""
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy.orm import Session

from app.api.uploads import need_upload
from app.database import get_db
from app.models import EeeTaxiDriverDoc, EeeTaxiDriverMaster, User
from app.services import eee_taxi_driver_logins as logins
from app.services import eee_taxi_driver_locations as locations
from app.services import eee_taxi_rental as rental
from app.services import eee_user_groups, file_store
from app.services.auth import require_admin, require_permission
from app.services.eee_rights import ADD, DELETE, allowed, refusal
from app.services.eee_taxi_driver_sync import attendance_today, sync_drivers
from app.services.eee_taxi_drivers import DriverRow, DriverRows, change_driver_rows, get_driver_rows, save_driver_rows
from app.services.eee_taxi_files import THUMB_TYPE, proof_bytes, proof_thumb
from app.services.eee_taxi_hiring import photo_ids
from app.services.eee_taxi_master_excel import DRIVER_COLUMNS, XLSX_MEDIA_TYPE, build_master_workbook, download_name
from app.services.eee_taxi_mis import id_key
from app.services.truein import is_configured
from app.services.eee_taxi_rates import get_edit_password_hash
from app.services.file_store import FileStoreError
from app.services.master_rows import Change, Refused
from app.utils.clock import utcnow

router = APIRouter(prefix="/api/eee-taxi/drivers", tags=["eee-taxi"])
_eee_user = require_permission("eee_taxi")
# A photo's address changes when HR changes it (Change gives the document a new id), so the browser keeps it.
PHOTO_HEADERS = {"Cache-Control": "private, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff"}


DRIVER_PAGES = ("masters.drivers",)


class DriverUpdate(DriverRows):
    edit_password: str = Field(default="", max_length=128)   # ignored since 18 Dec 2026


class DriverIn(BaseModel):
    """One driver as Add or Edit on their row sends them; ``was`` is the row's own id on the page (Edit alone), and
    ``seen`` the driver as the page showed them when the form opened: with it only the fields the person changed are
    written (``Master._theirs``), so a page open since the morning does not put back what Truein has changed since."""
    model_config = ConfigDict(extra="forbid")
    row: DriverRow
    was: str = Field(default="", max_length=40)
    seen: DriverRow | None = None


def _response(db):
    stored = db.get(EeeTaxiDriverMaster, 1)
    rows, today, photos = get_driver_rows(db), attendance_today(db), photo_ids(db)
    spots = {id_key(driver_id): spot for driver_id, spot in locations.by_driver(db).items()}
    return {
        "rows": [row.model_dump() for row in rows],
        # Truein keeps the list and the status; today's clock-ins are keyed by the driver's Truein ID.
        "from_truein": is_configured(),
        "synced_at": stored.synced_at.isoformat() + "Z" if stored and stored.synced_at else None,
        "sync_error": stored.sync_error if stored else None,
        "attendance": {row.truein_id: today[id_key(row.truein_id)] for row in rows if id_key(row.truein_id) in today},
        # The id of each driver's photo in HR -> Driver Hiring; the picture itself is fetched only when shown.
        "photos": {row.truein_id: photos[id_key(row.truein_id)] for row in rows if id_key(row.truein_id) in photos},
        # Each Daily Rental driver's deposit and cab, by Truein ID (the proof itself is fetched only when opened).
        "rental": {record.driver_id: rental.summary(record) for record in rental.records(db).values()},
        # Where each driver's phone last was, by Truein ID, sent by his own login (eee_taxi_driver_locations).
        "locations": {row.truein_id: spots[key] for row in rows if (key := id_key(row.truein_id)) in spots},
        "updated_by": stored.updated_by if stored else None,
        "updated_at": stored.updated_at.isoformat() + "Z" if stored else None,
        "has_edit_password": bool(get_edit_password_hash(db)),
    }


@router.get("")
def read(_: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    return _response(db)


@router.get("/photos/{doc_id}")
def photo(doc_id: str, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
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
def export(only: str = "", _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """The driver master as an Excel file, every detail of every driver.

    ``only``: "" everyone, "active" those working, "deactive" those who have left. The status is Truein's.
    """
    rows = [row.model_dump() for row in get_driver_rows(db)]
    working = lambda row: (row.get("status") or "").strip().lower() == "active"   # noqa: E731
    if only == "active":
        rows = [row for row in rows if working(row)]
    elif only == "deactive":
        rows = [row for row in rows if not working(row)]
    elif only:
        raise HTTPException(422, "Download which drivers: leave it out for everyone, or ask for 'active' or 'deactive'.")
    name = {"active": "Driver active", "deactive": "Driver deactive"}.get(only, "Driver")
    content = build_master_workbook("Drivers", DRIVER_COLUMNS, rows)
    return Response(content, media_type=XLSX_MEDIA_TYPE,
                    headers={"Content-Disposition": f'attachment; filename="{download_name(name)}"'})


@router.post("/sync")
def sync(_: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """Copy the staff list from Truein now (it is also refreshed by itself every half hour of use)."""
    result = sync_drivers(db)
    if not result["ok"]:
        raise HTTPException(502, f"The driver master was not changed. {result['error']}")
    return {**_response(db), "sync": result}


@router.put("")
def save(body: DriverUpdate, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """The whole list at once: a page left open since before Q-18. It needs Edit like any change, and Delete when it
    leaves a driver out, Add when it brings a new one (see the vehicle master's)."""
    before = {row.driver_id for row in get_driver_rows(db)}
    after = {row.driver_id for row in body.rows}
    rights = eee_user_groups.rights_for(db, user)
    for act, moved in ((DELETE, before - after), (ADD, after - before)):
        if moved and not allowed(rights, DRIVER_PAGES, act):
            raise HTTPException(403, refusal(DRIVER_PAGES, act))
    save_driver_rows(db, body.rows, user.email)
    return _response(db)


def _change(db: Session, user: User, change: Change) -> dict:
    """One driver added, changed or deleted, and nothing else of the master written."""
    try:
        change_driver_rows(db, [change], user.email)
    except Refused as exc:
        db.rollback()
        raise HTTPException(409, str(exc)) from exc
    return {"ok": True}


@router.post("/rows")
def add_row(body: DriverIn, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    return _change(db, user, Change("", body.row.model_copy(update={"driver_id": ""})))


@router.put("/rows")
def edit_row(body: DriverIn, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    if not (body.was or body.row.driver_id):
        raise HTTPException(422, "Say which driver this is.")
    was = body.was or body.row.driver_id
    seen = body.seen if body.seen is not None and body.seen.driver_id == was else None
    return _change(db, user, Change(was, body.row, seen))


@router.delete("/rows/{driver_id}")
def delete_row(driver_id: str, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    return _change(db, user, Change(driver_id, None))


# ---- a Daily Rental driver's security deposit and cab ----


def _driver(db: Session, driver_id: str) -> DriverRow:
    """A driver of the master by his master row id (the Truein ID has slashes, so it is not in the address)."""
    row = next((row for row in get_driver_rows(db) if row.driver_id == driver_id), None)
    if row is None:
        raise HTTPException(404, "No such driver in the driver master.")
    return row


@router.get("/{driver_id}/rental")
def read_rental(driver_id: str, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    driver = _driver(db, driver_id)
    return rental.response(db, driver, rental.record_of(db, id_key(driver.truein_id)))


@router.put("/{driver_id}/rental")
def save_rental(driver_id: str, body: rental.RentalIn, user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """The deposit and the cab of a Daily Rental driver; an empty cab releases the one he has."""
    driver = _driver(db, driver_id)
    try:
        record = rental.save(db, driver, body, user.email)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return rental.response(db, driver, record)


@router.post("/{driver_id}/rental/proof")
def rental_proof_upload(driver_id: str, proof: UploadFile = File(...), user: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    """The proof of the security deposit, a photo or PDF, kept with the driver's rental record."""
    driver = _driver(db, driver_id)
    record = rental.record_of(db, id_key(driver.truein_id))
    if record is None:
        raise HTTPException(400, "Save the deposit first, then attach its proof.")
    kept = need_upload(proof, "Attach the proof of the deposit: a PDF or a photo.", what="The proof", fallback=f"deposit-{driver.driver_id}")
    stale = kept.store(record, "rental-deposits")
    record.updated_by, record.updated_at = user.email, utcnow()
    db.commit()
    file_store.delete(stale)
    return rental.response(db, driver, record)


# ---- a driver's own login (the user, 15 Dec 2026): made by an admin, with a password the admin can always see ----
class LoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    email: EmailStr
    password: str = Field(min_length=6, max_length=64)
    is_active: bool = True


def _login_response(driver: DriverRow, user: User | None) -> dict:
    # suggested: the password the company's rule gives this driver (the user, 15 Dec 2026), offered when a login is made.
    return {"driver_id": driver.driver_id, "truein_id": driver.truein_id, "name": driver.name, "exists": user is not None,
            "email": user.email if user else (driver.email or ""), "password": (user.driver_password or "") if user else "",
            "suggested": logins.rule_password(driver.name, driver.date_of_birth),
            "is_active": user.is_active if user else True,
            "last_login": user.last_login.isoformat(timespec="minutes") + "Z" if user and user.last_login else None,
            "created_at": user.created_at.isoformat(timespec="minutes") + "Z" if user and user.created_at else None}


@router.get("/logins/plan")
def plan_logins(_: User = Depends(require_admin), db: Session = Depends(get_db, scope="function")):
    """Every Active driver without a login: who would get one (e-mail from Truein, password by the rule) and who is skipped."""
    return logins.plan(db)


@router.post("/logins")
def create_logins(_: User = Depends(require_admin), db: Session = Depends(get_db, scope="function")):
    """Make the logins the plan lists, all at once."""
    return logins.create_all(db)


@router.get("/{driver_id}/login")
def read_login(driver_id: str, _: User = Depends(require_admin), db: Session = Depends(get_db, scope="function")):
    driver = _driver(db, driver_id)
    return _login_response(driver, logins.login_of(db, driver))


@router.put("/{driver_id}/login")
def save_login(driver_id: str, body: LoginIn, admin: User = Depends(require_admin), db: Session = Depends(get_db, scope="function")):
    """Make or change a driver's login: his e-mail, the password (kept readable for an admin) and whether it is on.
    The account is of the Driver user type and opens the driver's own pages only."""
    driver = _driver(db, driver_id)
    try:
        user = logins.save_login(db, driver, body.email, body.password, body.is_active)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return _login_response(driver, user)


@router.get("/{driver_id}/rental/proof")
def rental_proof(driver_id: str, inline: bool = False, _: User = Depends(_eee_user), db: Session = Depends(get_db, scope="function")):
    driver = _driver(db, driver_id)
    record = rental.record_of(db, id_key(driver.truein_id))
    if record is None or not record.proof_name:
        raise HTTPException(404, "No proof of the deposit is attached.")
    disposition = "inline" if inline else "attachment"
    return Response(proof_bytes(record), media_type=record.proof_type or "application/octet-stream", headers={
        "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(record.proof_name, safe='')}",
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})
